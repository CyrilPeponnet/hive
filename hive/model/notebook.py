"""The notebook: notes, saved links and to-dos, as a map under each subject.

This is the everyday way in. A person drops a link to read later; an agent
writes down what it found, what is left to do, and what it finished — and
either of them asks `about <subject>` before starting, to see what is already
known and already done.

**Everything has a parent.** A subject is the root. A link, a question or a
note sits under the subject, or under the item it came from: a finding under
the link it was read in, a follow-up under the question that raised it. That
is what makes it a map, and it answers "has this been picked up?" without a
separate flag: an item is picked up when something sits under it, or when it
was marked done with a result ("read it; nothing new").

Every item is an ordinary node, filed in its first subject's folder
(`trip/dates.md`) with its short id stored in it. What it is (its `kind`)
follows from its fields, with nothing to choose:

- a **note** is text: a finding, a decision, a dead end, a plan;
- a **link** carries `url`;
- a **to-do** carries `status: open`, which becomes `done` with a result when
  it has happened;
- a **subject** carries `subject: true` and is kept in `_subjects/`; a
  **project** (a directory tied to the hive) is kept in `_projects/`;
- "sits under" is a `part-of` link from the child to its parent.

The subject is also a tag, and the folder the item is filed in, so browsing the
hive's folders groups a subject's items together.

**Nothing twice.** A note or a to-do that says what an existing one already
says is refused, naming that one: add to it, say this one is new, or — when
it came from another source — corroborate it, which adds that source to the
existing note. Several sessions writing the same finding is how a shared
notebook fills with noise; the same finding from three sources is worth more
than one.

**Staying small.** A note can replace others (`replaces`): it supersedes
them, and they leave every list and every brief while staying readable, with
their history. A subject's own item holds its summary: where things stand,
shown first wherever the subject is. Folding notes and rewriting the summary
is how a subject that grew is brought back to what a reader needs.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from hive.core import okf
from hive.core.store import (
    DEPENDS_ON,
    PENDING,
    PINNED,
    SUBJECTS,
    SUPERSEDES,
    HiveError,
    Link,
    Node,
    clean_tag,
    commit,
    find,
    format_commit,
    handles,
    iter_nodes,
    load,
    new_handle,
    node_path,
    now,
    replacements,
    save,
    valid_address,
    who,
    writer,
)
from hive.model import project
from hive.model.keywords import likeness, terms
from hive.tracking import textlinks
from hive.tracking.remote import is_external

INBOX = "inbox"
OPEN, DONE = "open", "done"
PARENT = "part-of"
EVIDENCE = "evidence"  # `--link <item>:evidence`, written as one of its sources
KINDS = ("note", "todo", "link", "subject", "project")
# The tags Hive acts on; every other `@word` is a person's own and carries no rule
TODO, DEAD_END, UNREAD = "todo", "dead-end", "unread"
RESERVED = (TODO, DONE, DEAD_END, UNREAD, PINNED, "project", "note", "link", "subject")
# Two texts this alike (`hive.keywords.likeness`) say the same thing. Set so that
# none of the distinct notes in the example hives trips it (they reach 0.32)
# while a finding or a to-do written again in other words does.
SAME = 0.4
# What a subject's item said before subjects had summaries: not a summary
_UNSUMMARIZED = "Everything filed under `{}` sits under this node."


# ── small helpers ────────────────────────────────────────────────────────────


def default_subject() -> str:
    """The subject to file under when none is given: this project, else the inbox."""
    node = project.current_node()
    return clean_tag(node.rsplit("/", 1)[-1]) if node else INBOX


def _slug(text: str, words: int = 5) -> str:
    parts = re.findall(r"[a-z0-9]+", text.lower())[:words]
    return "-".join(parts)[:40].strip("-") or "untitled"


def _first_line(text: str) -> str:
    stripped = text.strip()
    return stripped.splitlines()[0].strip() if stripped else ""


def _short(text: str, limit: int) -> str:
    """Cut to `limit` characters, saying so with an ellipsis."""
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _free_address(root: Path, subject: str, slug: str) -> str:
    """An unused address in the subject's folder: `trip/dates`, else `trip/dates-2`, …"""
    base = f"{subject}/{slug}"
    address, n = base, 2
    while load(root, address) is not None:
        address, n = f"{base}-{n}", n + 1
    return address


def _now() -> str:
    return now()


def _by(trigger: str) -> str:
    return who(trigger)


def _check_text(text: str) -> None:
    """Refuse text that has swallowed an option.

    `hive add "$TEXT --under x"` with the quotes in the wrong place files the
    note in the inbox with the option in its body, and says so only in a
    success line. Stopping is kinder than filing it wrong. An option named in
    code (`--about`, or a fenced block) is being written about, not swallowed.
    """
    prose = " ".join(part for code, part in textlinks.segments(text) if not code)
    found = re.search(r"(?:^|\s)(--(?:about|under|result|note|title)\b)", prose)
    if found:
        raise HiveError(
            f"the text contains `{found.group(1)}` — an option was probably swallowed by "
            "quoting. Pass it as a separate argument."
        )


def is_link(node: Node) -> bool:
    return bool(node.metadata.get("url"))


def is_subject_address(address: str) -> bool:
    """True for the address of a subject's node: `_subjects/trip`."""
    return address.startswith(SUBJECTS + "/")


def is_subject(node: Node) -> bool:
    return bool(node.metadata.get("subject"))


def is_todo(node: Node) -> bool:
    return not is_link(node) and node.metadata.get("status") in (OPEN, DONE)


def by_agent(node: Node) -> bool:
    """True when whoever wrote it is not a person (OKF §7: only `human:` actors are)."""
    by = str(node.metadata.get("by") or "")
    return bool(by) and not okf.is_human(by)


def kind(node: Node) -> str:
    """What an item is: a note, a to-do (open or done), a link, a subject or a project (its OKF `type`)."""
    return node.kind


def kind_named(name: str) -> str | None:
    """`@todo`, `@to-do`, `@link`, `@note`, `@subject`, `@project` as a kind; None for anything else."""
    name = name.strip()
    if not name.startswith(okf.LABEL):
        return None
    wanted = clean_tag(name[1:]).replace("-", "")
    return wanted if wanted in okf.TYPES else None


def picked(name: str) -> Callable[[Node], bool] | None:
    """What `@<word>` picks, wherever a subject is asked for; None for a subject's name.

    A kind (`@todo`, `@project`), Hive's labels (`@pinned`, `@done`), or a
    label of a person's own (`@urgent`).
    """
    name = name.strip()
    if not name.startswith(okf.LABEL):
        return None
    kind = kind_named(name)
    if kind:
        return lambda node: node.kind == kind
    word = clean_tag(name[1:])
    if not word:
        raise HiveError("@ what? A kind (@todo), @pinned, @done, or a label of your own (@urgent)")
    if word == PINNED:
        return lambda node: node.pinned
    if word == DONE:
        return lambda node: node.metadata.get("status") == DONE
    return lambda node: has_tag(node, word)


def none_picked(name: str) -> str:
    """What to say when `@<word>` picks nothing."""
    kind = kind_named(name)
    if kind:
        return f"No {okf.TYPES[kind].lower()} items."
    word = clean_tag(name.strip()[1:])
    return f"Nothing is {word}." if word in (PINNED, DONE) else f"Nothing is labelled @{word}."


def label_named(name: str) -> str:
    """`@urgent` as the label an item is given; `@pinned` pins it. A kind or `@done` cannot be given."""
    word = clean_tag(name.strip()[1:])
    if not word:
        raise HiveError("a label needs a name: @urgent")
    if kind_named(name):
        raise HiveError(f"@{word} is what an item is, not a label")
    if word == DONE:
        raise HiveError("an item is @done when it is closed: hive done <item> '<what came of it>'")
    return word


def split_about(about: list[str] | None) -> tuple[list[str], set[str]]:
    """`--about` as subjects, and labels: `heating @urgent` files it in #heating and labels it @urgent."""
    subjects: list[str] = []
    labels: set[str] = set()
    for name in about or []:
        if name.strip().startswith(okf.LABEL):
            labels.add(label_named(name))
        else:
            subjects.append(name)
    return subjects, labels


def _labelled(root: Path, node: Node, labels: set[str], pin: bool = False) -> None:
    """Give `node` its labels; `@pinned` (or `pin`) pins it, unless as many are pinned as every session loads."""
    from hive.views.map import check_pin

    if pin or PINNED in labels:
        check_pin(iter_nodes(root), node.address)
        node.pinned = True
    node.labels |= labels - {PINNED}


def replaces(nodes: list[Node], address: str) -> list[str]:
    """The items `address` replaced: those whose `superseded_by` is it."""
    return [n.address for n in nodes if n.metadata.get("superseded_by") == address]


def section(node: Node) -> str:
    """Where a node shows on a subject page: todo, done, links, notes or subject."""
    if is_subject(node):
        return "subject"
    if is_link(node):
        return "links"
    status = node.metadata.get("status")
    if status == OPEN:
        return "todo"
    if status == DONE:
        return "done"
    return "notes"


def parents_of(node: Node) -> list[str]:
    return [link.to for link in node.links if link.rel == PARENT]


def linked_from(nodes: list[Node], address: str) -> list[tuple[Node, str]]:
    """The items that link to `address`, with the link's type: written as a command or in their text.

    Not where an item sits (`part-of`, shown as what is under it) nor what relies on it
    (`depends-on`, shown with its review state): the other relations, the backlinks.
    """
    return [
        (node, link.rel)
        for node in nodes if node.address != address
        for link in node.links
        if link.to == address and link.rel not in (PARENT, DEPENDS_ON)
    ]


def children_by_parent(nodes: list[Node]) -> dict[str, list[Node]]:
    """For every address, the nodes that sit under it."""
    under: dict[str, list[Node]] = {}
    for node in nodes:
        for parent in parents_of(node):
            under.setdefault(parent, []).append(node)
    return under


def picked_up(node: Node, under: dict[str, list[Node]]) -> bool:
    """True when something sits under the item, or it was marked done."""
    return bool(under.get(node.address)) or node.metadata.get("status") == DONE


def is_dead_end(node: Node) -> bool:
    return DEAD_END in node.labels


# ── tags ─────────────────────────────────────────────────────────────────────


def _topic_file(root: Path) -> Path:
    import hashlib
    import os

    cache = Path(os.environ.get("HIVE_CACHE") or Path.home() / ".cache" / "hive")
    digest = hashlib.sha1(str(root.resolve()).encode()).hexdigest()[:16]  # noqa: S324
    return cache / "topic" / digest


def current_topic(root: Path) -> str:
    """The topic a person is working on in this hive ('' when none): where an `add` with no topic of its own goes.

    It is kept outside the hive, like what was read: looking at a topic is not a change to it.
    """
    path = _topic_file(root)
    name = path.read_text(encoding="utf-8").strip() if path.exists() else ""
    return name if name and load(root, subject_address(name)) is not None else ""


def set_topic(root: Path, name: str) -> None:
    """Make `name` the current topic: `list @x` and `edit @x` do."""
    path = _topic_file(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(name, encoding="utf-8")


def is_topic(root: Path, name: str) -> bool:
    """True for a tag that is a topic: one an item's folder is named after, or one described and not used yet.

    `@meeting-decisions` is; `@competitor`, carried by items filed in `meeting-decisions/`, is one of its sections.
    """
    if load(root, subject_address(name)) is None:
        return False
    carrying = [n for n in iter_nodes(root) if not is_subject(n) and has_tag(n, name)]
    return not carrying or any(n.address.rsplit("/", 1)[0] == name for n in carrying)


def with_topic(root: Path, own: list[str], topic: str) -> list[str]:
    """The tags an `add` files under while `topic` is current: the topic first, unless a tag is another topic.

    Another topic is a tag an item's folder is named after, or one described (`is_topic`). Any other
    tag, new or used inside the topic (`@competitor`), is one of the topic's sections.
    """
    if not topic or topic in own:
        return own
    if any(tag != topic and is_topic(root, tag) for tag in own):
        return own
    return [topic, *own]



def tag_name(word: str) -> str:
    """`@meeting-decisions` (or `#…`, or bare) as the tag it is: `meeting-decisions`."""
    return clean_tag(word.strip().lstrip("@#"))


def is_tag_word(word: str) -> bool:
    """True for an argument that is exactly `@name`: a tag, not a word of the text."""
    return bool(re.fullmatch(r"@[A-Za-z0-9][A-Za-z0-9._-]*", word.strip()))


def split_tags(words: list[str] | None) -> tuple[list[str], set[str]]:
    """Tags as typed (`@heating @todo`): the person's own, in order, and the ones Hive acts on."""
    own: list[str] = []
    reserved: set[str] = set()
    for word in words or []:
        for part in word.replace(",", " ").split():
            name = tag_name(part)
            if not name:
                continue
            if name in ("to-do",):
                name = TODO
            if name in RESERVED:
                reserved.add(name)
            elif name not in own:
                own.append(name)
    return own, reserved


def has_tag(node: Node, name: str) -> bool:
    """True when the item carries the tag: as a subject, or as a label written before tags were one."""
    return name in node.tags or name in node.labels


def _refuse_reserved(reserved: set[str], verb: str) -> None:
    """Say how to get what a reserved tag means, where giving it would bypass its rule."""
    if DONE in reserved or DEAD_END in reserved:
        raise HiveError("an item is closed with what came of it: hive done <item> '<result>' (--dead-end for a dead end)")
    if "project" in reserved:
        raise HiveError("a project is a directory tied to the hive: run hive project init in it")
    if "note" in reserved or "subject" in reserved:
        raise HiveError(f"@{(reserved & {'note', 'subject'}).pop()} is what an item is, not a tag to {verb}")
    if "link" in reserved:
        raise HiveError("an item is a link when it has a URL: give the URL")


# ── nothing twice ────────────────────────────────────────────────────────────


class AlreadySaidError(HiveError):
    """What is being written says what an existing item already says."""

    def __init__(self, node: Node, ref: str) -> None:
        self.node, self.ref = node, ref
        meta = node.metadata
        if meta.get("status") == DONE:
            result = _short(" ".join(str(meta.get("result", "")).split()), 120)
            self.state = f"done {str(meta.get('done', ''))[:10]}".rstrip() + (f": {result}" if result else "")
        elif meta.get("status") == OPEN:
            self.state = "still open"
        else:
            self.state = f"written {str(meta.get('created', ''))[:10]}".rstrip()
        super().__init__(self.advice("--new", f"hive edit {ref.strip('[]')}", "--corroborate"))

    def advice(self, new: str, edit: str, corroborate: str = "") -> str:
        """The refusal, in the words of whoever asked: `new`, `edit` and `corroborate` as they would type them."""
        head = f'this looks like {self.ref} "{_short(self.node.title, 80)}", {self.state}'.rstrip(".") + "."
        if self.node.metadata.get("status") == DONE:
            return f"{head} Pass {new} if it needs doing again."
        if self.node.metadata.get("status") == OPEN:
            return f"{head} Pass {new} if this is something else."
        also = f" If you found it in another source, pass {corroborate} with your evidence to add it there." if corroborate else ""
        return f"{head} Add to it ({edit}), or pass {new} if this says something else.{also}"


def sources(node: Node) -> list[str]:
    """Every source an item gives: its evidence, then each one added since to corroborate it."""
    first = [str(node.metadata["evidence"])] if node.metadata.get("evidence") else []
    later = [
        str(c["evidence"]) for c in node.metadata.get("corroborated") or [] if isinstance(c, dict) and c.get("evidence")
    ]
    return first + later


def corroborate(root: Path, ref: str, evidence: str, trigger: str = "") -> tuple[Node, bool]:
    """Add a source to what an item says, keeping the ones it has: one more reason to believe it.

    The first source is the item's evidence; each one after it is kept with who
    added it and when. What the item says does not change, so nothing that
    relies on it needs review.

    Returns:
        (item, added) — added is False when it already gave this source.
    """
    from hive.tracking import evidence as evidence_files

    evidence = evidence.strip()
    if not evidence:
        raise HiveError("corroborate with what? Give the evidence: a URL, a file, a measurement")
    pinned_files = evidence_files.pin([evidence], trigger=trigger)
    with writer(root):
        node = find(root, ref)
        if evidence in sources(node):
            return node, False
        evidence_files.merge(node, pinned_files)
        if not node.metadata.get("evidence"):
            node.metadata["evidence"] = evidence
        else:
            later = list(node.metadata.get("corroborated") or [])
            node.metadata["corroborated"] = [*later, {"evidence": evidence, "by": _by(trigger), "at": _now()}]
        save(root, node, format_commit("corroborate", node.title, trigger, evidence))
    return load(root, node.address) or node, True


def similar(root: Path, text: str, todo: bool = False, skip: set[str] | None = None) -> Node | None:
    """The current note (or to-do, open or done) that already says what `text` says, if any.

    Compared on their terms (`hive.keywords.likeness`): a note on its whole
    text, a to-do on its first line, which says what to do (the rest may be
    detail, and a done one carries its result). A text of fewer than three
    terms is too short to judge. Replaced items, and those in `skip`, are not
    compared.
    """
    mine = terms(_first_line(text) if todo else text)
    if len(mine) < 3:
        return None
    wanted = ("todo", "done") if todo else ("notes",)
    best, score = None, SAME
    nodes = iter_nodes(root)
    gone = set(replacements(nodes)) | (skip or set())
    for node in nodes:
        if section(node) not in wanted or project.is_project(node.address) or node.address in gone:
            continue
        same = likeness(mine, terms(node.title if todo else f"{node.title}\n{node.content}"))
        if same >= score:
            best, score = node, same
    return best


def _named_by(
    root: Path, text: str, about: list[str] | None, under: list[str] | None,
    depends_on: list[str] | None, links: list[Link],
) -> set[str]:
    """The items a new note names: what it sits under, relies on or links to, by option or in its text.

    A decision restating the finding it rests on names it; so does a summary of the notes it
    links. Saying again what one of those says is the point of the note, not a repeat.
    """
    found = {link.to for link in links}
    places: list[str] = [tag for tag in split_about(about)[0] if tag]
    for ref in [*(under or []), *(depends_on or [])]:
        if is_external(ref):
            continue
        try:
            item = find(root, ref)
        except HiveError:
            continue
        found.add(item.address)
        places.append(item.address.rsplit("/", 1)[0])
    nodes = iter_nodes(root)
    known = {node.address for node in nodes}
    by_handle = {handle: address for address, handle in handles(nodes).items()}

    def short(ref: str) -> tuple[str, str] | None:  # [[id]], [[address|label]]
        key = ref.strip().lstrip("#").removesuffix(".md").strip("[]").lower()
        address = key if key in known else by_handle.get(key)
        if address:
            found.add(address)
        return (address, "") if address else None

    textlinks.expand(text, "_/_", short)
    for folder in dict.fromkeys(places):  # a Markdown link is written from where the note will be
        found |= {address for address, _ in textlinks.links_in(text, f"{folder}/_") if address in known}
    return found


def _refuse_if_said(root: Path, text: str, todo: bool = False, skip: set[str] | None = None) -> Node | None:
    """Raise AlreadySaidError when `text` says what an item already says; an identical open to-do is returned."""
    same = similar(root, text, todo, skip)
    if same is None:
        return None
    if todo and same.metadata.get("status") == OPEN and same.title.lower() == _short(_first_line(text), 200).lower():
        return same
    raise AlreadySaidError(same, "[" + handles(iter_nodes(root))[same.address] + "]")


# ── placing an item on the map ───────────────────────────────────────────────


def find_item(root: Path, ref: str, pool: list[Node] | None = None) -> Node:
    """A notebook item by address, by name, or by a few words of it.

    Args:
        root: The hive.
        ref: An address, a unique bare name, or words to look for.
        pool: The nodes the words may match (default: every current notebook item).
    """
    if pool is None:
        nodes = iter_nodes(root)
        replaced = replacements(nodes)
        pool = [n for n in nodes if section(n) != "subject" and n.address not in replaced]
    return find(root, ref, pool)


def subject_address(name: str) -> str:
    return f"{SUBJECTS}/{name}"


def _ensure_subject(root: Path, name: str) -> str:
    """The subject's own node, created on first use (written, committed with the item)."""
    address = subject_address(name)
    if load(root, address) is None:
        save(
            root,
            Node(
                address=address,
                title=name,
                description=f"Subject: {name}",
                content="",  # its summary, once someone writes one
                tags={name},
                metadata={"subject": True, "handle": new_handle(root, address), "created": _now(), "by": _by("")},
            ),
        )
        index(root)
    return address


def index(root: Path) -> None:
    """Write the hive's `index.md` with its subjects, each with its summary's first line (OKF §8)."""
    from hive.core.store import write_index

    subjects = []
    for node in sorted((n for n in iter_nodes(root) if is_subject(n)), key=lambda n: n.title):
        said = summary(node).splitlines()
        subjects.append((node.title, _short(said[0], 120) if said else ""))
    write_index(root, subjects)


def _place(
    root: Path, about: list[str] | None, under: list[str] | None
) -> tuple[list[str], list[Link]]:
    """Work out an item's subjects and its parent links.

    Given a parent, the item sits under it and — unless told otherwise —
    takes its subjects. Without one, it sits directly under its subjects.
    """
    parents = [find_item(root, ref) for ref in under or []]
    subjects = list(dict.fromkeys(tag for tag in map(clean_tag, about or []) if tag))
    if not subjects and parents:  # the parent's, its folder first: the item sits where its parent is
        subjects = _subjects_of(parents[0])
    if not subjects:
        subjects = [default_subject()]
    if parents:
        targets = [parent.address for parent in parents]
        for name in subjects:  # the subject exists even when nothing sits directly under it
            _ensure_subject(root, name)
    else:
        targets = [_ensure_subject(root, name) for name in subjects]
    return subjects, [Link(to=target, rel=PARENT) for target in dict.fromkeys(targets)]


# ── writing ──────────────────────────────────────────────────────────────────


def parse_link(raw: str) -> tuple[str, str]:
    """`<item>[:<rel>]` → (item, rel). The item may be a URL, which has colons of its own."""
    target, sep, rel = raw.rpartition(":")
    if sep and target and re.fullmatch(r"[a-z][a-z-]*", rel):
        return target, rel
    return raw, "related"


def note(
    root: Path,
    text: str,
    about: list[str] | None = None,
    title: str = "",
    trigger: str = "",
    evidence: str = "",
    under: list[str] | None = None,
    *,
    at: str = "",
    name: str = "",
    description: str = "",
    pin: bool = False,
    links: list[str] | None = None,
    depends_on: list[str] | None = None,
    files: list[str] | None = None,
    new: bool = False,
    replaces: list[str] | None = None,
) -> Node:
    """Write something down, under a subject or under the item it came from.

    Args:
        root: The hive.
        text: The body; its first line is what lists show unless a description is given.
        about: Subjects to file it under (default: the parent's, else this project, else inbox),
            and labels to give it (`@urgent`; `@pinned` pins it).
        title: Default: the first line.
        trigger: Who or what is writing (default: $HIVE_TRIGGER, else operator).
        evidence: How this is known.
        under: The item(s) it came from.
        at: The exact address to put it at (`trip/budget`). Default: in its first
            subject's folder, named after its title (or `name`).
        name: The file's name in its subject's folder: `budget` for `trip/budget`.
        description: The one line lists show. Default: the first line.
        pin: Show it in full to every agent session (`hive context`); refused when
            as many are pinned as every session loads.
        links: More links, as `<item>[:<rel>]`.
        depends_on: Items, here or in another hive, this relies on as they are now.
        files: Files to keep with it (a PDF, a photo), copied into the hive.
        new: Write it even if an existing note seems to say the same thing.
        replaces: Items this one replaces, folded into it: they leave every list
            and brief, stay readable, and what relied on them needs review
            against this one. It takes their subject unless given one.

    Raises:
        AlreadySaidError: an existing note says what this one says (unless `new`).
    """
    from hive.core import files as kept
    from hive.tracking import deps
    from hive.tracking import evidence as evidence_files

    if not text.strip():
        raise HiveError("nothing to note: the text is empty")
    subjects_given, labels = split_about(about)
    about = subjects_given or None
    _check_text(text)
    kept.check(files or [])
    extra: list[Link] = []
    cited: list[str] = []  # `<item>:evidence`: a source, as OKF keeps one
    for raw in links or []:
        target, rel = parse_link(raw)
        if rel == SUPERSEDES:  # `<item>:supersedes`: replaced, as with `replaces`
            replaces = [*(replaces or []), target]
        elif rel == EVIDENCE:
            cited.append(target if is_external(target) else okf.path(find(root, target).address))
        else:
            extra.append(
                deps.external_link(target, rel) if is_external(target) else Link(to=find(root, target).address, rel=rel)
            )
    folded = _replaceable(root, replaces or [])
    if folded and not about and not under:
        about = sorted(folded[0].tags)
    if not new:  # restating what it sits under, relies on or links to is deliberate, not a repeat
        named = _named_by(root, text, about, under, depends_on, extra)
        _refuse_if_said(root, f"{title}\n{text}", skip={old.address for old in folded} | named)
    head = title or _first_line(text)
    # The files its evidence names, pinned as they are now: read again later, a change shows
    pinned_files = evidence_files.pin([evidence], trigger=trigger) if evidence.strip() else []
    if at and not valid_address(at):
        raise HiveError(
            f"bad address {at!r} — a path such as trip/budget: lowercase letters, digits, '.', '_', '-' and '/'"
        )
    with writer(root):
        subjects, parents = _place(root, about, under)
        if name and not at:
            at = f"{subjects[0]}/{_slug(name, words=8)}"
        if at and load(root, at) is not None:
            raise HiveError(f"{at} already exists — change it with `hive edit`")
        address = at or _free_address(root, subjects[0], _slug(head))
        metadata = {"handle": new_handle(root, address), "created": _now(), "by": _by(trigger)}
        said = [source for source in dict.fromkeys([evidence.strip(), *cited]) if source]
        if said:
            metadata["evidence"] = said[0]
        if said[1:]:
            metadata["corroborated"] = [{"evidence": source, "by": _by(trigger), "at": _now()} for source in said[1:]]
        if pinned_files:
            metadata[evidence_files.KEY] = pinned_files
        node = Node(
            address=address,
            title=_short(head, 80),
            # Lists show the description: the title when one is given (the text then need not open with a summary)
            description=_short(description.strip() or title.strip() or _first_line(text), 200),
            content=text.strip(),
            tags=set(subjects),
            links=parents + [link for link in extra if (link.to, link.rel) not in {(p.to, p.rel) for p in parents}],
            metadata=metadata,
        )
        _labelled(root, node, labels, pin)
        if files:
            kept.attach(root, node, files)
        for old in folded:  # OKF §5.4: the old ones say what replaced them
            old.metadata["superseded_by"] = node.address
            save(root, old)
        what = f"{node.title} (replaces {len(folded)})" if folded else node.title
        save(root, node, format_commit("replace" if folded else "note", what, trigger, evidence))
    for ref in depends_on or []:
        target = ref if is_external(ref) else find(root, ref).address
        deps.depend(root, node.address, target, trigger, evidence)
    return load(root, node.address) or node


def _replaceable(root: Path, refs: list[str]) -> list[Node]:
    """The items a new note is to replace, each checked: a current note, link or finished to-do."""
    nodes = iter_nodes(root)
    replaced = replacements(nodes)
    found: list[Node] = []
    for ref in refs:
        node = find_item(root, ref)  # a tag's own item is never what a few words mean here
        if node.address in replaced:
            raise HiveError(f"{node.title} was already replaced by {replaced[node.address]}: replace that one")
        if is_subject(node) or project.is_project(node.address):
            raise HiveError(f"{node.title} is a {kind(node)}: only notes, links and finished to-dos can be replaced")
        if node.metadata.get("status") == OPEN:
            raise HiveError(f"{node.title} is still to do: close it first (hive done), or drop it")
        if all(node.address != other.address for other in found):
            found.append(node)
    return found


def summary(node: Node) -> str:
    """A subject's summary: where things stand, as someone last wrote it ('' when nobody has)."""
    text = node.content.strip()
    return "" if text == _UNSUMMARIZED.format(node.title) else text


def summarize(root: Path, subject: str, text: str, trigger: str = "", evidence: str = "") -> Node:
    """Write where things stand in a subject (a tag's description); it is shown first wherever the subject is.

    A tag nothing carries yet is made with it: an idea can start from what it is.
    """
    name = tag_name(subject)
    if not name:
        raise HiveError("describe which tag? Give @<tag>")
    if name in RESERVED:
        raise HiveError(f"@{name} is one Hive acts on: it has no description of its own")
    if not text.strip():
        raise HiveError(f"say what @{name} is: the text is empty")
    with writer(root):
        _ensure_subject(root, name)
        node = load(root, subject_address(name))
        assert node is not None
        node.content = text.strip()
        mark_summarized(node, trigger)
        if evidence.strip():
            node.metadata["evidence"] = evidence.strip()
        save(root, node)
        index(root)
        commit(root, format_commit("describe", f"@{name}", trigger, evidence))
    return load(root, node.address) or node


def mark_summarized(node: Node, trigger: str = "") -> None:
    """Stamp a subject's item as summarized now, by whoever is writing: its OKF `generated`."""
    node.metadata["created"] = _now()
    node.metadata["by"] = _by(trigger)


def since_summary(node: Node, nodes: list[Node]) -> int:
    """How many items of the subject were added or finished after its summary was written.

    Not the day it was written: a topic described first and filled in right after is not out of date.
    """
    stamp = str(node.metadata.get("created") or "")
    if not stamp:
        return 0
    stamp = stamp[:10] + "T23:59:59Z"
    replaced = replacements(nodes)
    return sum(
        1
        for other in nodes
        if node.title in other.tags and not is_subject(other) and other.address not in replaced
        and max(str(other.metadata.get("created") or ""), str(other.metadata.get("done") or "")) > stamp
    )


def save_link(
    root: Path,
    url: str,
    about: list[str] | None = None,
    note_text: str = "",
    title: str = "",
    trigger: str = "",
    under: list[str] | None = None,
    *,
    read: bool = False,
    name: str = "",
) -> tuple[Node, bool]:
    """Keep a link for later; with `read`, a link already read, its text saying what it found there.

    A link that is already saved is not saved twice: the subjects are added
    to the existing node instead.

    Returns:
        (node, created) — created is False when the link was already there.
    """
    url = url.strip()
    if not re.match(r"^https?://\S+$", url):
        raise HiveError(f"not a link: {url!r} (expected http:// or https://)")
    _check_text(note_text)
    about, labels = split_about(about)
    with writer(root):
        subjects, links = _place(root, about, under)
        existing = next((n for n in iter_nodes(root) if n.metadata.get("url") == url), None)
        if existing is not None:
            existing.tags |= set(subjects)
            _labelled(root, existing, labels)
            have = {(link.to, link.rel) for link in existing.links}
            existing.links += [link for link in links if (link.to, link.rel) not in have]
            if note_text.strip():
                existing.content = existing.content.rstrip() + "\n\n" + note_text.strip()
            if read and existing.metadata.get("status") != DONE:
                existing.metadata.update({"status": DONE, "done": _now(), "done_by": _by(trigger)})
            save(root, existing, format_commit("save", existing.title, trigger))
            return existing, False
        shown = re.sub(r"^https?://(www\.)?", "", url).rstrip("/")
        address = (f"{subjects[0]}/{_slug(name, words=8)}" if name.strip()
                   else _free_address(root, subjects[0], _slug(title or shown)))
        if name.strip() and load(root, address) is not None:
            raise HiveError(f"{address} already exists — give it another --name")
        node = Node(
            address=address,
            title=_short(title or shown, 80),
            description=_short(_first_line(note_text) or shown, 200),
            content=(url + ("\n\n" + note_text.strip() if note_text.strip() else "")),
            tags=set(subjects),
            links=links,
            metadata={"url": url, "handle": new_handle(root, address), "created": _now(), "by": _by(trigger)},
        )
        if read:  # what it says is written: nothing is left to read
            node.metadata.update({"status": DONE, "done": node.metadata["created"], "done_by": node.metadata["by"]})
        _labelled(root, node, labels)
        save(root, node, format_commit("save", node.title, trigger))
    return node, True


def todo(
    root: Path,
    text: str,
    about: list[str] | None = None,
    trigger: str = "",
    under: list[str] | None = None,
    new: bool = False,
    *,
    name: str = "",
    depends_on: list[str] | None = None,
) -> tuple[Node, bool]:
    """Add something to do.

    Args:
        new: Add it even if an existing to-do, open or done, seems to be the same.
        name: Its file name in its subject's folder, so a later command can name it exactly.
        depends_on: Items, here or in another hive, it relies on as they are now.

    Returns:
        (node, created) — created is False when the same open to-do already exists.

    Raises:
        AlreadySaidError: an existing to-do is this one in other words, or was done already.
    """
    head = _first_line(text)
    if not head:
        raise HiveError("nothing to do: the text is empty")
    _check_text(text)
    about, labels = split_about(about)
    if not new:
        listed = _refuse_if_said(root, text, todo=True)
        if listed is not None:
            return listed, False
    with writer(root):
        subjects, links = _place(root, about, under)
        for existing in todos(root, subjects[0]):
            if existing.title.lower() == _short(head, 200).lower():
                return existing, False
        address = f"{subjects[0]}/{_slug(name, words=8)}" if name.strip() else _free_address(root, subjects[0], _slug(head))
        if name.strip() and load(root, address) is not None:
            raise HiveError(f"{address} already exists — give it another --name")
        node = Node(
            address=address,
            title=_short(head, 200),
            description=_short(head, 200),
            content=text.strip(),
            tags=set(subjects),
            links=links,
            metadata={"status": OPEN, "handle": new_handle(root, address), "created": _now(), "by": _by(trigger)},
        )
        _labelled(root, node, labels)
        save(root, node, format_commit("todo", node.title, trigger))
    if depends_on:
        from hive.tracking import deps

        for ref in depends_on:
            target = ref if is_external(ref) else find(root, ref).address
            deps.depend(root, node.address, target, trigger)
    return load(root, node.address) or node, True


def todos(root: Path, subject: str | None = None, status: str = OPEN) -> list[Node]:
    """To-dos with the given status, oldest first; one subject or all."""
    nodes = iter_nodes(root)
    replaced = replacements(nodes)
    found = [
        node
        for node in nodes
        if is_todo(node)
        and node.address not in replaced
        and node.metadata.get("status") == status
        and (subject is None or subject in node.tags)
    ]
    key = "done" if status == DONE else "created"
    return sorted(
        found, key=lambda n: (str(n.metadata.get(key, "")), n.address), reverse=status == DONE
    )


def unread_links(root: Path, subject: str | None = None) -> list[Node]:
    """Saved links nothing sits under yet and nobody has marked done."""
    nodes = iter_nodes(root)
    under = children_by_parent(nodes)
    replaced = replacements(nodes)
    return [
        node
        for node in nodes
        if is_link(node) and node.address not in replaced and not picked_up(node, under)
        and (subject is None or subject in node.tags)
    ]


def _closable(root: Path, ref: str) -> Node:
    """What `done` closes: an open to-do first, then an unread link — a few words matching one of each mean the to-do."""
    open_todos = todos(root)
    try:
        return find_item(root, ref, open_todos)
    except HiveError as error:
        if re.search(r"matches \d+ items", str(error)):  # several to-dos: say which, rather than look further
            raise
    return find_item(root, ref, open_todos + unread_links(root))


def done(root: Path, ref: str, result: str = "", trigger: str = "", *, dead_end: bool = False) -> Node:
    """Mark a to-do done, or a link dealt with, saying what came of it.

    The result is the point: "done" tells the next reader not to do it again,
    the result tells them what was found. For a link with nothing worth a
    note, the result is how it stops looking unread. A dead end (`dead_end`)
    is closed too, labelled so nobody explores it again; it needs its reason.
    """
    _check_text(result)
    if dead_end and not result.strip():
        raise HiveError("a dead end needs its reason, so nobody tries it again: hive done <item> '<why>' --dead-end")
    with writer(root):
        node = _closable(root, ref)
        if not (is_todo(node) or is_link(node)):
            raise HiveError(f"{node.address} is a note, not a to-do or a link")
        if node.metadata.get("status") == DONE:
            raise HiveError(f"{node.address} is already done")
        node.metadata.update({"status": DONE, "done": _now(), "done_by": _by(trigger)})
        if dead_end:
            node.labels.add(DEAD_END)
        if result.strip():
            node.metadata["result"] = result.strip()
            node.content = node.content.rstrip() + "\n\n**Result.** " + result.strip()
        save(root, node, format_commit("dead end" if dead_end else "done", node.title, trigger, result))
    return node


def _first_tag(node: Node) -> str:
    """The tag an item's folder is named after: what an item placed under it takes."""
    return _subjects_of(node)[0] if node.tags else default_subject()


def add(
    root: Path,
    text: str = "",
    url: str = "",
    tags: list[str] | None = None,
    under: list[str] | None = None,
    *,
    links: list[str] | None = None,
    evidence: str = "",
    files: list[str] | None = None,
    name: str = "",
    title: str = "",
    description: str = "",
    new: bool = False,
    replaces: list[str] | None = None,
    trigger: str = "",
) -> tuple[Node, bool]:
    """Add an item: what it is follows from its tags and whether it has a URL.

    `@todo` makes it something to do; a URL makes it a link, read when the text
    says what it found there (`@unread` keeps it to read: the text says why);
    `@pinned` pins it. Every other tag is the person's own: the first one names
    its folder. Placed under another item, it takes that item's first tag (and
    only that one), so a lead under a `@feature` is in the same topic without
    being a feature itself.

    Args:
        links: `<item>[:<type>]`, the type any word (`covers`); `depends-on` is pinned
            to the item as it is now, `evidence` adds it as a source.

    Returns:
        (node, created) — created is False when it was already there (the same open
        to-do, or a link already saved).
    """
    from hive.model import actions

    own, reserved = split_tags(tags)
    _refuse_reserved(reserved, "add")
    url = url.strip()
    if UNREAD in reserved and not url:
        raise HiveError("@unread is for a link: give its URL")
    if TODO in reserved and url:
        raise HiveError("a link is read, not done: add it without @todo (and with @unread to read it later)")
    if under:
        home = _first_tag(find_item(root, under[0]))
        own = [home, *(tag for tag in own if tag != home)]
    about = [*own, *([f"@{PINNED}"] if PINNED in reserved else [])] or None
    relied: list[str] = []
    others: list[str] = []
    for raw in links or []:
        target, rel = parse_link(raw)
        if not is_external(target):
            find(root, target)  # what it links to is there, before anything is written
        (relied if rel == DEPENDS_ON else others).append(target if rel == DEPENDS_ON else raw)
    if url:
        read = UNREAD not in reserved and bool(text.strip())
        # Named by its address (otter.ai); the text says what was found there, or why to read it
        node, created = save_link(root, url, about, text, title, trigger, under, read=read, name=name)
        for raw in others:
            target, rel = parse_link(raw)
            actions.link(root, node.address, target, rel, trigger)
        for target in relied:
            from hive.tracking import deps

            deps.depend(root, node.address, target if is_external(target) else find(root, target).address, trigger)
        return load(root, node.address) or node, created
    if TODO in reserved:
        node, created = todo(root, text, about, trigger, under, new, name=name, depends_on=relied)
        if created:
            for raw in others:
                target, rel = parse_link(raw)
                actions.link(root, node.address, target, rel, trigger)
            if evidence.strip():
                actions.edit(root, node.address, evidence=evidence, trigger=trigger)
        return load(root, node.address) or node, created
    node = note(
        root, text, about, title, trigger, evidence, under, name=name, description=description, links=others,
        depends_on=relied, files=files, new=new, replaces=replaces,
    )
    return node, True


def to_section(root: Path, ref: str, tag: str, trigger: str = "") -> tuple[list[Node], bool]:
    """Turn a heading note ("Competitors") into a section: what sits under it gets `tag` and leaves it.

    Each item directly under the note is given the tag and put back at the top of its topic, keeping
    what sits under it; the note's own words, past its title, become the tag's description; then the
    note goes, unless something else still links to it. One commit.

    Returns:
        (the items moved, whether the note was dropped).
    """
    from hive.core.store import batch

    name = tag_name(tag)
    if not name or name in RESERVED:
        raise HiveError("a section is a tag of your own: --as-section @<tag>")
    note_item = find_item(root, ref)
    if not is_tag_word(f"@{name}"):
        raise HiveError(f"@{name} is not a tag")
    kids = children_by_parent(iter_nodes(root)).get(note_item.address, [])
    if not kids:
        raise HiveError(f"nothing sits under {note_item.title}: it is not a heading")
    body = note_item.content.strip()
    first, _, rest = body.partition("\n")
    said = rest.strip() if first.strip().rstrip(".:").lower() == note_item.title.rstrip(".:…").lower() else body
    said = "" if said.strip().rstrip(".:").lower() == note_item.title.rstrip(".:…").lower() else said
    moved: list[Node] = []
    with batch(root, f"{note_item.title} becomes @{name}", trigger):
        if said:
            summarize(root, name, said, trigger)
        for kid in kids:
            node, _ = move(root, kid.address, None, None, trigger, top=True)
            moved.append(retag(root, node.address, [f"@{name}"], None, trigger))
        still = [n for n in iter_nodes(root) if any(link.to == note_item.address for link in n.links)]
        if not still:
            drop(root, note_item.address, trigger=trigger)
    return moved, not still


def retag(
    root: Path, ref: str, add_tags: list[str] | None = None, remove: list[str] | None = None, trigger: str = ""
) -> Node:
    """Give an item tags and take others off, as one change.

    Tags are the person's own (`@competitor`) or `@pinned`. An item that loses the
    tag its folder is named after moves to its first remaining one, and every link
    to it follows; one given a tag while it was only in the inbox leaves the inbox.
    `@todo`, `@done`, `@dead-end` and `@unread` are given by `add` and `done`, not here.
    """
    from hive.core.store import batch
    from hive.model import actions

    added, reserved_added = split_tags(add_tags)
    removed, reserved_removed = split_tags(remove)
    for reserved in (reserved_added, reserved_removed):
        if reserved - {PINNED}:
            word = sorted(reserved - {PINNED})[0]
            if word == TODO:
                raise HiveError("@todo is given when it is added (hive add '<what>' @todo) and taken off by hive done")
            if word == UNREAD:
                raise HiveError("a link stops being unread when it is read: hive done <link> '<what it says>'")
            _refuse_reserved(reserved, "give")
    if not (added or removed or reserved_added or reserved_removed):
        raise HiveError("tag it how? Give @<tag> to add, or --remove @<tag>")
    node = find_item(root, ref)
    if is_subject(node):
        raise HiveError("a tag's own item is not tagged; tag the items under it")
    tags_now = [tag for tag in _subjects_of(node) if tag not in removed]
    tags_now += [tag for tag in added if tag not in tags_now]
    if added and tags_now != [INBOX] and INBOX in tags_now and INBOX not in added:
        tags_now.remove(INBOX)  # filed now: out of the inbox
    if not tags_now:
        raise HiveError(f"{node.title} would have no tag left: give it another one first")
    labels_off = [f"@{tag}" for tag in removed if tag in node.labels]
    folder = node.address.rsplit("/", 1)[0]
    with batch(root, f"tag {node.title}", trigger):
        if folder in node.tags and folder not in tags_now:  # the tag its folder is named after is gone: it follows
            # into the first tag just given, if any: `tag x @sources @anthropic --remove @sources-anthropic`
            first = next((t for t in added if t in tags_now), tags_now[0])
            node, _ = move(root, node.address, [first, *(t for t in tags_now if t != first)], None, trigger)
        elif set(tags_now) != node.tags:
            for name in tags_now:
                _ensure_subject(root, name)
            actions.tag(root, node.address, [t for t in tags_now if t not in node.tags],
                        [t for t in node.tags if t not in tags_now], trigger)
            _prune_subjects(root)
        pins_on = [f"@{PINNED}"] * (PINNED in reserved_added)
        pins_off = [f"@{PINNED}"] * (PINNED in reserved_removed)
        if pins_on or pins_off or labels_off:
            actions.tag(root, node.address, pins_on, pins_off + labels_off, trigger)
    return load(root, node.address) or node


def move(
    root: Path,
    ref: str,
    about: list[str] | None = None,
    under: list[str] | None = None,
    trigger: str = "",
    *,
    top: bool = False,
    branch: bool = False,
) -> tuple[Node, bool]:
    """Put an item somewhere else on the map: other subjects, another parent.

    Its file follows its first subject's folder, and every link pointing at it
    is rewritten in the same commit, so nothing that refers to it breaks. Its
    handle stays the same. A dependency reviewed against an earlier version
    remembers where the item was then, so what changed since can still be shown.

    Given only subjects, an item under another item stays under it; `top`
    puts it directly under its subjects instead. `branch` moves what sits under
    it too, each item keeping its parent, all taking the item's new subjects.

    Returns:
        (node, renamed) — renamed is True when the file moved.
    """
    if not about and not under and not top:
        raise HiveError("move it where? Give --about <subject>, --under <item>, or --top")
    if top and under:
        raise HiveError("--top puts it directly under its subjects: give it or --under, not both")
    if split_about(about)[1]:
        raise HiveError("a label is not a place: give it with hive tag <item> --add @<label>")
    if branch:
        return _move_branch(root, ref, about, under, trigger, top)
    with writer(root):
        node = find_item(root, ref)
        if is_subject(node):
            raise HiveError("a subject cannot be moved; move the items under it")
        old = node.address
        kept = [] if under or top else [p for p in parents_of(node) if not is_subject_address(p)]
        if kept:  # only its subjects change: it stays where it sits
            subjects, links = _place(root, about, kept)
        else:
            if under and not about:  # it takes its new parent's topic, and keeps its own tags (its sections)
                home = _first_tag(find_item(root, under[0]))
                folder = old.rsplit("/", 1)[0]
                about = [home, *(t for t in _subjects_of(node) if t not in (home, folder))]
            subjects, links = _place(root, about or (_subjects_of(node) if top else None), under)
        if any(link.to == old for link in links):
            raise HiveError("an item cannot sit under itself")
        nodes = iter_nodes(root)
        node.metadata.setdefault("handle", handles(nodes)[old])
        node.tags = set(subjects)
        node.links = [link for link in node.links if link.rel != PARENT] + links
        target = f"{subjects[0]}/{old.rsplit('/', 1)[-1]}"
        renamed = target != old
        if renamed:
            if load(root, target) is not None:
                target = _free_address(root, subjects[0], old.rsplit("/", 1)[-1])
            node.address = target
            # Its text's own links were written from where it was: write them from where it is
            node.content = textlinks.retarget(node.content, old, {}, now=target)
            for other in nodes:
                replaced = other.metadata.get("superseded_by") == old
                if other.address == old or not (replaced or any(link.to == old for link in other.links)):
                    continue
                if replaced:  # what it replaced still says by what, where that is now
                    other.metadata["superseded_by"] = target
                other.content = textlinks.retarget(other.content, other.address, {old: target})
                for link in other.links:
                    if link.to == old:
                        if link.rel == DEPENDS_ON and link.seen not in ("", PENDING) and not link.seen_path:
                            link.seen_path = old  # the version it was reviewed against is there
                        link.to = target
                save(root, other)
            gone = node_path(root, old)
            gone.unlink()
            if gone.parent != root and not any(gone.parent.iterdir()):
                gone.parent.rmdir()  # the folder its last item left
        save(root, node)
        _prune_subjects(root)
        commit(root, format_commit("move", node.title, trigger))
    return node, renamed


def _subjects_of(node: Node) -> list[str]:
    """An item's subjects, the one its folder is named after first."""
    folder = node.address.rsplit("/", 1)[0]
    return sorted(node.tags, key=lambda tag: (tag != folder, tag))


def tags_of(node: Node) -> list[str]:
    """An item's tags as they are shown: the one its folder is named after first, then the others."""
    return _subjects_of(node)


def descendants(root: Path, address: str) -> list[str]:
    """What sits under an item, at any depth, nearest first; each once."""
    under: dict[str, list[str]] = {}
    for other in iter_nodes(root):
        for parent in parents_of(other):
            under.setdefault(parent, []).append(other.address)
    found: list[str] = []
    queue = list(under.get(address, []))
    while queue:
        child = queue.pop(0)
        if child != address and child not in found:
            found.append(child)
            queue += under.get(child, [])
    return found


def _move_branch(
    root: Path, ref: str, about: list[str] | None, under: list[str] | None, trigger: str, top: bool
) -> tuple[Node, bool]:
    """Move an item and everything under it, as one commit: each keeps its parent, all take its subjects."""
    from hive.core.store import batch

    head = find_item(root, ref)
    below = descendants(root, head.address)
    if any(find_item(root, parent).address in below for parent in under or []):
        raise HiveError("it cannot go under something that sits under it")
    with batch(root, f"move {head.title} and {len(below)} under it", trigger):
        moved, renamed = move(root, head.address, about, under, trigger, top=top)
        subjects = _subjects_of(moved)
        for address in below:  # nearest first: each one's parent is already in place
            move(root, address, subjects, None, trigger)
    return load(root, moved.address) or moved, renamed


def picked_items(
    root: Path, name: str, verb: str, leave_out: set[str] | None = None, keep: Callable[[Node], bool] | None = None,
    *, history: bool = False,
) -> list[str]:
    """The addresses of every current item `@<word>` picks, for a command that changes them all.

    `history`: items another one replaced too, which keep their tags and folder (retagging every
    item with a tag must take them along, or they are left in a tag that is gone).

    Raises:
        HiveError: `name` is not `@<word>`, or it picks nothing (`verb` says what was not done).
    """
    pick = picked(name)
    if pick is None:
        raise HiveError(f"{name!r} is not a label or a kind: give @<label>, or one item")
    nodes = iter_nodes(root)
    replaced = replacements(nodes)
    candidates = [
        n for n in nodes
        if pick(n) and not is_subject(n) and (history or n.address not in replaced) and n.address not in (leave_out or set())
    ]
    found = sorted(n.address for n in candidates if keep is None or keep(n))
    if not found:
        said = f"Nothing with {name.strip()} is left to {verb}." if candidates else f"{none_picked(name)} Nothing to {verb}."
        raise HiveError(said)
    return found


def move_all(
    root: Path, name: str, about: list[str] | None = None, under: list[str] | None = None, trigger: str = "",
    *, top: bool = False,
) -> list[tuple[Node, bool]]:
    """Move every item `@<word>` picks (`@models`, `@todo`) the same way, as one commit, or none.

    The item they go under is left where it is, even when it carries the label
    too: it cannot sit under itself.

    Returns:
        (node, renamed) for each item moved, as `move` gives them.
    """
    from hive.core.store import batch

    if not about and not under and not top:
        raise HiveError("move them where? Give --about <subject>, --under <item>, or --top")
    staying = {find_item(root, ref).address for ref in under or []}
    chosen = picked_items(root, name, "move", staying)
    where = " ".join([*(f"under {ref}" for ref in under or []), *(f"#{clean_tag(s)}" for s in about or [])])
    with batch(root, f"move {name.strip()} {where}".strip(), trigger):
        return [move(root, address, about, under, trigger, top=top) for address in chosen]


def drop(root: Path, ref: str, force: bool = False, trigger: str = "") -> Node:
    """Remove an item for good.

    Refused while anything sits under it or links to it, unless forced — in
    which case those links are removed with it.
    """
    with writer(root):
        node = find_item(root, ref)
        inbound = [n for n in iter_nodes(root) if any(link.to == node.address for link in n.links)]
        if inbound and not force:
            listed = ", ".join(n.address for n in inbound[:5])
            raise HiveError(
                f"{len(inbound)} item(s) sit under or link to {node.address} ({listed}). "
                "Move them first, or pass --force to cut those links."
            )
        for other in inbound:
            other.links = [link for link in other.links if link.to != node.address]
            save(root, other)
        node_path(root, node.address).unlink()
        _prune_subjects(root)
        from hive.core import files

        files.prune(root)
        commit(root, format_commit("drop", node.title, trigger))
    return node


def drop_tag(root: Path, tag: str, trigger: str = "") -> str:
    """Remove a tag's own item, its description, once nothing carries the tag any more."""
    name = tag_name(tag)
    node = load(root, subject_address(name))
    carrying = [n for n in iter_nodes(root) if not is_subject(n) and has_tag(n, name)]
    if node is None and not carrying:  # gone already, with its last item: nothing to do
        return name
    if carrying or node is None:
        raise HiveError(f"{len(carrying)} item(s) still carry @{name}: take it off them first "
                        f"(hive tag @{name} --remove @{name}), or drop them with hive drop @{name} --force")
    with writer(root):
        node_path(root, node.address).unlink()
        index(root)
        commit(root, format_commit("drop", f"@{name}", trigger))
    return name


def _prune_subjects(root: Path) -> None:
    """Remove a subject's node once nothing is filed under it any more, unless it says what the tag is."""
    nodes = iter_nodes(root)
    for node in nodes:
        if is_subject(node) and not summary(node) and not any(
            other is not node and (node.title in other.tags or node.address in parents_of(other))
            for other in nodes
        ):
            node_path(root, node.address).unlink()
    index(root)


# ── reading ──────────────────────────────────────────────────────────────────


def subjects(root: Path) -> dict[str, dict[str, int]]:
    """Every subject, with how much is filed under it."""
    nodes = iter_nodes(root)
    under = children_by_parent(nodes)
    replaced = replacements(nodes)
    found: dict[str, dict[str, int]] = {}
    for node in nodes:
        if node.address in replaced:
            continue
        where = section(node)
        for tag in node.tags:
            counts = found.setdefault(tag, {"todo": 0, "done": 0, "notes": 0, "links": 0, "unread": 0})
            if where == "subject":
                continue
            counts[where] += 1
            if where == "links" and not picked_up(node, under):
                counts["unread"] += 1
    return dict(sorted(found.items()))


@dataclass
class Page:
    """A subject as a map: its top-level items by section, and what sits under each."""

    subject: str
    sections: dict[str, list[Node]] = field(default_factory=dict)
    under: dict[str, list[Node]] = field(default_factory=dict)
    read: set[str] = field(default_factory=set)  # links picked up, counting what was folded since

    def __bool__(self) -> bool:
        return any(self.sections.values())

    def unread(self, node: Node) -> bool:
        return is_link(node) and node.address not in self.read

    @staticmethod
    def listed_at_top(node: Node) -> bool:
        """True for what has its own entry at the top even when it sits under something."""
        return section(node) in ("todo", "links")


def about(root: Path, subject: str) -> Page:
    """Everything filed under a subject, as someone starting work wants it.

    Top-level items are grouped as `todo` (oldest first), `links` (unread
    first), `notes` (newest first) and `done` (most recent first).
    An item that sits under another one is in `under`, keyed by its parent's
    address, and is not listed again at the top — except open to-dos and
    links, which always are (`listed_at_top`).

    `@todo`, `@link`, `@note`, `@project`: every item of that kind, whatever
    its subject; `@pinned`, `@done`, `@urgent`: every item with that label.
    """
    pick = picked(subject)
    subject = subject.strip() if pick else clean_tag(subject)
    nodes = iter_nodes(root)
    replaced = replacements(nodes)
    mine = [
        n for n in nodes
        if (pick(n) if pick else subject in n.tags) and not is_subject(n) and n.address not in replaced
    ]
    inside = {n.address for n in mine}
    everything_under = children_by_parent(nodes)  # a finding folded into another note was still read
    page = Page(
        subject, {key: [] for key in ("todo", "links", "notes", "done")},
        read={n.address for n in mine if is_link(n) and picked_up(n, everything_under)},
    )
    for node in mine:
        nested = [parent for parent in parents_of(node) if parent in inside]
        for parent in nested:
            page.under.setdefault(parent, []).append(node)
        # What is left to do, and every source, is listed at the top wherever it
        # sits on the map: a follow-up or a link filed under a finished task
        # must not be hidden inside it.
        if not nested or section(node) in ("todo", "links"):
            page.sections[section(node)].append(node)

    def made(n: Node) -> tuple[str, str]:
        return (str(n.metadata.get("created", "")), n.address)

    page.sections["todo"].sort(key=made)
    page.sections["notes"].sort(key=made, reverse=True)
    page.sections["links"].sort(key=lambda n: (not page.unread(n), *made(n)))
    page.sections["done"].sort(key=lambda n: str(n.metadata.get("done", "")), reverse=True)
    for kids in page.under.values():
        kids.sort(key=made)
    return page


def about_text(root: Path, subject: str | None = None, whole: bool = False) -> str:
    """`about`, as compact text for an agent (see `hive.brief`)."""
    from hive.views import brief

    return brief.about_text(root, subject, whole)
