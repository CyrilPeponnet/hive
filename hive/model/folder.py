"""hive use: a folder names the topic its work goes to, in .hive.yaml, as go.work names modules."""

from dataclasses import dataclass
from pathlib import Path

import yaml

from hive.core.store import HiveError, batch, iter_nodes, load
from hive.model import places

FILE = ".hive.yaml"


@dataclass
class Used:
    place: str
    file: Path
    new: bool = False


def nearest(cwd: Path) -> Path | None:
    for folder in (cwd, *cwd.parents):
        if (folder / FILE).is_file():
            return folder / FILE
    return None


def used(root: Path, cwd: Path) -> Used | None:
    file = nearest(cwd.resolve())
    if file is None:
        return None
    data = yaml.safe_load(file.read_text()) or {}
    path, handle = str(data.get("topic") or data.get("place") or "").strip("/"), str(data.get("id") or "")
    if handle:
        page = next((n for n in iter_nodes(root) if n.metadata.get("handle") == handle and places.is_page(n)), None)
        if page is not None:
            return Used(places.place_of(page.address), file)
    if path:
        return Used(path, file)
    raise HiveError(f"{file} names no topic: hive use TOPIC/ there, or remove it")


def use(root: Path, cwd: Path, typed: str) -> Used:
    spot = places.resolve(iter_nodes(root), typed, create=True, shortcut=False)
    page = load(root, places.page_address(spot.path))
    if page is None:
        with batch(root, f"{spot.path}/", kind="edit"):
            page = places.write_page(root, spot.path, "")
    file = cwd / FILE
    file.write_text(yaml.safe_dump({"topic": f"{spot.path}/", "id": page.metadata.get("handle", "")}, sort_keys=False))
    return Used(spot.path, file, spot.new)
