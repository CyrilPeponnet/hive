"""Git over https through a GitHub App: no SSH key, no personal token.

The App is made once on GitHub with Contents: read and write and nothing else, and installed on the
repositories it may reach. Hive signs a short JWT with the App's key; GitHub answers with a token for one
repository, for one hour. git asks for it through `hive github credential`, the helper a hive's own git config
names for github.com. Hive never creates, deletes or configures a repository: the App cannot.

The App: HIVE_GITHUB_APP_ID and HIVE_GITHUB_APP_KEY (a key file: a container's secret), else what
`hive github setup` wrote in `github/` beside hives.yaml.
"""

import base64
import json
import os
import re
import secrets
import shlex
import shutil
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import IO, Any

from hive.core import git, hives
from hive.core.store import HiveError

HOST = "github.com"
HELPER = f"credential.https://{HOST}"
_REPO = re.compile(r"^(?:https://github\.com/)?([A-Za-z0-9-]+)/([A-Za-z0-9._-]+?)(?:\.git)?/?$")
_ANY = re.compile(r"^(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)([A-Za-z0-9-]+/[A-Za-z0-9._-]+?)(?:\.git)?/?$")


@dataclass
class App:
    id: str
    key: Path


def folder() -> Path:
    return hives.config_file().parent / "github"


def app() -> App | None:
    """The App Hive signs as, or None when there is none."""
    given, key = os.environ.get("HIVE_GITHUB_APP_ID", "").strip(), os.environ.get("HIVE_GITHUB_APP_KEY", "").strip()
    if given or key:
        if not (given and key):
            raise HiveError("set both HIVE_GITHUB_APP_ID and HIVE_GITHUB_APP_KEY (the App's key file)")
        return App(given, Path(key))
    saved = folder() / "app.json"
    if not saved.exists():
        return None
    try:
        return App(str(json.loads(saved.read_text())["id"]), folder() / "app.pem")
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise HiveError(f"{saved} could not be read ({error}): run hive github setup again") from None


def _needed() -> App:
    found = app()
    if found is None:
        raise HiveError("no GitHub App yet: hive github setup --app-id N --key app.pem")
    return found


def repo_of(address: str) -> tuple[str, str] | None:
    """(owner, name) of a github.com repository given as owner/name or its https address; else None."""
    found = _REPO.match(address.strip())
    return (found[1], found[2]) if found and found[2].strip(".") else None


def slug(url: str) -> str:
    """owner/name of a github.com remote, however it is written (https, SSH), lowercase; '' for any other."""
    found = _ANY.match(url.strip())
    return found[1].lower() if found else ""


def here() -> dict[str, str]:
    """The listed hives whose remote is on github.com: owner/name (lowercase) to the hive's name."""
    found = {}
    for name, root in hives.listed().items():
        url = git._run("remote", "get-url", "origin", cwd=root, check=False).stdout if root.is_dir() else ""
        if slug(url):
            found[slug(url)] = name
    return found


def address(owner: str, name: str) -> str:
    return f"https://{HOST}/{owner}/{name}.git"


# --- signing and asking GitHub ----------------------------------------------


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _private_key(file: Path) -> Any:
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
    except ImportError:
        raise HiveError("signing as a GitHub App needs cryptography: pip install 'hive[github]'") from None
    try:
        key = serialization.load_pem_private_key(file.read_bytes(), password=None)
    except (OSError, ValueError) as error:
        raise HiveError(f"{file} is not the App's private key: {error}") from None
    if not isinstance(key, rsa.RSAPrivateKey):
        raise HiveError(f"{file} is not an RSA key: GitHub gives one with the App (Generate a private key)")
    return key


def jwt(found: App, now: int | None = None) -> str:
    """What GitHub takes as the App for ten minutes at most: RS256, issued by its id."""
    key = _private_key(found.key)  # first: it says when cryptography is missing
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import padding

    now = int(time.time()) if now is None else now
    head = _b64(json.dumps({"alg": "RS256", "typ": "JWT"}).encode())
    body = _b64(json.dumps({"iat": now - 60, "exp": now + 540, "iss": found.id}).encode())
    signed = key.sign(f"{head}.{body}".encode(), padding.PKCS1v15(), hashes.SHA256())
    return f"{head}.{body}.{_b64(signed)}"


def _api() -> str:
    return os.environ.get("HIVE_GITHUB_API", "https://api.github.com").rstrip("/")


def _call(method: str, path: str, token: str, body: dict[str, Any] | None = None) -> Any:
    request = urllib.request.Request(  # noqa: S310 - https to GitHub, or HIVE_GITHUB_API in tests
        _api() + path, method=method, data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "hive"})
    try:
        with urllib.request.urlopen(request, timeout=20) as answer:  # noqa: S310
            return json.loads(answer.read() or b"null")
    except urllib.error.HTTPError as error:
        try:
            said = json.loads(error.read()).get("message", "")
        except ValueError:
            said = ""
        raise GitHubError(error.code, said or error.reason) from None
    except (urllib.error.URLError, TimeoutError) as error:
        raise HiveError(f"GitHub could not be reached: {getattr(error, 'reason', error)}") from None


class GitHubError(HiveError):
    def __init__(self, status: int, said: str) -> None:
        super().__init__(f"GitHub said {status}: {said}")
        self.status = status


def _pages(path: str, token: str, key: str) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = []
    for page in range(1, 100):
        answer = _call("GET", f"{path}?per_page=100&page={page}", token)
        items = answer[key] if key else answer
        found += items
        if len(items) < 100:
            break
    return found


def token(owner: str, name: str) -> str:
    """A token for this one repository, its contents only, for an hour."""
    signed = jwt(_needed())
    try:
        installed = _call("GET", f"/repos/{owner}/{name}/installation", signed)
    except GitHubError as error:
        if error.status == 404:
            raise HiveError(f"the GitHub App cannot reach {owner}/{name}: add it to the App's repositories on GitHub") from None
        raise
    made = _call("POST", f"/app/installations/{installed['id']}/access_tokens", signed,
                 {"repositories": [name], "permissions": {"contents": "write"}})
    return str(made["token"])


def reaches(url: str) -> bool:
    """True when an App is set and may reach the github.com repository at `url`: git then asks it, and only it."""
    repo = repo_of(url)
    if repo is None or app() is None:
        return False
    try:
        _call("GET", f"/repos/{repo[0]}/{repo[1]}/installation", jwt(_needed()))
    except GitHubError as error:
        if error.status == 404:
            return False
        raise
    return True


def repos() -> list[dict[str, Any]]:
    """Every repository the App may reach, wherever it is installed: owner/name, private, empty."""
    signed = jwt(_needed())
    found: dict[str, dict[str, Any]] = {}
    for installed in _pages("/app/installations", signed, ""):
        reader = _call("POST", f"/app/installations/{installed['id']}/access_tokens", signed,
                       {"permissions": {"contents": "read"}})["token"]
        for repo in _pages("/installation/repositories", reader, "repositories"):
            found[repo["full_name"]] = {"name": repo["full_name"], "private": bool(repo.get("private")),
                                        "empty": not repo.get("size") and _bare(repo["full_name"], reader)}
    return [found[name] for name in sorted(found, key=str.lower)]


def _bare(full: str, reader: str) -> bool:
    """No branch at all: GitHub's size lags behind a first push, so a size of 0 is checked."""
    try:
        return not _call("GET", f"/repos/{full}/branches?per_page=1", reader)
    except GitHubError as error:
        if error.status == 409:  # "Git Repository is empty"
            return True
        raise


def to_clone() -> list[dict[str, Any]]:
    """The repositories with something in them that no listed hive syncs with."""
    known = here()
    return [repo for repo in repos() if not repo["empty"] and repo["name"].lower() not in known]


def empty() -> list[dict[str, Any]]:
    """The empty repositories: where a hive not shared yet can go."""
    return [repo for repo in repos() if repo["empty"]]


def ready() -> bool:
    """True when an App is set up (and set up whole)."""
    try:
        return app() is not None
    except HiveError:
        return False


def setup(app_id: str, key: Path) -> str:
    """Keep the App beside hives.yaml once GitHub knows it by that id and key; its name."""
    if not app_id.strip().isdigit():
        raise HiveError(f"{app_id!r} is not an App id: the number on the App's page on GitHub")
    _private_key(key)
    name = str(_call("GET", "/app", jwt(App(app_id.strip(), key)))["name"])
    folder().mkdir(parents=True, exist_ok=True)
    _write(folder() / "app.pem", key.read_bytes())
    _write(folder() / "app.json", json.dumps({"id": app_id.strip()}).encode())
    return name


def about() -> dict[str, Any]:
    """The App as GitHub knows it: name, page, and where it is installed."""
    signed = jwt(_needed())
    found = _call("GET", "/app", signed)
    return {"name": found["name"], "url": found.get("html_url", ""),
            "installed": sorted(i["account"]["login"] for i in _pages("/app/installations", signed, ""))}


def _write(file: Path, data: bytes) -> None:
    new = file.with_name(f".{file.name}.{secrets.token_hex(4)}")
    fd = os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
    new.replace(file)


# --- git's side ---------------------------------------------------------------


def credential(action: str, given: IO[str], out: IO[str]) -> int:
    """git's credential helper: a token for the github.com repository git asks about; nothing for any other."""
    if action != "get":
        return 0
    asked = dict(line.split("=", 1) for line in given.read().splitlines() if "=" in line)
    repo = repo_of(asked.get("path", "")) if asked.get("protocol") == "https" and asked.get("host") == HOST else None
    if repo is None:
        return 0
    try:
        out.write(f"username=x-access-token\npassword={token(*repo)}\n")
    except HiveError as error:
        print(f"hive: {error}", file=sys.stderr)
    return 0


def helper(python: str = "") -> str:
    """The helper as git runs it: this Python, else `hive` on the PATH (as sync.command does)."""
    exe = shlex.quote(python or sys.executable)
    return (f'!f() {{ if [ -x {exe} ]; then {exe} -m hive github credential "$@"; '
            f'else hive github credential "$@"; fi; }}; f')


def options() -> list[str]:
    """The same, as `git -c` options, for a clone made before its config exists."""
    return ["-c", f"{HELPER}.helper=", "-c", f"{HELPER}.helper={helper()}", "-c", f"{HELPER}.useHttpPath=true"]


def wire(top: Path) -> None:
    """github.com asks only this helper, in this repository: a token saved elsewhere is not tried and erased.
    Only for a repository the App reaches (`reaches`): any other keeps the person's own SSH key or token."""
    git._run("config", "--unset-all", f"{HELPER}.helper", cwd=top, check=False)
    git._run("config", "--add", f"{HELPER}.helper", "", cwd=top)
    git._run("config", "--add", f"{HELPER}.helper", helper(), cwd=top)
    git._run("config", f"{HELPER}.useHttpPath", "true", cwd=top)


def unwire(top: Path) -> None:
    git._run("config", "--remove-section", HELPER, cwd=top, check=False)


def clone(owner: str, name: str, where: Path) -> Path:
    """The hive in owner/name, cloned at `where`, syncing through the App from then on; where the hive is: the
    clone, or the folder of it that holds the hive."""
    from hive.core import sync
    from hive.core.store import _is_index, hive_inside

    where = where.expanduser().absolute()
    if where.exists():
        raise HiveError(f"{where} is there already: pick another folder")
    where.parent.mkdir(parents=True, exist_ok=True)
    done = git._run(*options(), "clone", "-q", address(owner, name), str(where), cwd=where.parent, check=False)
    if done.returncode:
        said = (done.stderr.strip().splitlines() or ["git clone failed"])[-1].removeprefix("fatal: ")
        raise HiveError(f"{owner}/{name} could not be cloned: {said}")
    try:
        found = where if _is_index(where / "index.md") else hive_inside(where)
        if found is None:
            raise HiveError(f"{owner}/{name} holds no hive yet: share one there from its page")
        wire(where)
        sync.setup(found)
        from hive.web.sharing import KEY, SHARED
        git._run("config", KEY, str(SHARED), cwd=where)  # kept up to date with GitHub while hive serve runs
    except BaseException:
        shutil.rmtree(where, ignore_errors=True)
        raise
    return found
