import re

_MARK = "[REDACTED]"

_PATTERNS = [
    re.compile(
        r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S
    ),
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})"),
    re.compile(r"\bglpat-[A-Za-z0-9_-]{16,}"),
    re.compile(r"\bsk-[A-Za-z0-9_-]{16,}"),
    re.compile(r"\bsk_(?:live|test)_[A-Za-z0-9]{16,}"),
    re.compile(r"\bxox[abeoprs]-[A-Za-z0-9-]{10,}"),
    re.compile(r"\bAIza[A-Za-z0-9_-]{35}"),
    re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]+"),
]
# These keep the surrounding text and replace only the value.
_VALUE_PATTERNS = [
    re.compile(r"(?i)(\bbearer\s+)(?=[^\s]*\d)[A-Za-z0-9._~+/=-]{16,}"),
    re.compile(r"(?i)(\b[a-z][a-z0-9+.-]*://[^\s:/@]+:)[^\s@/]+(?=@)"),
    re.compile(
        r"(?i)(\b[\w-]*(?:password|passwd|secret|token|api[_-]?key|access[_-]?key)[\"']?"
        r"\s*[:=]\s*[\"']?)(?=[^\s\"',;]*\d)[^\s\"',;\[]{8,}"
    ),
]


class PatternRedactor:
    """Removes well-known credential formats. It cannot recognize every secret."""

    def redact(self, text: str) -> tuple[str, int]:
        total = 0
        for pattern in _PATTERNS:
            text, count = pattern.subn(_MARK, text)
            total += count
        for pattern in _VALUE_PATTERNS:
            text, count = pattern.subn(rf"\g<1>{_MARK}", text)
            total += count
        return text, total
