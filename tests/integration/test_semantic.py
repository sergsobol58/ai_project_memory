from collections.abc import Callable, Sequence

import pytest

from devbrain.application.memories import MemoryService, NewMemory, Strategy, fuse
from devbrain.application.ports import MemoryFilter, TextMatch
from devbrain.application.semantic import SemanticSearch
from devbrain.bootstrap import Application, Workspace
from devbrain.domain.errors import EmbeddingsUnavailableError
from devbrain.domain.memory import MemoryType
from devbrain.infrastructure.redaction import PatternRedactor
from devbrain.infrastructure.sqlite.memories import SqliteMemoryRepository
from devbrain.infrastructure.sqlite.vectors import SqliteVectorIndex
from devbrain.infrastructure.system import SystemClock

CONCEPTS = (("routing", "navigation", "screens"), ("login", "authentication"), ("money", "billing"))


class ConceptProvider:
    """Deterministic: one dimension per concept, so synonyms get equal vectors."""

    model = "concepts-1"

    def __init__(self) -> None:
        self.ready = True
        self.embedded: list[str] = []

    def available(self) -> bool:
        return self.ready

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        self.embedded += texts
        return [
            [float(any(w in text.lower() for w in words)) for words in CONCEPTS] + [0.01]
            for text in texts
        ]


@pytest.fixture
def provider() -> ConceptProvider:
    return ConceptProvider()


Build = Callable[[Workspace], MemoryService]


@pytest.fixture
def build(application: Application, provider: ConceptProvider) -> Build:
    def make(workspace: Workspace) -> MemoryService:
        database = application._databases[workspace.project.id]
        project_id = workspace.project.id
        return MemoryService(
            project_id,
            SqliteMemoryRepository(database, project_id),
            PatternRedactor(),
            SystemClock(),
            semantic=SemanticSearch(provider, SqliteVectorIndex(database, project_id)),
        )

    return make


def found(memories: MemoryService, query: str, strategy: Strategy) -> list[str]:
    return [hit.memory.title for hit in memories.search(query, strategy=strategy).hits]


def test_semantic_search_finds_synonyms(workspace: Workspace, build: Build) -> None:
    memories = build(workspace)
    memories.remember(NewMemory("Navigation", "FlowStacks"))
    memories.remember(NewMemory("Billing", "StoreKit"))
    assert found(memories, "routing", Strategy.KEYWORD) == []
    assert found(memories, "routing", Strategy.SEMANTIC) == ["Navigation"]
    assert found(memories, "routing", Strategy.HYBRID) == ["Navigation"]
    assert found(memories, "storekit", Strategy.HYBRID) == ["Billing"]


def test_changed_text_is_embedded_again_and_unchanged_is_not(
    workspace: Workspace, build: Build, provider: ConceptProvider
) -> None:
    memories = build(workspace)
    memory = memories.remember(NewMemory("Topic", "navigation")).memory
    assert found(memories, "routing", Strategy.SEMANTIC) == ["Topic"]
    provider.embedded.clear()
    assert found(memories, "routing", Strategy.SEMANTIC) == ["Topic"]
    assert provider.embedded == ["routing"]
    memories.update(memory.id, {"content": "billing"}, 1)
    assert found(memories, "routing", Strategy.SEMANTIC) == []
    assert found(memories, "money", Strategy.SEMANTIC) == ["Topic"]


def test_vectors_of_another_model_are_not_mixed(
    workspace: Workspace, build: Build, provider: ConceptProvider
) -> None:
    memories = build(workspace)
    memories.remember(NewMemory("Topic", "navigation"))
    found(memories, "routing", Strategy.SEMANTIC)
    provider.model = "concepts-2"
    provider.embedded.clear()
    assert found(memories, "routing", Strategy.SEMANTIC) == ["Topic"]
    assert len(provider.embedded) == 2


def test_semantic_search_respects_filters_status_and_project(
    make_workspace: Callable[[str], Workspace], build: Build
) -> None:
    one, two = build(make_workspace("one")), build(make_workspace("two"))
    kept = one.remember(NewMemory("Rule", "navigation", MemoryType.CONSTRAINT)).memory
    hidden = one.remember(NewMemory("Old", "navigation")).memory
    one.archive(hidden.id)
    assert found(one, "routing", Strategy.SEMANTIC) == ["Rule"]
    assert found(two, "routing", Strategy.SEMANTIC) == []
    where = MemoryFilter(types=(MemoryType.DECISION,))
    assert one.search("routing", where, strategy=Strategy.SEMANTIC).hits == []
    one.purge(kept.id, confirmed=True)
    assert found(one, "routing", Strategy.SEMANTIC) == []


def test_missing_model_falls_back_to_keywords(
    workspace: Workspace, build: Build, provider: ConceptProvider
) -> None:
    provider.ready = False
    memories = build(workspace)
    memories.remember(NewMemory("Navigation", "FlowStacks"))
    result = memories.search("navigation")
    assert result.strategy is Strategy.KEYWORD
    assert len(result.hits) == 1
    assert provider.embedded == []
    with pytest.raises(EmbeddingsUnavailableError, match="devbrain index"):
        memories.search("navigation", strategy=Strategy.SEMANTIC)


def test_model_is_never_downloaded_implicitly(workspace: Workspace) -> None:
    workspace.memories.remember(NewMemory("A", "b"))
    assert not workspace.semantic.available()
    with pytest.raises(EmbeddingsUnavailableError, match="--download"):
        workspace.semantic.index_all()


def test_fusion_rewards_agreement(workspace: Workspace) -> None:
    a, b, c = (workspace.memories.remember(NewMemory(t, t)).memory for t in "abc")
    fused = fuse([[TextMatch(a, 9), TextMatch(b, 1)], [TextMatch(b, 0.9), TextMatch(c, 0.8)]])
    assert [match.memory.title for match in fused] == ["b", "a", "c"]
