import hashlib
from collections.abc import Collection
from pathlib import Path

_MAX_BYTES = 5_000_000


class LocalProjectFiles:
    """Reads files of one project; anything that resolves outside it does not exist."""

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    def fingerprint(self, path: str) -> str | None:
        data = self._read(path)
        return None if data is None else hashlib.sha256(data).hexdigest()

    def mention(self, paths: Collection[str], text: str) -> bool:
        return any(text.encode() in (self._read(path) or b"") for path in paths)

    def _read(self, path: str) -> bytes | None:
        try:
            target = (self._root / path).resolve()
            if not target.is_relative_to(self._root) or not target.is_file():
                return None
            if target.stat().st_size > _MAX_BYTES:
                return None
            return target.read_bytes()
        except (OSError, ValueError):
            return None
