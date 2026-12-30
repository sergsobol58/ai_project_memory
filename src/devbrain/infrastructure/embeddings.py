from __future__ import annotations

import threading
from collections.abc import Sequence
from importlib.util import find_spec
from pathlib import Path
from typing import TYPE_CHECKING

from devbrain.domain.errors import EmbeddingsUnavailableError

if TYPE_CHECKING:
    from fastembed import TextEmbedding

_MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
_THREADS = 4


class FastEmbedProvider:
    """A multilingual ONNX model on the CPU. Only `download` ever uses the network."""

    model = _MODEL

    def __init__(self, cache: Path) -> None:
        self._cache = cache
        self._marker = cache / "ready"
        self._lock = threading.Lock()
        self._loaded: TextEmbedding | None = None

    def available(self) -> bool:
        installed = find_spec("fastembed") is not None and find_spec("sqlite_vec") is not None
        return installed and self._marker.is_file() and self._marker.read_text("utf-8") == _MODEL

    def download(self) -> None:
        if find_spec("fastembed") is None or find_spec("sqlite_vec") is None:
            raise EmbeddingsUnavailableError("install DevBrain with its `embeddings` extra first")
        self._cache.mkdir(parents=True, exist_ok=True, mode=0o700)
        try:
            self._load(offline=False)
        except Exception as error:  # the library raises many unrelated types
            raise EmbeddingsUnavailableError(f"cannot download the model: {error}") from error
        self._marker.write_text(_MODEL, "utf-8")

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        try:
            model = self._load(offline=True)
            return [vector.tolist() for vector in model.embed(list(texts))]
        except Exception as error:
            raise EmbeddingsUnavailableError(f"the embedding model failed: {error}") from error

    def _load(self, *, offline: bool) -> TextEmbedding:
        with self._lock:
            if self._loaded is None:
                from fastembed import TextEmbedding  # slow import, needed only here

                self._loaded = TextEmbedding(
                    _MODEL,
                    cache_dir=str(self._cache),
                    threads=_THREADS,
                    local_files_only=offline,
                )
            return self._loaded
