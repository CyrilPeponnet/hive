"""Words that say what a text is about.

`hive search` ranks with `extract_keywords`.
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
