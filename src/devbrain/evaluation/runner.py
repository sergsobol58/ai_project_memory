"""Measures retrieval, review and speed. Works in a temporary folder, never on real memory."""

import json
import math
import platform
import random
import re
import sqlite3
import statistics
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from importlib.metadata import version
from importlib.resources import files
from pathlib import Path
from typing import Any

from devbrain.application.extraction import extract
from devbrain.application.memories import NewMemory, Strategy
from devbrain.bootstrap import Application, Workspace
from devbrain.domain.memory import MemoryStatus, MemoryType, SourceType
from devbrain.infrastructure.sqlite.vectors import SqliteVectorIndex

_CONTEXT_BUDGET = 1000
_RUNS = 100
_UKRAINIAN = re.compile("[а-яіїєґ]", re.IGNORECASE)


def evaluate(models: Path, scale: int) -> dict[str, Any]:
    data = json.loads((files("devbrain.evaluation") / "dataset.json").read_text("utf-8"))
    with tempfile.TemporaryDirectory(prefix="devbrain-eval-") as name:
        folder = Path(name).resolve()
        application = Application(folder / "home", models)
        semantic = application.embeddings.available()

        def project(title: str) -> Workspace:
            (folder / title).mkdir()
            application.projects.initialize(folder / title)
            return application.open(folder / title)

        main = project("main")
        keys = _fill(main, data["memories"])
        strategies = list(Strategy) if semantic else [Strategy.KEYWORD]
        return {
            "environment": {
                "date": datetime.now(UTC).date().isoformat(),
                "devbrain": version("devbrain"),
                "python": platform.python_version(),
                "sqlite": sqlite3.sqlite_version,
                "platform": f"{platform.platform()} {platform.machine()}",
                "model": application.embeddings.model if semantic else "none",
            },
            "dataset": {key: len(value) for key, value in data.items()},
            "retrieval": {s.value: _retrieval(main, keys, data, s) for s in strategies},
            "context": _context(main, keys, data["queries"]),
            "review": _review(project, data["pairs"], "")
            | _review(project, data["unseen_pairs"], ", unseen pairs"),
            "extraction": _extraction(data["documents"]),
            "outdated": _outdated(project("files")),
            "isolation": _isolation(project("other"), data["queries"]),
            "latency": _latency(application, project("large"), data, scale, strategies),
        }


def to_markdown(report: Mapping[str, Any]) -> str:
    lines = ["# DevBrain evaluation"]
    for heading, section in report.items():
        lines += ["", f"## {heading.capitalize()}", ""]
        rows = section if _nested(section) else {"": section}
        columns = list(next(iter(rows.values())))
        lines.append(f"| {' | '.join(['', *columns])} |")
        lines.append("|---" * (len(columns) + 1) + "|")
        lines += [
            f"| {' | '.join([name, *map(str, row.values())])} |" for name, row in rows.items()
        ]
    return "\n".join(lines)


def _nested(section: Mapping[str, Any]) -> bool:
    return all(isinstance(value, Mapping) for value in section.values())


def _fill(workspace: Workspace, items: Sequence[Mapping[str, str]]) -> dict[str, str]:
    keys = {}
    for item in items:
        new = NewMemory(
            item["title"], item["content"], MemoryType(item["type"]), reason=item["reason"]
        )
        keys[workspace.memories.remember(new).memory.id] = item["key"]
    return keys


def _retrieval(
    workspace: Workspace, keys: Mapping[str, str], data: Mapping[str, Any], strategy: Strategy
) -> dict[str, float]:
    def found(query: str) -> list[str]:
        hits = workspace.memories.search(query, limit=10, strategy=strategy).hits
        return [keys[hit.memory.id] for hit in hits]

    results = [
        (case["query"], found(case["query"]), set(case["relevant"])) for case in data["queries"]
    ]

    def recall(k: int, only: Callable[[str], object] = lambda _: True) -> float:
        return _mean(
            len(set(got[:k]) & right) / len(right) for query, got, right in results if only(query)
        )

    return {
        "recall@1": recall(1),
        "recall@5": recall(5),
        "recall@5 English": recall(5, lambda query: not _UKRAINIAN.search(query)),
        "recall@5 Ukrainian": recall(5, _UKRAINIAN.search),
        "precision@5": _mean(
            len(set(got[:5]) & right) / len(got[:5]) if got else 0 for _, got, right in results
        ),
        "mrr": _mean(
            next((1 / (place + 1) for place, key in enumerate(got) if key in right), 0)
            for _, got, right in results
        ),
        "ndcg@10": _mean(_ndcg(got, right) for _, got, right in results),
        "results when nothing fits": _mean(len(found(query)) for query in data["unanswerable"]),
    }


def _ndcg(found: Sequence[str], relevant: set[str]) -> float:
    gain = sum(1 / math.log2(place + 2) for place, key in enumerate(found) if key in relevant)
    return gain / sum(1 / math.log2(place + 2) for place in range(len(relevant)))


def _context(
    workspace: Workspace, keys: Mapping[str, str], queries: Sequence[Mapping[str, Any]]
) -> dict[str, float]:
    contexts = [
        (
            workspace.context.build(case["query"], token_budget=_CONTEXT_BUDGET),
            set(case["relevant"]),
        )
        for case in queries
    ]
    return {
        "token budget": _CONTEXT_BUDGET,
        "mean tokens (estimate)": _mean(context.tokens for context, _ in contexts),
        "over budget": sum(context.tokens > _CONTEXT_BUDGET for context, _ in contexts),
        "holds the answer": _mean(
            bool({keys[item] for item in context.memory_ids} & right) for context, right in contexts
        ),
        "items with a source": _mean(
            f"Source: memory {item}" in context.markdown
            for context, _ in contexts
            for item in context.memory_ids
        ),
    }


def _review(
    project: Callable[[str], Workspace], pairs: Sequence[Mapping[str, Any]], label: str
) -> dict[str, dict[str, float]]:
    conflicts, duplicates = [], []
    for number, pair in enumerate(pairs):
        workspace = project(f"pair-{number}{label}")
        workspace.memories.remember(NewMemory(pair["first"], pair["first"]))
        second = workspace.memories.remember(NewMemory(pair["second"], pair["second"])).memory
        findings = workspace.review.after_change(second)
        conflicts.append((bool(findings.conflicts), pair["conflict"]))
        duplicates.append((bool(findings.duplicates), pair["duplicate"]))
    return {f"conflicts{label}": _scores(conflicts), f"duplicates{label}": _scores(duplicates)}


def _extraction(documents: Sequence[Mapping[str, Any]]) -> dict[str, float]:
    outcomes = []
    for document in documents:
        found = {new.content.strip() for new in extract(document["text"], document["name"])}
        expected = set(document["expected"])
        outcomes += [(text in found, text in expected) for text in found | expected]
    return _scores(outcomes)


def _outdated(workspace: Workspace) -> dict[str, float]:
    """Four related files: untouched, rewritten, deleted, and edited around the named symbol."""
    root = workspace.project.root
    cases = {"same": False, "rewritten": True, "deleted": True, "edited": False}
    ids = {}
    for name in cases:
        (root / f"{name}.py").write_text("class Flow: ...\n", "utf-8")
        new = NewMemory(
            name,
            name,
            source_type=SourceType.SOURCE_DERIVED,
            related_files=[f"{name}.py"],
            related_symbols=["Flow"],
        )
        memory = workspace.memories.remember(new).memory
        workspace.review.track_files(memory)
        ids[name] = memory.id
    (root / "rewritten.py").write_text("class Router: ...\n", "utf-8")
    (root / "deleted.py").unlink()
    (root / "edited.py").write_text("class Flow: ...\n\nlimit = 3\n", "utf-8")
    workspace.review.check_files()
    stale = MemoryStatus.STALE
    return _scores(
        [
            (workspace.memories.get(ids[name]).status is stale, right)
            for name, right in cases.items()
        ]
    )


def _isolation(empty: Workspace, queries: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    leaks = sum(len(empty.memories.search(case["query"]).hits) for case in queries)
    return {"queries": len(queries), "results from another project": leaks}


def _latency(
    application: Application,
    workspace: Workspace,
    data: Mapping[str, Any],
    scale: int,
    strategies: Sequence[Strategy],
) -> dict[str, dict[str, float]]:
    rng = random.Random(7)  # noqa: S311 - reproducible data, not security
    texts = [f"{item['title']} {item['content']}" for item in data["memories"]]
    for number in range(scale):
        workspace.memories.remember(NewMemory(f"Note {number}", rng.choice(texts)))
    if len(strategies) > 1:
        # Random vectors stand in for embeddings: comparing them costs the same.
        index = SqliteVectorIndex(application.database(workspace.project), workspace.project.id)
        model = application.embeddings.model
        while pending := index.pending(model, 1000):
            index.store(model, [(m, [rng.gauss(0, 1) for _ in range(384)]) for m in pending])
    # Words that many memories hold: the slow case for keyword search.
    words = sorted({word for text in texts for word in re.findall(r"\w{4,}", text)})
    queries = [" ".join(rng.sample(words, 3)) for _ in range(_RUNS)]

    def measure(action: Callable[[str], object]) -> dict[str, float]:
        action("warm up")
        times = []
        for query in queries:
            start = time.perf_counter()
            action(query)
            times.append((time.perf_counter() - start) * 1000)
        cuts = statistics.quantiles(times, n=20)
        return {"memories": scale, "p50 ms": round(cuts[9], 1), "p95 ms": round(cuts[18], 1)}

    def search(strategy: Strategy) -> Callable[[str], object]:
        return lambda query: workspace.memories.search(query, strategy=strategy)

    report = {f"{s.value} search": measure(search(s)) for s in strategies}
    return report | {"context": measure(workspace.context.build)}


def _scores(outcomes: Sequence[tuple[bool, bool]]) -> dict[str, float]:
    """From pairs of (reported, right)."""
    hits = sum(reported and right for reported, right in outcomes)
    reported = sum(reported for reported, _ in outcomes)
    right = sum(right for _, right in outcomes)
    return {
        "cases": len(outcomes),
        "precision": round(hits / reported, 3) if reported else 0.0,
        "recall": round(hits / right, 3) if right else 0.0,
        "accuracy": _mean(reported == right for reported, right in outcomes),
    }


def _mean(values: Any) -> float:
    return round(statistics.fmean(values), 3)
