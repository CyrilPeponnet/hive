"""Rewrite a hive's files to the keys of Hive's one vocabulary, in one commit.

    python scripts/migrate_vocabulary.py [HIVE]

HIVE is the hive's folder (default: the one `hive` would use). Only files in
that folder change, and only these keys:

    x-hive-relies          -> x-hive-based-on
    x-hive-for             -> x-hive-remind
    stale_after            -> x-hive-remind-at
    x-hive-record {why}    -> x-hive-snapshot {note}
    "depends-on" links     -> "based-on"
    Where things stand in  -> Summary of

Running it again changes nothing.
"""

import re
import sys
from pathlib import Path

from hive.core import store
from hive.tracking import deps

#: In the frontmatter: (pattern, replacement), applied line by line
KEYS = [
    (re.compile(r"^(\s*)x-hive-relies:"), r"\1x-hive-based-on:"),
    (re.compile(r"^(\s*)x-hive-for:"), r"\1x-hive-remind:"),
    (re.compile(r"^stale_after:"), "x-hive-remind-at:"),
    (re.compile(r"^(\s*)rel: (['\"]?)depends-on\2$"), r"\1rel: \2based-on\2"),
    (re.compile(r"^(description: ['\"]?)Where things stand in "), r"\1Summary of "),
]

#: In the text: a link's title, `[label](to "depends-on")`, or the last part of `[[to|label|depends-on]]`
LINKS = [(re.compile(r'(\]\([^)\s]+ )"depends-on"\)'), r'\1"based-on")'), (re.compile(r"\|depends-on\]\]"), "|based-on]]")]


def _frontmatter(lines: list[str]) -> list[str]:
    out: list[str] = []
    snapshot = False  # inside the `x-hive-record` block, whose `why` is a `note` now
    for line in lines:
        if line.startswith("x-hive-record:"):
            line, snapshot = "x-hive-snapshot:" + line[len("x-hive-record:"):], True
        elif snapshot and line[:1] in (" ", "\t"):
            line = re.sub(r"^(\s+)why:", r"\1note:", line)
        else:
            snapshot = False
        for pattern, new in KEYS:
            line = pattern.sub(new, line)
        out.append(line)
    return out


def migrated(text: str, body: bool = True) -> str:
    """The file's text in the new keys (the same text when there is nothing to change); its
    frontmatter only, without `body`."""
    match = re.match(r"---\n(.*?\n)---\n", text, re.S)
    if not match:
        return text
    head, rest = "\n".join(_frontmatter(match.group(1).split("\n"))), text[match.end():]
    for pattern, new in LINKS if body else []:
        rest = pattern.sub(new, rest)
    return f"---\n{head}---\n{rest}"


def _rewrite(root: Path, body: bool) -> set[str]:
    changed = set()
    for path in store._markdown(root):
        text = path.read_text(encoding="utf-8")
        if (new := migrated(text, body)) != text:
            path.write_text(new, encoding="utf-8")
            changed.add(path.relative_to(root).with_suffix("").as_posix())
    store._PARSE_CACHE.clear()
    return changed


def migrate(root: Path) -> list[str]:
    """Rewrite every item of the hive at `root`; the addresses of those that changed.

    A link's type is part of what a text says, so a text whose `depends-on` links are
    `based-on` now reads as changed to what is based on it. What was the same before
    is pinned again to the migration's own commit, and stays the same.
    """
    root = store.require_hive(root)
    with store.batch(root, "one vocabulary in the stored keys", trigger="operator",
               evidence="scripts/migrate_vocabulary.py", kind="migrate"):
        changed = _rewrite(root, body=False)
        same = {(dep.dependent, dep.target) for dep in deps.check_all(root) if dep.state == deps.SAME}
        worded = _rewrite(root, body=True)
        changed |= worded
        for node in store.iter_nodes(root):
            moved = [link for link in node.links if link.rel in store.TRACKED and link.to in worded
                     and (node.address, link.to) in same]
            for link in moved:
                link.seen, link.seen_path = store.PENDING, ""
            if moved:
                store.save(root, node)
                changed.add(node.address)
    return sorted(changed)


def main() -> None:
    root = store.hive_root(sys.argv[1] if len(sys.argv) > 1 else None)
    changed = migrate(root)
    print(f"Rewrote {len(changed)} file(s) in {root}" if changed else f"Nothing to change in {root}")


if __name__ == "__main__":
    main()
