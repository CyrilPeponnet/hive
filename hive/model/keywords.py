"""Words that say what a text is about, and how much two texts share.

`hive list <words>` ranks with `extract_keywords`; telling whether a new note says
what an existing one already says uses `terms` and `jaccard_similarity`.
"""

import re

# Common stopwords to filter out
STOPWORDS = frozenset(
    {
        "a",
        "an",
        "the",
        "and",
        "or",
        "but",
        "in",
        "on",
        "at",
        "to",
        "for",
        "of",
        "with",
        "by",
        "from",
        "as",
        "is",
        "was",
        "are",
        "were",
        "been",
        "be",
        "have",
        "has",
        "had",
        "do",
        "does",
        "did",
        "will",
        "would",
        "could",
        "should",
        "may",
        "might",
        "must",
        "shall",
        "can",
        "need",
        "that",
        "which",
        "who",
        "whom",
        "this",
        "these",
        "those",
        "it",
        "its",
        "my",
        "your",
        "his",
        "her",
        "our",
        "their",
        "what",
        "when",
        "where",
        "why",
        "how",
        "all",
        "each",
        "every",
        "both",
        "few",
        "more",
        "most",
        "other",
        "some",
        "such",
        "no",
        "not",
        "only",
        "same",
        "so",
        "than",
        "too",
        "very",
        "just",
        "also",
        "now",
        "here",
        "there",
        "then",
        "if",
        "else",
        "because",
        "about",
        "into",
        "through",
        "during",
        "before",
        "after",
        "above",
        "below",
        "between",
        "under",
        "again",
        "further",
    }
)


def extract_keywords(
    text: str,
    min_length: int = 3,
    max_keywords: int = 50,
) -> set[str]:
    """Extract keywords from text.

    Args:
        text: Text to extract keywords from.
        min_length: Minimum keyword length.
        max_keywords: Maximum number of keywords to return.

    Returns:
        Set of lowercase keywords.
    """
    # Normalize and split
    text_lower = text.lower()

    # Extract words (alphanumeric sequences)
    words = re.findall(r"[a-z0-9]+", text_lower)

    # Filter
    keywords = {
        word
        for word in words
        if len(word) >= min_length and word not in STOPWORDS and not word.isdigit()
    }

    # Limit size
    if len(keywords) > max_keywords:
        # Keep longer/rarer words as they're more specific
        keywords = set(sorted(keywords, key=len, reverse=True)[:max_keywords])

    return keywords


def jaccard_similarity(set_a: set[str], set_b: set[str]) -> float:
    """Calculate Jaccard similarity between two sets.

    Args:
        set_a: First set.
        set_b: Second set.

    Returns:
        Similarity score between 0 and 1.
    """
    if not set_a or not set_b:
        return 0.0

    intersection = len(set_a & set_b)
    union = len(set_a | set_b)

    return intersection / union if union > 0 else 0.0


def _fold(word: str) -> str:
    """A plural as its singular, roughly: bursts → burst, entries → entry, processes → process."""
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 4 and word.endswith(("sses", "xes", "ches", "shes")):
        return word[:-2]
    if len(word) > 4 and word.endswith("s") and not word.endswith(("ss", "us", "is")):
        return word[:-1]
    return word


def folded(words: set[str]) -> set[str]:
    """Words with their plurals folded, so `ferry` finds `ferries` and the other way round."""
    return {_fold(word) for word in words}


def terms(text: str) -> set[str]:
    """What a text is about, for telling whether two texts say the same thing.

    Its keywords with plurals folded; its figures (`429s` → `429`), since two
    quotes from two installers share most of their words and differ in their
    figures; and a name written with dashes or dots (`tally-api`,
    `invoice.paid`) as itself as well as its words, since `tally-api` and
    `tally-worker` are two things.
    """
    found: set[str] = set()
    for chunk in re.findall(r"[a-z0-9]+(?:[-.,][a-z0-9]+)*", text.lower()):
        if chunk[0].isdigit():
            found.add(re.sub(r"[a-z]+$", "", chunk.replace(",", "")))
            continue
        words = re.findall(r"[a-z0-9]+", chunk)
        if len(words) > 1:
            found.add(chunk)
        for word in words:
            if any(c.isdigit() for c in word):
                found.add(word)
            elif len(word) >= 3 and word not in STOPWORDS:
                found.add(_fold(word))
    return found


SHORT = 8  # words: a text this short that differs by a word is about something else


def likeness(a: set[str], b: set[str]) -> float:
    """How far two texts' terms (`terms`) say the same thing: 0 to 1.

    Their Jaccard similarity, except that it is 0 when each has figures the
    other lacks (two quotes, two versions), or when one is short and each has a
    word the other lacks (book the hotel in Kyoto; book the hotel in Osaka).
    """
    only_a, only_b = a - b, b - a
    if any(t[0].isdigit() for t in only_a) and any(t[0].isdigit() for t in only_b):
        return 0.0
    words = min(sum(not t[0].isdigit() for t in a), sum(not t[0].isdigit() for t in b))
    if words <= SHORT and only_a and only_b:
        return 0.0
    return jaccard_similarity(a, b)


_DENIALS = re.compile(r"\b(?:no|not|never|none|neither|nor|without|cannot|fail|fails|failed|failing|unable|lacks?)\b|n['’]t\b", re.I)
_OPPOSITES = [tuple(map(str.split, pair.split("|"))) for pair in (
    "increase increased raise raised|decrease decreased reduce reduced lower lowered", "improve improved help helped|worsen worsened hurt hurts degrade degraded",
    "faster|slower", "higher more|lower less fewer", "better|worse", "beat beats win wins|lose loses", "enable enabled|disable disabled",
    "allow allowed|forbid forbidden block blocked refuse refused", "true|false", "always|never", "open|closed", "with|without")]
SIDES = frozenset(word for pair in _OPPOSITES for side in pair for word in side)


def opposed(a: str, b: str) -> bool:
    """Two texts that share their words but not what they say: one denies more than the other (does, does not), or
    each has its side of a pair (faster, slower). A guess from words: enough to not take them for the same claim."""
    if len(_DENIALS.findall(a)) != len(_DENIALS.findall(b)):
        return True
    in_a, in_b = (set(re.findall(r"\w+", text.lower())) for text in (a, b))
    in_a, in_b = in_a | folded(in_a), in_b | folded(in_b)
    only_a, only_b = in_a - in_b, in_b - in_a
    return any((only_a & set(x) and only_b & set(y)) or (only_a & set(y) and only_b & set(x)) for x, y in _OPPOSITES)
