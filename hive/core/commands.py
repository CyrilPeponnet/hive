"""A command as the one reading types it: `hive keep 3f2a --snapshot` in a terminal, `hive_keep(item="3f2a",
snapshot=true)` for an agent, which reads a hint in a terminal's words as a shell command (measured)."""

import json
from contextvars import ContextVar

AGENT: ContextVar[bool] = ContextVar("hive_agent", default=False)  # set while a tool answers an agent
HUB: ContextVar[str] = ContextVar("hive_hub", default="")  # at the one address, the hive this part of an answer is of: told how once, above
ROOM: ContextVar[int] = ContextVar("hive_room", default=0)  # that part's share of the room, in characters; 0: all of it
FULL: ContextVar[bool] = ContextVar("hive_full", default=False)  # the agent asked for all of it (full=true): not offered again

_WORDS = {"add": ("text", "topic"), "context": ("topic",), "defer": ("item", "why"), "delete": ("item",),  # in order
          "done": ("item", "result"), "edit": ("item", "text"), "keep": ("item",), "link": ("item", "rel", "to"),
          "list": ("topic",), "move": ("item", "to"), "read": ("item",), "review": (), "tag": ("item", "tags"),
          "undo": ("change",)}
_BARE = {"url"}  # typed as a word in a terminal, named for a tool


def command(verb: str, *words: str | list[str], **options: str | bool | int | list[str]) -> str:
    """How to run it. A word in capitals (ITEM) is a place to fill."""
    if not AGENT.get():
        flags = [value if name in _BARE else f"--{name.replace('_', '-')}" + ("" if value is True else f" {_typed(value)}")
                 for name, value in options.items() if value is not False]
        return " ".join(["hive", verb, *map(_typed, words), *map(str, flags)])
    given = [*zip(_WORDS[verb][:len(words)], words, strict=True), *((name, value) for name, value in options.items() if value is not False)]
    return f"hive_{verb}" + (f"({', '.join(f'{name}={_value(value)}' for name, value in given)})" if given else "")


def option(name: str, on: bool = False) -> str:
    """One option by its name: --based-on in a terminal, based_on= for an agent; `on`: --all, all=true."""
    if AGENT.get():
        return f"{name}=true" if on else f"{name}="
    return f"--{name.replace('_', '-')}"


def _typed(word: object) -> str:
    if isinstance(word, list):
        return " ".join(map(_typed, word))
    return f'"{word}"' if any(c.isspace() for c in str(word)) else str(word)


def _value(value: object) -> str:
    if value is True:
        return "true"
    if isinstance(value, int | list):  # a page, a list of notes: as JSON
        return json.dumps(value, ensure_ascii=False)
    return str(value) if str(value).isupper() else json.dumps(str(value), ensure_ascii=False)
