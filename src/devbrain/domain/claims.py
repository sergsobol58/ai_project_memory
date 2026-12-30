"""Finds opposite statements such as "use X" and "replace X with Y" without a model.

It only sees explicit wording about a named thing. A match is a reason to ask a person,
never a proof of a contradiction.
"""

import re

_NAME = r"[`\"'«]?([\w.+#-]*\w)"
_NEGATIVE = re.compile(
    r"\b(?:do not|don't|never|must not|should not|не)\s+(?:use|add|introduce|"
    r"використовувати|використовуйте|використовуємо|додавати)\s+" + _NAME + r"|"
    r"\b(?:avoid(?:\s+(?:using|introducing))?|replace|remove|drop|stop using|instead of|"
    r"замінити|замініть|уникати|уникайте|прибрати|замість)\s+" + _NAME,
    re.IGNORECASE,
)
_POSITIVE = re.compile(
    r"\b(?:use|using|adopt|keep|використовувати|використовуйте|використовуємо)\s+" + _NAME + r"|"
    r"\b(?:replace|замінити|замініть)\s+\S+\s+(?:with|by|на)\s+" + _NAME,
    re.IGNORECASE,
)
_VAGUE = frozenset(
    {"a", "an", "the", "it", "this", "that", "them", "only", "any", "our", "your", "new"}
    | {"цей", "це", "ці", "її", "його"}
)


def claims(text: str) -> tuple[frozenset[str], frozenset[str]]:
    """Return the names the text is for, and the names it is against."""
    against = _names(_NEGATIVE, text)
    # Blank out negative phrases, or "do not use X" would also count as "use X".
    rest = re.sub(
        r"\b(?:do not|don't|never|must not|should not|stop|avoid|не)\s+\w+\s+\S+",
        " ",
        text,
        flags=re.IGNORECASE,
    )
    return _names(_POSITIVE, rest) - against, against


def opposed(first: str, second: str) -> frozenset[str]:
    """Return what one text is for and the other is against."""
    first_for, first_against = claims(first)
    second_for, second_against = claims(second)
    return (first_for & second_against) | (second_for & first_against)


def _names(pattern: re.Pattern[str], text: str) -> frozenset[str]:
    found = (name.lower() for match in pattern.finditer(text) for name in match.groups() if name)
    return frozenset(name for name in found if name not in _VAGUE)
