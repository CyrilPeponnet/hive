"""Writing or changing an item in your own editor: $VISUAL, else $EDITOR, else vi.

The editor gets the parts a person writes — title, description, source, and the
text — as a small markdown file:

    ---
    title: Hotels
    description: Shinjuku 4–8, Kyoto 8–12
    evidence: the itinerary of 4 October
    ---
    Thirteen nights, to book by 31 January…

The lines between `---` are plain `name: value`, not YAML: a title may contain a
colon or a quote without anything breaking. Subjects, links, files and reviews
are not in it, so they cannot be broken by accident; they have their own
commands. Saving it unchanged, or empty, cancels. If what comes back cannot be
read, the editor opens again with what is wrong written at the top.
"""

import os
import re
import shlex
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from hive.core.store import HiveError

FIELDS = ("title", "description", "evidence")

EDITING = (
    "Change what you like, then save and close. Save it unchanged to cancel.",
    "evidence: how this is known (its source). Changing the text below flags what relies on it.",
    "Tags, links and files are kept: hive tag, hive link, hive edit --under / --attach.",
)
SUMMARY = (
    "Write where things stand in this subject, then save and close. Save it unchanged to cancel.",
    "It comes first wherever the subject is shown: keep it to what a newcomer needs. evidence: what it rests on.",
)
WRITING = (
    "Write the note below the second ---, then save and close. Leave it empty to cancel.",
    "title and description default to the first line; evidence: how you know it.",
)
_PROBLEM = "# ✗ "
_TRIES = 5  # times the editor is reopened over a problem before giving up


@dataclass
class Fields:
    title: str = ""
    description: str = ""
    evidence: str = ""
    text: str = ""


def available() -> bool:
    """True when a person is at a terminal to edit in."""
    return sys.stdin.isatty() and sys.stdout.isatty()


def command() -> list[str]:
    return shlex.split(os.environ.get("VISUAL") or os.environ.get("EDITOR") or "vi")


def render(fields: Fields, help_lines: tuple[str, ...]) -> str:
    comments = "".join(f"# {line}\n" for line in help_lines)
    values = "".join(f"{key}: {' '.join(getattr(fields, key).split())}\n" for key in FIELDS)
    return f"---\n{comments}{values}---\n{fields.text.strip()}\n"


def parse(text: str) -> Fields:
    """What came back from the editor. Raises ValueError, saying what is wrong, when it cannot be read."""
    lines = [line for line in text.splitlines() if not line.startswith(_PROBLEM)]
    while lines and not lines[0].strip():
        lines.pop(0)
    if not lines or lines[0].strip() != "---" or "---" not in [line.strip() for line in lines[1:]]:
        raise ValueError("the two --- lines around title, description and evidence are missing")
    end = 1 + [line.strip() for line in lines[1:]].index("---")
    fields = Fields(text="\n".join(lines[end + 1 :]).strip())
    for number, line in enumerate(lines[1:end], start=2):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        found = re.match(r"\s*([A-Za-z_]+)\s*:(.*)$", line)
        if not found:
            raise ValueError(f"line {number} should read `name: value`: {line.strip()[:60]!r}")
        key, value = found.group(1).lower(), found.group(2).strip()
        if key not in FIELDS:
            raise ValueError(f"line {number}: only {', '.join(FIELDS)} can be set here, not {key!r}")
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        setattr(fields, key, value.strip())
    return fields


def run(fields: Fields, help_lines: tuple[str, ...], name: str) -> Fields | None:
    """Open `fields` in the editor until they read back; None when the person cancels."""
    with tempfile.TemporaryDirectory(prefix="hive-") as tmp:
        path = Path(tmp) / f"{name or 'note'}.md"
        original = render(fields, help_lines)
        path.write_text(original, encoding="utf-8")
        shown = original
        for _ in range(_TRIES):
            try:
                done = subprocess.run([*command(), str(path)])
            except FileNotFoundError:
                raise HiveError(f"no editor called {command()[0]!r}: set $EDITOR (e.g. export EDITOR=nano)") from None
            if done.returncode != 0:
                raise HiveError("the editor stopped with an error; nothing was saved")
            text = path.read_text(encoding="utf-8")
            if not text.strip() or text in (original, shown):
                return None  # emptied, untouched, or left as it was after a problem
            try:
                return parse(text)
            except ValueError as problem:
                clean = "\n".join(line for line in text.splitlines() if not line.startswith(_PROBLEM))
                shown = f"{_PROBLEM}{problem} — fix it, or empty the file to cancel\n{clean}\n"
                path.write_text(shown, encoding="utf-8")
        raise HiveError(f"still not readable after {_TRIES} tries; nothing was saved")
