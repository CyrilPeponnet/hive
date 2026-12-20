"""Your hives by name: a list of yours in ~/.config/hive/hives.yaml ($HIVE_CONFIG), kept in no hive.

`research:literature/x` names an item in the hive listed as `research`; it is stored as the
`git+file://…#…` URL any other hive's item has, so a hive read without the list still works.
"""

import os
import re
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from functools import cache
from pathlib import Path

import yaml

from hive.core import git
from hive.core.store import HiveError, hive_inside, is_hive

_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_-]+$")
_NAMED = re.compile(r"^(?P<name>[A-Za-z][A-Za-z0-9_-]+):(?P<address>[A-Za-z0-9_][^\s:#]*)$")


def config_file() -> Path:
    return Path(os.environ.get("HIVE_CONFIG") or Path.home() / ".config" / "hive" / "hives.yaml").expanduser()


def _read() -> dict:
    file = config_file()
    try:
        return yaml.safe_load(file.read_text()) or {}
    except FileNotFoundError:
        return {}
    except (OSError, yaml.YAMLError) as error:
        raise HiveError(f"{file} cannot be read: {error}") from None


# The hives a call from outside may reach (hive mcp --public): every other is as if not listed
_REACH: ContextVar[frozenset[str] | None] = ContextVar("hive_reach", default=None)


@contextmanager
def reaching(names: frozenset[str] | None) -> Iterator[None]:
    token = _REACH.set(names)
    try:
        yield
    finally:
        _REACH.reset(token)


def restricted() -> bool:
    return _REACH.get() is not None


def listed() -> dict[str, Path]:
    """Name → where, in the order written."""
    reach = _REACH.get()
    return {str(name): Path(str(path)).expanduser() for name, path in (_read().get("hives") or {}).items()
            if reach is None or str(name) in reach}


def current() -> Path | None:
    """The hive switched to (`hive hives switch NAME`), when it is still listed."""
    return listed().get(str(_read().get("current") or ""))


def _save(hives: dict[str, Path], now: str | None = None) -> None:
    if "pytest" in sys.modules and not os.environ.get("HIVE_CONFIG"):  # a test's helper run outside the tests did so
        raise HiveError("a test may not change the person's list of hives: set HIVE_CONFIG to a scratch file")
    file = config_file()
    file.parent.mkdir(parents=True, exist_ok=True)
    data: dict = {"hives": {name: _shown(path) for name, path in hives.items()}}
    if now in hives:
        data["current"] = now
    file.write_text(yaml.safe_dump(data, sort_keys=False))


def _shown(path: Path) -> str:
    try:
        return "~/" + path.relative_to(Path.home()).as_posix()
    except ValueError:
        return str(path)


def check_name(name: str) -> str:
    if not _NAME.match(name):
        raise HiveError(f"{name!r} is not a name: a letter, then letters, digits, - and _")
    return name


def add(name: str, path: str) -> Path:
    check_name(name)
    where = Path(path).expanduser().absolute()
    if not is_hive(where):
        inside = hive_inside(where)
        raise HiveError(f"{where} is not a hive" + (f": the hive in it is {inside}" if inside else ""))
    hives = listed()
    hives[name] = where
    _save(hives, _read().get("current"))
    return where


def switch(name: str) -> Path:
    """Every command without --hive or $HIVE_HOME uses this one, from now on."""
    hives = listed()
    if name not in hives:
        raise HiveError(unknown(name))
    _save(hives, name)
    return hives[name]


def remove(name: str) -> Path:
    hives = listed()
    if name not in hives:
        raise HiveError(unknown(name))
    where = hives.pop(name)
    _save(hives, _read().get("current"))
    return where


def path_of(name: str) -> Path | None:
    return listed().get(name) if _NAME.match(name) else None


def name_of(root: Path) -> str:
    here = root.resolve()
    return next((name for name, path in listed().items() if path.resolve() == here), "")


def others(root: Path) -> list[str]:
    """The other hives an agent of this one may read, by name."""
    here = root.resolve()
    return [name for name, path in listed().items() if path.resolve() != here]


def unknown(name: str) -> str:
    known = ", ".join(listed()) or "none yet"
    return f"no hive named {name!r} (yours: {known}): hive hives add {name} PATH"


@cache
def _repo(root: Path) -> tuple[Path, str] | None:
    """The repository a hive is in, and the hive's folder in it ('' or 'notebook/')."""
    top = git.toplevel(root)
    if top is None:
        return None
    inside = root.resolve().relative_to(top.resolve()).as_posix()
    return top.resolve(), "" if inside == "." else inside + "/"


def expand(raw: str) -> str:
    """`NAME:address` as the URL it is stored as; anything else as it is. A name not listed is refused."""
    found = _NAMED.match(raw.strip())
    if not found:
        return raw
    root = path_of(found["name"])
    if root is None:
        raise HiveError(unknown(found["name"]))
    repo = _repo(root)
    if repo is None:
        raise HiveError(f"{root} is not in a git repository")
    address = found["address"].removesuffix(".md")
    file = address + "README.md" if address.endswith("/") else address + ".md"
    return f"git+file://{repo[0]}#{repo[1]}{file}"


def located(repo: str, path: str) -> tuple[str, str] | None:
    """The listed hive a file of another repository is in, and its address there."""
    if not repo.startswith(("file://", "/")):
        return None
    here = Path(repo.removeprefix("file://")).resolve()
    for name, root in listed().items():
        found = _repo(root)
        if found and found[0] == here and path.startswith(found[1]):
            return name, path[len(found[1]):].removesuffix(".md")
    return None


def short(repo: str, path: str) -> str:
    """`NAME:address` for a file in a listed hive, else ''."""
    found = located(repo, path)
    return f"{found[0]}:{found[1].removesuffix('README')}" if found else ""
