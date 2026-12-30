"""Turns free text into FTS5 queries and index terms."""

import re

_WORD = re.compile(r"\w+")
_CAMEL = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+")
_CYRILLIC = re.compile(r"[\u0400-\u04ff]")
_MAX_TERMS = 40
_STOP_WORDS = frozenset(
    """a an and are as at be by do does for from how in is it of on or that the this to use was we
    what when which who why will with our you your i
    а або але в від для до з за і й із як яка який які ми на не ні о по про та те ти то у
    це цей ця що чи чому коли де ж б би є наш наша ваш його її їх""".split()  # noqa: SIM905 - a word list is easier to read
)


def split_identifiers(text: str) -> str:
    """List the parts of names such as AppCoordinator, so `coordinator` finds them."""
    parts: dict[str, None] = {}
    for word in _WORD.findall(text):
        pieces = [piece for chunk in word.split("_") for piece in _CAMEL.findall(chunk)]
        if len(pieces) > 1:
            parts.update(dict.fromkeys(piece.lower() for piece in pieces if len(piece) > 1))
    return " ".join(parts)


def to_fts_query(text: str) -> str | None:
    """Match any significant word by prefix. Quoting makes FTS5 operators plain text."""
    words = [word.lower() for word in _WORD.findall(text)]
    significant = [word for word in words if word not in _STOP_WORDS] or words
    terms = dict.fromkeys(_term(word) for word in significant)
    return " OR ".join(list(terms)[:_MAX_TERMS]) or None


def _term(word: str) -> str:
    if _CYRILLIC.search(word):
        # Ukrainian endings change the last letters: навігація, навігації, навігацію.
        stem = word[:-2] if len(word) >= 6 else word[:-1] if len(word) >= 4 else word
        return f'"{stem}"*' if len(word) >= 4 else f'"{word}"'
    if len(word) >= 5 and word.endswith("s") and not word.endswith("ss"):
        word = word[:-1]
    return f'"{word}"*' if len(word) >= 3 else f'"{word}"'
