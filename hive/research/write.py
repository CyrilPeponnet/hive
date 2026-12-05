"""Writing a research record at a stable address: created once, then rewritten in place."""

from pathlib import Path

from hive.core.store import (
    HiveError,
    Node,
    format_commit,
    load,
    new_handle,
    now,
    save,
    valid_address,
    who,
)
from hive.tracking import evidence as evidence_files


def add(root: Path, address: str, title: str, description: str, content: str, *, tags: list[str] | None = None,
        trigger: str = "", evidence: str = "", start: Path | None = None) -> str:
    if not valid_address(address):
        raise HiveError(f"bad address {address!r}: a path such as trip/budget")
    if load(root, address) is not None:
        raise HiveError(f"{address} already exists")
    node = Node(address=address, title=title or address.rsplit("/", 1)[-1], content=content,
                description=description.strip() or title, labels=set(tags or []),
                metadata={"handle": new_handle(root, address), "created": now(), "by": who(trigger)})
    _evidence(node, evidence, start, trigger)
    save(root, node, format_commit("add", node.title, trigger, evidence))
    return f"added {address}"


def upsert(root: Path, address: str, title: str, description: str, content: str, *, tags: list[str] | None = None,
           trigger: str = "", evidence: str = "", start: Path | None = None) -> tuple[str, bool]:
    existing = load(root, address)
    if existing is None:
        add(root, address, title, description, content, tags=tags, trigger=trigger, evidence=evidence, start=start)
        return address, True
    existing.title, existing.content = title or existing.title, content
    existing.description = description.strip() or existing.description
    existing.labels = set(tags) if tags is not None else existing.labels
    existing.metadata["updated"] = now()
    _evidence(existing, evidence, start, trigger)
    save(root, existing, format_commit("update", existing.title, trigger, evidence))
    return address, False


def _evidence(node: Node, evidence: str, start: Path | None, trigger: str) -> None:
    if evidence.strip():
        node.metadata["evidence"] = evidence.strip()
        evidence_files.merge(node, evidence_files.pin([evidence], start, trigger))
        evidence_files.prune(node, [evidence])
