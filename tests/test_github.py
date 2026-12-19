"""Syncing as a GitHub App: against a GitHub of our own that checks the App's signature, as GitHub does."""

import base64
import io
import json
import os
import subprocess
import sys
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("cryptography")
pytest.importorskip("starlette")

from cryptography.hazmat.primitives import hashes, serialization  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import padding, rsa  # noqa: E402

from hive.access.manage import Manage  # noqa: E402
from hive.cli.main import main  # noqa: E402
from hive.core import git, github, hives  # noqa: E402
from hive.core.store import HiveError, init_hive  # noqa: E402
from hive.web.sharing import Sharing  # noqa: E402

INSTALLED = {1: ("alex", ["alex/trip", "alex/empty", "alex/fresh"]), 2: ("acme", ["acme/notes"])}
SIZE_LAGS = "alex/fresh"  # pushed to a moment ago: GitHub says size 0 still


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


class GitHub(BaseHTTPRequestHandler):
    """The few calls Hive makes: the App, its installations, a token, a token's repositories."""

    public: Any = None
    asked: list[tuple[str, str, Any]] = []

    def log_message(self, *_: Any) -> None:
        pass

    def _answer(self, status: int, data: Any) -> None:
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _as_app(self) -> bool:
        head, body, signed = self.headers["authorization"].removeprefix("Bearer ").split(".")
        try:
            self.public.verify(_unb64(signed), f"{head}.{body}".encode(), padding.PKCS1v15(), hashes.SHA256())
        except Exception:  # noqa: BLE001
            return False
        return json.loads(_unb64(body))["iss"] == "42"

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?")[0]
        self.asked.append(("GET", path, None))
        token = self.headers["authorization"].removeprefix("Bearer ")
        if path == "/installation/repositories" and token.startswith("ghs_"):
            given = INSTALLED[int(token.split("_")[1])][1]
            self._answer(200, {"repositories": [{"full_name": n, "private": n != "alex/trip",
                                                 "size": 0 if n in ("alex/empty", SIZE_LAGS) else 9} for n in given]})
        elif path.startswith("/repos/") and path.endswith("/branches") and token.startswith("ghs_"):
            name = path.removeprefix("/repos/").removesuffix("/branches")
            self._answer(409, {"message": "Git Repository is empty."}) if name == "alex/empty" \
                else self._answer(200, [{"name": "main"}])
        elif not self._as_app():
            self._answer(401, {"message": "A JSON web token could not be decoded"})
        elif path == "/app":
            self._answer(200, {"name": "my-hive", "html_url": "https://github.com/apps/my-hive"})
        elif path == "/app/installations":
            self._answer(200, [{"id": i, "account": {"login": who}} for i, (who, _) in INSTALLED.items()])
        elif path.startswith("/repos/") and path.endswith("/installation"):
            name = path.removeprefix("/repos/").removesuffix("/installation")
            found = [i for i, (_, given) in INSTALLED.items() if name in given]
            self._answer(200, {"id": found[0]}) if found else self._answer(404, {"message": "Not Found"})
        else:
            self._answer(404, {"message": "Not Found"})

    def do_POST(self) -> None:  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        self.asked.append(("POST", self.path, body))
        if not self._as_app():
            self._answer(401, {"message": "A JSON web token could not be decoded"})
            return
        installed = self.path.split("/")[3]
        self._answer(201, {"token": f"ghs_{installed}_{'-'.join(body.get('repositories', ['all']))}"})


@pytest.fixture
def key(tmp_path: Path) -> Path:
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    GitHub.public = private.public_key()
    file = tmp_path / "my-hive.private-key.pem"
    file.write_bytes(private.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL,
                                           serialization.NoEncryption()))
    return file


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch) -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), GitHub)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}"
    monkeypatch.setenv("HIVE_GITHUB_API", url)
    GitHub.asked = []
    yield url
    server.shutdown()


@pytest.fixture
def app(api: str, key: Path, monkeypatch: pytest.MonkeyPatch) -> github.App:
    monkeypatch.setenv("HIVE_GITHUB_APP_ID", "42")
    monkeypatch.setenv("HIVE_GITHUB_APP_KEY", str(key))
    found = github.app()
    assert found is not None
    return found


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{name}_NAME", "t")
        monkeypatch.setenv(f"GIT_{name}_EMAIL", "t@example.com")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(tmp_path / "no-gitconfig"))  # nor the person's credential helpers
    path = tmp_path / "hive"
    init_hive(path)
    return path


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


def _helpers(top: Path) -> list[str]:
    """What github.com asks, in order ('' first: none set before)."""
    done = subprocess.run(["git", "config", "--get-all", f"{github.HELPER}.helper"], cwd=top, capture_output=True, text=True)
    return done.stdout.splitlines()


def test_setup_keeps_the_app_beside_hives_yaml_once_github_knows_it(api: str, key: Path, tmp_path: Path) -> None:
    assert github.app() is None
    with pytest.raises(HiveError, match="not an App id"):
        github.setup("my-hive", key)
    (tmp_path / "notakey.pem").write_text("hello")
    with pytest.raises(HiveError, match="not the App's private key"):
        github.setup("42", tmp_path / "notakey.pem")
    with pytest.raises(HiveError, match="401"):
        github.setup("7", key)  # GitHub knows no App 7 by this key
    assert not github.folder().exists()

    assert github.setup("42", key) == "my-hive"
    assert github.folder() == Path(os.environ["HIVE_CONFIG"]).parent / "github"
    for kept in ("app.pem", "app.json"):
        assert (github.folder() / kept).stat().st_mode & 0o777 == 0o600
    assert github.app() == github.App("42", github.folder() / "app.pem")


def test_the_app_can_come_from_the_environment_both_or_neither(app: github.App, monkeypatch: pytest.MonkeyPatch) -> None:
    assert app.id == "42"
    monkeypatch.delenv("HIVE_GITHUB_APP_KEY")
    with pytest.raises(HiveError, match="both"):
        github.app()


def test_the_jwt_lasts_ten_minutes_at_most_and_github_checks_its_signature(app: github.App) -> None:
    claims = json.loads(_unb64(github.jwt(app, now=1_000_000).split(".")[1]))
    assert claims == {"iat": 1_000_000 - 60, "exp": 1_000_000 + 540, "iss": "42"}
    assert github.about() == {"name": "my-hive", "url": "https://github.com/apps/my-hive", "installed": ["acme", "alex"]}


def test_a_token_is_for_one_repository_and_its_contents_only(app: github.App) -> None:
    assert github.token("alex", "trip") == "ghs_1_trip"
    assert GitHub.asked[-1] == ("POST", "/app/installations/1/access_tokens",
                                {"repositories": ["trip"], "permissions": {"contents": "write"}})
    with pytest.raises(HiveError, match="cannot reach alex/code: add it"):
        github.token("alex", "code")


def test_repos_lists_every_repository_the_app_reaches_wherever_it_is_installed(app: github.App) -> None:
    assert github.repos() == [{"name": "acme/notes", "private": True, "empty": False},
                              {"name": "alex/empty", "private": True, "empty": True},
                              {"name": "alex/fresh", "private": True, "empty": False},  # its branches say so
                              {"name": "alex/trip", "private": False, "empty": False}]
    reads = [body for verb, _, body in GitHub.asked if verb == "POST"]
    assert reads == [{"permissions": {"contents": "read"}}] * 2


def test_a_repository_is_owner_and_name_or_its_https_address() -> None:
    assert github.repo_of("alex/trip") == ("alex", "trip")
    assert github.repo_of("https://github.com/alex/trip.git") == ("alex", "trip")
    assert github.repo_of("alex/trip.git") == ("alex", "trip")
    for other in ("git@github.com:alex/trip.git", "https://gitlab.com/alex/trip", "trip", "a/b/c", "../x/y y", "alex/..",
                  "alex/.", "https://github.com/alex/...git"):
        assert github.repo_of(other) is None
    assert github.address("alex", "trip") == "https://github.com/alex/trip.git"
    for written in ("https://github.com/Alex/Trip.git", "git@github.com:alex/trip.git", "ssh://git@github.com/alex/trip", "https://github.com/alex/trip/"):
        assert github.slug(written) == "alex/trip"
    assert github.slug("git@gitlab.com:alex/trip.git") == github.slug("alex/trip") == ""


def test_the_helper_answers_for_github_com_only_and_says_why_it_cannot(app: github.App,
                                                                         capsys: pytest.CaptureFixture[str]) -> None:
    def ask(text: str) -> str:
        out = io.StringIO()
        assert github.credential("get", io.StringIO(text), out) == 0
        return out.getvalue()

    assert ask("protocol=https\nhost=github.com\npath=alex/trip.git\n") == "username=x-access-token\npassword=ghs_1_trip\n"
    assert ask("protocol=https\nhost=gitlab.com\npath=alex/trip.git\n") == ""
    assert ask("protocol=https\nhost=github.com\n") == ""  # without useHttpPath: no repository, no token
    assert ask("protocol=https\nhost=github.com\npath=alex/code.git\n") == ""
    assert "cannot reach alex/code" in capsys.readouterr().err
    assert github.credential("erase", io.StringIO(""), io.StringIO()) == 0


def test_the_app_is_used_only_when_set_and_reaching_the_repository(api: str, key: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert not github.reaches("https://github.com/alex/trip.git")  # no App: the person's own credentials
    monkeypatch.setenv("HIVE_GITHUB_APP_ID", "42")
    monkeypatch.setenv("HIVE_GITHUB_APP_KEY", str(key))
    assert github.reaches("https://github.com/alex/trip.git")
    assert not github.reaches("https://github.com/alex/code.git")
    assert not github.reaches("git@github.com:alex/trip.git")


def test_git_asks_the_wired_helper_and_no_other_for_github_com(app: github.App, root: Path) -> None:
    _git(root, "config", "credential.helper", "!echo password=from-elsewhere; :")  # as a keychain would
    github.wire(root)
    github.wire(root)  # again: still one
    asked = subprocess.run(["git", "credential", "fill"], cwd=root, capture_output=True, text=True, check=True,
                           input="protocol=https\nhost=github.com\npath=alex/trip.git\n", env=os.environ | {"GIT_TERMINAL_PROMPT": "0"})
    assert "password=ghs_1_trip" in asked.stdout.splitlines()
    assert _helpers(root) == ["", github.helper()]
    github.unwire(root)
    assert subprocess.run(["git", "config", "--get-all", f"{github.HELPER}.helper"], cwd=root).returncode == 1
    assert sys.executable in github.helper()


def test_a_remote_holding_something_else_is_refused_and_taken_off(root: Path, tmp_path: Path) -> None:
    other = tmp_path / "code"
    other.mkdir()
    _git(other, "init", "-q", "-b", "main")
    (other / "main.py").write_text("print('hi')\n")
    _git(other, "add", ".")
    _git(other, "commit", "-qm", "code")
    up = tmp_path / "code.git"
    _git(tmp_path, "clone", "-q", "--bare", str(other), str(up))
    with pytest.raises(ValueError, match="holds something else already"):
        Sharing(root).connect(str(up))
    assert not Sharing(root).shared()
    assert _git(up, "log", "--format=%s", "main") == "code"  # untouched

    _git(up, "branch", "-m", "main", "master")  # another branch only: still something else
    with pytest.raises(ValueError, match="holds something else already"):
        Sharing(root).connect(str(up))


def test_a_remote_holding_this_hive_already_is_shared_through(root: Path, tmp_path: Path) -> None:
    up = tmp_path / "hive.git"
    _git(tmp_path, "clone", "-q", "--bare", str(root), str(up))
    other = tmp_path / "other"
    _git(tmp_path, "clone", "-q", str(up), str(other))
    shared = Sharing(other).connect  # a clone without its remote: added again
    _git(other, "remote", "remove", "origin")
    assert shared(str(up))["last"]["state"] in ("even", "pushed")


@pytest.fixture
def remote(root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """alex/trip, as a bare repository holding the hive: clones reach it through github.address."""
    up = tmp_path / "trip.git"
    _git(tmp_path, "clone", "-q", "--bare", str(root), str(up))
    plain = tmp_path / "plain.git"
    _git(tmp_path, "init", "-q", "--bare", str(plain))
    monkeypatch.setattr(github, "address", lambda owner, name: str(up if name == "trip" else plain))
    return up


def test_clone_makes_a_hive_that_syncs_through_the_app(remote: Path, tmp_path: Path) -> None:
    where = github.clone("alex", "trip", tmp_path / "mine" / "trip")
    assert (where / "index.md").exists()
    assert _helpers(where) == ["", github.helper()]
    assert _git(where, "config", "merge.hive.name")  # syncs with hive's merge driver
    assert _git(where, "config", "hive.syncEvery") == "300"  # kept up to date with GitHub while hive serve runs
    with pytest.raises(HiveError, match="is there already"):
        github.clone("alex", "trip", where)


def test_clone_refuses_a_repository_that_holds_no_hive_and_leaves_nothing(remote: Path, tmp_path: Path) -> None:
    with pytest.raises(HiveError, match="holds no hive yet"):
        github.clone("alex", "plain", tmp_path / "plain")
    assert not (tmp_path / "plain").exists()


def test_the_command(remote: Path, api: str, key: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                     capsys: pytest.CaptureFixture[str]) -> None:
    def run(*argv: str) -> tuple[int, str]:
        code = main(["github", *argv])
        said = capsys.readouterr()
        return code, said.out + said.err

    assert "No GitHub App yet" in run()[1]
    assert run("share")[0] != 0
    code, said = run("setup", "--app-id", "42", "--key", str(key))
    assert code == 0 and "Signs in to GitHub as my-hive" in said
    assert "installed on acme, alex" in run()[1]
    assert "alex/empty" in run("repos")[1]
    monkeypatch.chdir(tmp_path)
    code, said = run("clone", "alex/trip", "--name", "trip")
    assert code == 0 and "listed as trip" in said and hives.listed()["trip"] == tmp_path / "trip"
    assert "named trip already" in run("clone", "alex/trip")[1]
    assert git.is_repo(tmp_path / "trip")


def test_the_hives_on_github_not_here_are_those_with_something_in_them_no_listed_hive_syncs_with(
        app: github.App, root: Path) -> None:
    _git(root, "remote", "add", "origin", "git@github.com:Alex/Trip.git")  # here, by SSH
    hives.add("trip", str(root))
    assert github.here() == {"alex/trip": "trip"}
    assert [r["name"] for r in github.to_clone()] == ["acme/notes", "alex/fresh"]
    assert [r["name"] for r in github.empty()] == ["alex/empty"]
    assert github.ready()


def test_clone_finds_the_hive_in_a_folder_of_the_repository(root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    project = tmp_path / "project"
    project.mkdir()
    _git(project, "init", "-q", "-b", "main")
    (project / "main.py").write_text("print('hi')\n")
    _git(project, "add", ".")
    _git(project, "commit", "-qm", "code")
    init_hive(project / "notebook", in_repo=True)
    up = tmp_path / "project.git"
    _git(tmp_path, "clone", "-q", "--bare", str(project), str(up))
    monkeypatch.setattr(github, "address", lambda owner, name: str(up))
    found = github.clone("alex", "project", tmp_path / "mine")
    assert found == tmp_path / "mine" / "notebook" and (tmp_path / "mine" / "main.py").exists()
    assert _helpers(tmp_path / "mine") == ["", github.helper()]


def test_manage_clones_a_hive_from_github_into_the_hives_folder(remote: Path, app: github.App, tmp_path: Path) -> None:
    folder = tmp_path / "hives"
    nowhere = Manage(SimpleNamespace(access=None, hives_folder=None))  # type: ignore[arg-type]
    with pytest.raises(HiveError, match="--hives-folder"):
        nowhere.clone("", True, {"repo": "alex/trip", "name": "trip"})
    assert nowhere.github("", True, {})["clone"] is False
    manage = Manage(SimpleNamespace(access=None, hives_folder=folder))  # type: ignore[arg-type]
    assert [r["name"] for r in manage.github("", True, {})["repos"]] == ["acme/notes", "alex/fresh", "alex/trip"]
    for bad in ({"repo": "", "name": "trip"}, {"repo": "alex/trip", "name": "../x"}, {"repo": "-x", "name": "x"}):
        with pytest.raises(HiveError):
            manage.clone("", True, bad)
    assert manage.clone("", True, {"repo": "alex/trip", "name": "trip"}) == {"done": "trip"}
    assert hives.listed()["trip"] == folder / "trip" and (folder / "trip" / "index.md").exists()
    with pytest.raises(HiveError, match="named trip already"):
        manage.clone("", True, {"repo": "alex/trip", "name": "trip"})
    with pytest.raises(HiveError, match="holds no hive yet: share one there from its page"):
        manage.clone("", True, {"repo": "alex/plain", "name": "plain"})
    assert not (folder / "plain").exists()


def test_sharing_through_a_repository_the_app_reaches_wires_it_and_a_refusal_unwires_it(
        root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(github, "reaches", lambda url: True)
    up = tmp_path / "empty.git"
    _git(tmp_path, "init", "-q", "--bare", str(up))
    monkeypatch.setattr(github, "address", lambda owner, name: str(up))
    Sharing(root).connect("alex/empty")  # owner/name, as the picker gives it
    assert _git(root, "remote", "get-url", "origin") == str(up)
    assert _helpers(root) == ["", github.helper()]

    other = tmp_path / "other"
    init_hive(other)  # another history: refused
    with pytest.raises(ValueError, match="holds something else already"):
        Sharing(other).connect(str(up))
    assert not Sharing(other).shared() and _helpers(other) == []


def test_sharing_takes_the_remote_off_whatever_goes_wrong_and_waits_for_a_sync_running(
        root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sharing = Sharing(root)
    with sharing.lock, pytest.raises(ValueError, match="A sync is running"):
        sharing.connect(str(tmp_path / "up.git"))
    assert not sharing.shared()

    def broken() -> str:
        raise RuntimeError("boom")

    monkeypatch.setattr(sharing, "_fits", broken)
    with pytest.raises(RuntimeError):
        sharing.connect(str(tmp_path / "up.git"))
    assert not sharing.shared() and not sharing.lock.locked()


def test_a_clone_that_cannot_be_set_up_leaves_nothing(remote: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from hive.core import sync

    def broken(_: Path) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(sync, "setup", broken)
    with pytest.raises(OSError):
        github.clone("alex", "trip", tmp_path / "trip")
    assert not (tmp_path / "trip").exists()


def test_manage_tells_an_admin_from_outside_no_server_detail(remote: Path, app: github.App, tmp_path: Path,
                                                               monkeypatch: pytest.MonkeyPatch) -> None:
    folder = tmp_path / "hives"
    manage = Manage(SimpleNamespace(access=None, hives_folder=folder))  # type: ignore[arg-type]

    def full(name: str, path: str) -> None:
        raise OSError(f"{path} is full")

    monkeypatch.setattr(hives, "add", full)
    with pytest.raises(HiveError, match="is full"):  # this machine's page: the words of the server
        manage.clone("", True, {"repo": "alex/trip", "name": "trip"})
    assert not (folder / "trip").exists()
    with pytest.raises(HiveError) as said:
        manage.clone("sam", True, {"repo": "alex/trip", "name": "trip"})
    assert str(said.value) == "alex/trip could not be cloned: the server's log may say why"
    with pytest.raises(HiveError, match="holds no hive yet"):  # nothing of the server's in it: said as it is
        manage.clone("sam", True, {"repo": "alex/plain", "name": "plain"})

    monkeypatch.setenv("HIVE_GITHUB_API", "http://127.0.0.1:9")  # nothing there
    with pytest.raises(HiveError, match="could not be reached"):
        manage.github("", True, {})
    with pytest.raises(HiveError, match="GitHub could not be asked: the server's log may say why"):
        manage.github("sam", True, {})


def test_a_broken_app_json_says_to_set_the_app_up_again(root: Path) -> None:
    github.folder().mkdir(parents=True, exist_ok=True)
    (github.folder() / "app.json").write_text("{not json")
    with pytest.raises(HiveError, match="run hive github setup again"):
        github.app()
