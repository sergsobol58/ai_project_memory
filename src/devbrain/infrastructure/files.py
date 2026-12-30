import hashlib
from collections.abc import Collection, Sequence
from fnmatch import fnmatch
from pathlib import Path, PurePosixPath

from devbrain.infrastructure.git import list_files, renames

_MAX_BYTES = 5_000_000
_IGNORE_FILE = ".devbrainignore"
_NEVER = (".env*", "*.pem", "*.key", "*.p12", "id_rsa*", "id_ed25519*", "*credentials*")


class LocalProjectFiles:
    """Reads files of one project; anything that resolves outside it does not exist."""

    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    def fingerprint(self, path: str) -> str | None:
        data = self._read(path)
        return None if data is None else hashlib.sha256(data).hexdigest()

    def mention(self, paths: Collection[str], text: str) -> bool:
        return any(text.encode() in (self._read(path) or b"") for path in paths)

    def moved_to(self, path: str) -> str | None:
        current = path
        for old, new in renames(self._root):
            if old == current:
                current = new
        return current if current != path and self._read(current) is not None else None

    def find(self, patterns: Sequence[str]) -> list[str]:
        """Files matching glob patterns, without those Git or .devbrainignore exclude."""
        if not patterns:
            return []
        ignored = [
            line.strip()
            for line in (self.read(_IGNORE_FILE) or "").splitlines()
            if line.strip() and not line.startswith("#")
        ]
        found = list_files(self._root, patterns, ignored)
        if found is None:
            found = sorted(self._glob(patterns) - self._glob(ignored))
        names = ((path, PurePosixPath(path).name.lower()) for path in found)
        return [path for path, name in names if not any(fnmatch(name, bad) for bad in _NEVER)]

    def read(self, path: str) -> str | None:
        data = self._read(path)
        try:
            return None if data is None else data.decode("utf-8")
        except UnicodeDecodeError:
            return None

    def _glob(self, patterns: Sequence[str]) -> set[str]:
        relative = [pattern.lstrip("/") for pattern in patterns if pattern.strip("/")]
        return {
            file.relative_to(self._root).as_posix()
            for pattern in relative
            for file in self._root.glob(pattern)
            if ".." not in pattern and file.is_file()
        }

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
