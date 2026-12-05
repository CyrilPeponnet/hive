"""A project's place in the hive.

A project (a code repository, a document folder) is itself a node, so "this
project relies on that knowledge" is an ordinary `depends-on` link and shows
up in the map, in status and in impact like any other. The project directory
holds only a pointer file naming its node.
"""

import re
from pathlib import Path

import yaml

from hive.core.store import PROJECTS as PROJECTS  # noqa: F401  (where project nodes live)

POINTER = ".hive.yaml"


def is_project(address: str) -> bool:
    """True for the address of a project's node: `_projects/billing-service`."""
    return address.startswith(PROJECTS + "/")


def slug(name: str) -> str:
    """A directory or project name as an address segment."""
    return re.sub(r"[^a-z0-9._-]+", "-", name.lower()).strip("-.") or "project"


def find_pointer(start: Path | None = None) -> Path | None:
    """The nearest pointer file at or above `start` (default: cwd)."""
    here = (start or Path.cwd()).resolve()
    for directory in (here, *here.parents):
        candidate = directory / POINTER
        if candidate.is_file():
            return candidate
    return None


def current_node(start: Path | None = None) -> str | None:
    """The address of the project node for `start`, if it has one."""
    pointer = find_pointer(start)
    if pointer is None:
        return None
    try:
        data = yaml.safe_load(pointer.read_text()) or {}
    except yaml.YAMLError:
        return None
    node = data.get("node") if isinstance(data, dict) else None
    return str(node) if node else None


def write_pointer(directory: Path, address: str) -> Path:
    path = directory / POINTER
    path.write_text(f"# This project's node in the hive (see `hive review`).\nnode: {address}\n")
    return path
