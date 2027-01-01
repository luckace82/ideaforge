"""Decides whether two ideas are really the same idea."""
from __future__ import annotations

import math
import re
from array import array
from collections import Counter

STOPWORDS = frozenset("""
a an and are as at be been but by can cant could do does for from get has have how in into is it its
just make makes many more most not of often on one or other our out own so some such that the their
them then there these they this those through to too up use used using very was way we what when where
which who why will with without would you your app application tool platform system software based help
helps users user people solution allows provides create manage track new
""".split())
LEXICAL_THRESHOLD = 0.60


def words(text: str) -> list[str]:
    found = re.findall(r"[^\W_]{2,}", text.lower())
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
            for w in found if w not in STOPWORDS]


def lexical(a: str, b: str) -> float:
    """Cosine similarity of word counts, 0 to 1."""
    x, y = Counter(words(a)), Counter(words(b))
    if not x or not y:
        return 0.0
    dot = sum(n * y[w] for w, n in x.items())
    return dot / math.sqrt(sum(n * n for n in x.values()) * sum(n * n for n in y.values()))


def same_title(a: str, b: str) -> bool:
    return bool(words(a)) and sorted(words(a)) == sorted(words(b))


def pack(vector: list[float]) -> bytes:
    """Normalize to length 1 and store as 32-bit floats."""
    norm = math.sqrt(math.sumprod(vector, vector)) or 1.0
    return array("f", (v / norm for v in vector)).tobytes()


def cosine(a: bytes, b: bytes) -> float:
    if len(a) != len(b):
        return 0.0
    return math.sumprod(array("f", a), array("f", b))
