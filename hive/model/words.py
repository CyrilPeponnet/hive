"""How hive add reads its words: text, a tag, a URL or a topic, by what each contains."""

from dataclasses import dataclass, field

from hive.core.commands import option
from hive.core.store import HiveError
from hive.model import links


@dataclass
class Typed:
    text: str = ""
    url: str = ""
    topic: str = ""
    tags: list[str] = field(default_factory=list)


def read_words(words: list[str]) -> Typed:
    typed, text = Typed(), []
    for word in words:
        if " " in word.strip() or "\n" in word:
            text.append(word.strip())
        elif word.startswith("@"):
            typed.tags.append(word)
        elif links.is_url(word):
            if typed.url:
                raise HiveError(f"two URLs: {typed.url} and {word}; one note takes one, the other goes after {option('source')}")
            typed.url = word
        elif word.endswith("/") and len(word) > 1:
            if typed.topic:
                raise HiveError(f"two topics: {typed.topic} and {word}")
            typed.topic = word
        elif word:
            text.append(word)
    typed.text = " ".join(text)
    return typed
