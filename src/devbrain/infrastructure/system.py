import math
from datetime import UTC, datetime


class SystemClock:
    def now(self) -> datetime:
        return datetime.now(UTC)


class EstimatingTokenCounter:
    """A deliberately high estimate, because no exact tokenizer is available offline.

    English averages about four characters per token, Cyrillic about two.
    """

    exact = False

    def count(self, text: str) -> int:
        ascii_chars = sum(1 for char in text if char.isascii())
        return math.ceil(ascii_chars / 3.5 + (len(text) - ascii_chars) / 1.5)
