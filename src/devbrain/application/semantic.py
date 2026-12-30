"""Search by meaning, using locally computed vectors."""

from collections.abc import Callable, Sequence

from devbrain.application.ports import EmbeddingProvider, MemoryFilter, TextMatch, VectorIndex
from devbrain.domain.errors import EmbeddingsUnavailableError
from devbrain.domain.memory import Memory

_BATCH = 32
MIN_SIMILARITY = 0.3


class SemanticSearch:
    def __init__(
        self,
        provider: EmbeddingProvider,
        index: VectorIndex,
        min_similarity: float = MIN_SIMILARITY,
    ) -> None:
        self._provider = provider
        self._index = index
        self._min_similarity = min_similarity

    def available(self) -> bool:
        return self._provider.available()

    def index_all(self, cancelled: Callable[[], bool] = lambda: False) -> int:
        """Embed everything that lacks a vector; a cancelled run is simply continued later."""
        if not self.available():
            raise EmbeddingsUnavailableError(
                "the embedding model is not installed; install DevBrain with its `embeddings` "
                "extra, then run `devbrain index --download`"
            )
        total = 0
        while not cancelled() and (count := self._index_batch()):
            total += count
        return total

    def rebuild(self) -> int:
        """Drop all vectors, and compute them again if the model is there."""
        self._index.clear()
        return self.index_all() if self.available() else 0

    def search(self, query: str, where: MemoryFilter, limit: int) -> Sequence[TextMatch]:
        if not query.strip():
            return []
        # Catch up on recent changes here, so that saving never waits for the model.
        self._index_batch()
        vector = self._provider.embed([query])[0]
        return self._index.search(self._provider.model, vector, where, limit, self._min_similarity)

    def _index_batch(self) -> int:
        pending = self._index.pending(self._provider.model, _BATCH)
        if pending:
            vectors = self._provider.embed([embedding_text(memory) for memory in pending])
            self._index.store(self._provider.model, list(zip(pending, vectors, strict=True)))
        return len(pending)


def embedding_text(memory: Memory) -> str:
    return "\n".join(part for part in (memory.title, memory.content, memory.reason) if part)
