"""Hive always on: one address that stays, a service that keeps it running, and finding it again.

The token is made once and kept next to the list of hives (`hives.config_file()`'s folder), so every
`hive serve` answers at an address that outlives a restart. A running server says where it listens
in `running/<port>.json` there, which `hive open` reads. The service is a launchd agent on macOS and
a systemd user unit on Linux; what runs the commands (`run`) and the home it writes into are given,
so nothing is installed by a test.
"""

import json
import os
import plistlib
import secrets
import shlex
import shutil
import socket
import subprocess
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from hive.core import hives
from hive.core.store import HiveError

PORT = 8800  # the service's port; a one-off `hive serve` takes any free one
PUBLIC_PORT = 8801  # where --public listens, behind the proxy
LABEL = "hive"
UNIT = "hive.service"

Run = Callable[[Sequence[str]], subprocess.CompletedProcess[str]]


def _run(command: Sequence[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(list(command), capture_output=True, text=True, check=False)


def config_dir() -> Path:
    return hives.config_file().parent


def token() -> str:
    """The token every `hive serve` wants, made the first time (readable by you only)."""
    file = config_dir() / "token"
    if file.is_file() and (kept := file.read_text().strip()):
        return kept
    file.parent.mkdir(parents=True, exist_ok=True)
    draft = file.with_name(f".token-{os.getpid()}-{secrets.token_hex(4)}")
    descriptor = os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w") as handle:
        handle.write(secrets.token_urlsafe(24) + "\n")
    try:
        os.link(draft, file)  # whole or not at all: when servers start together, the first one's token wins
    except FileExistsError:
        pass
    finally:
        draft.unlink()
    return file.read_text().strip()


def url(port: int, topic: str = "", base: str = "", host: str = "127.0.0.1") -> str:
    """The address to open: the server, its token, and the topic to open on."""
    return f"http://{host}:{port}{base}/?{urlencode([('token', token())])}" + (f"#/p/{topic}" if topic else "")


# ── what is running ──────────────────────────────────────────────────────────


def announce(port: int, root: Path, service: bool, public_port: int | None = None) -> Path:
    """Say that this process serves `root` on `port` (and from outside on `public_port`); the file to take away
    when it stops."""
    file = config_dir() / "running" / f"{port}.json"
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps({"port": port, "pid": os.getpid(), "root": str(root.resolve()), "service": service,
                                **({"public_port": public_port} if public_port else {})}))
    return file


def _listening(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.settimeout(0.3)
        return probe.connect_ex(("127.0.0.1", port)) == 0


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def running() -> list[dict[str, Any]]:
    """The servers that say they run and still answer, the service first; what stopped is forgotten."""
    found = []
    for file in sorted((config_dir() / "running").glob("*.json")):
        try:
            said = json.loads(file.read_text())
        except (OSError, ValueError):
            said = {}
        if said and _alive(int(said.get("pid", 0))) and _listening(int(said.get("port", 0))):
            found.append(said)
        else:
            file.unlink(missing_ok=True)
    return sorted(found, key=lambda said: not said.get("service"))


def opening(root: Path, topic: str = "") -> str:
    """The address of a running server for the hive at `root` (by its name if it is listed elsewhere)."""
    servers = running()
    if not servers:
        raise HiveError("no hive serve is running: hive serve, or hive serve --install to keep one running")
    here = str(root.resolve())
    chosen = next((said for said in servers if said["root"] == here), servers[0])
    name = hives.name_of(root) if chosen["root"] != here else ""
    if chosen["root"] != here and not name:
        raise HiveError(f"the hive served is {chosen['root']}: list this one (hive hives add NAME {root}) to open it there")
    return url(int(chosen["port"]), topic, f"/h/{name}" if name else "")


# ── the service ──────────────────────────────────────────────────────────────


def _program(root: Path, port: int, public: str = "", public_port: int = PUBLIC_PORT, hives_folder: Path | None = None) -> list[str]:
    exe = sys.argv[0] if Path(sys.argv[0]).name == "hive" else shutil.which("hive") or sys.argv[0]
    outside = ["--public", public, "--public-port", str(public_port)] if public else []
    if public and hives_folder is not None:
        outside += ["--hives-folder", str(hives_folder.expanduser().absolute())]
    return [str(Path(exe).absolute()), "--hive", str(root.resolve()), "serve", "--service", "--no-open", "--port", str(port), *outside]


def _environment() -> dict[str, str]:
    """What the service needs from here: where git and what signs its commits are, the list of hives if it is not
    the usual one, and the log levels when set."""
    found = [shutil.which(tool) for tool in ("git", "hive", "gpg", "gpg2")]
    folders = [str(Path(tool).parent) for tool in found if tool] + ["/usr/local/bin", "/usr/bin", "/bin"]
    keep = {"PATH": ":".join(dict.fromkeys(folders))}  # where git is, not this shell's whole PATH
    if os.environ.get("HIVE_CONFIG"):
        keep["HIVE_CONFIG"] = str(hives.config_file())
    keep |= {name: os.environ[name] for name in ("HIVE_LOG", "HIVE_LOG_FORMAT") if os.environ.get(name)}  # what it logs
    return keep


def _launchd(home: Path) -> Path:
    return home / "Library" / "LaunchAgents" / f"{LABEL}.plist"


def _systemd(home: Path) -> Path:
    return home / ".config" / "systemd" / "user" / UNIT


def unit_text(platform: str, root: Path, port: int, home: Path, public: str = "", public_port: int = PUBLIC_PORT,
              hives_folder: Path | None = None) -> str:
    """The service's file: a launchd property list, or a systemd unit."""
    program = _program(root, port, public, public_port, hives_folder)
    if platform == "darwin":
        log = str(home / "Library" / "Logs" / "hive.log")
        return plistlib.dumps({"Label": LABEL, "ProgramArguments": program, "RunAtLoad": True, "KeepAlive": True,
                               "EnvironmentVariables": _environment(), "StandardOutPath": log,
                               "StandardErrorPath": log}).decode()
    environment = "\n".join(f"Environment={shlex.quote(f'{key}={value}')}" for key, value in _environment().items())
    return (f"[Unit]\nDescription=Hive in the browser\n\n[Service]\nExecStart={shlex.join(program)}\n{environment}\n"
            "Restart=always\nRestartSec=2\n\n[Install]\nWantedBy=default.target\n")


def _checked(run: Run, command: Sequence[str]) -> None:
    done = run(command)
    if done.returncode:
        said = (done.stderr or done.stdout).strip().splitlines()
        raise HiveError(f"{' '.join(command)} failed: {said[-1] if said else done.returncode}")


def _supported(platform: str) -> None:
    if platform != "darwin" and not platform.startswith("linux"):
        raise HiveError(f"no service for {platform}: keep `hive serve --no-open --port {PORT}` running yourself")


def install(root: Path, port: int = PORT, *, public: str = "", public_port: int = PUBLIC_PORT, hives_folder: Path | None = None,
            platform: str = sys.platform, home: Path | None = None, run: Run = _run) -> str:
    """Keep `hive serve` running for the hive at `root`, at login and whenever it stops; its address. With `public`,
    it serves from outside too (--public); installed again without it, it no longer does."""
    _supported(platform)
    home = home or Path.home()
    ours = {int(said.get(key) or 0) for said in running() if said.get("service") for key in ("port", "public_port")}
    if _listening(port) and port not in ours:
        raise HiveError(f"something already listens on port {port}: stop it, or give another --port")
    if public and _listening(public_port) and public_port not in ours:
        raise HiveError(f"something already listens on port {public_port}: stop it (hive mcp --public?), or give another --public-port")
    if platform == "darwin":
        file, domain = _launchd(home), f"gui/{os.getuid()}"
        file.parent.mkdir(parents=True, exist_ok=True)
        (home / "Library" / "Logs").mkdir(parents=True, exist_ok=True)
        run(["launchctl", "bootout", f"{domain}/{LABEL}"])  # an older one, if any
        file.write_text(unit_text(platform, root, port, home, public, public_port, hives_folder))
        _checked(run, ["launchctl", "bootstrap", domain, str(file)])
    else:
        file = _systemd(home)
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(unit_text(platform, root, port, home, public, public_port, hives_folder))
        _checked(run, ["systemctl", "--user", "daemon-reload"])
        _checked(run, ["systemctl", "--user", "enable", "--now", UNIT])
    return url(port)


def uninstall(*, platform: str = sys.platform, home: Path | None = None, run: Run = _run) -> Path | None:
    """Stop the service and take its file away; the file it was, or None when there was none."""
    _supported(platform)
    home = home or Path.home()
    file = _launchd(home) if platform == "darwin" else _systemd(home)
    if not file.is_file():
        return None
    if platform == "darwin":
        run(["launchctl", "bootout", f"gui/{os.getuid()}/{LABEL}"])
        file.unlink()
    else:
        run(["systemctl", "--user", "disable", "--now", UNIT])
        file.unlink()
        run(["systemctl", "--user", "daemon-reload"])
    return file
