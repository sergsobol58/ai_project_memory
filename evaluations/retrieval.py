"""Compares keyword, semantic and hybrid search on a small English and Ukrainian dataset.

Run: uv run python evaluations/retrieval.py --models ~/.devbrain/models
The model must already be there (`devbrain index --download`). Uses temporary memory only.
"""

import argparse
import json
import random
import re
import statistics
import tempfile
import time
from pathlib import Path

from devbrain.application.memories import NewMemory, Strategy
from devbrain.application.ports import MemoryFilter
from devbrain.bootstrap import Application, Workspace
from devbrain.domain.memory import MemoryType
from devbrain.infrastructure.sqlite.vectors import SqliteVectorIndex

DATASET = Path(__file__).with_name("retrieval_dataset.json")
SCALE = 10_000


def open_temporary(folder: Path, models: Path) -> tuple[Application, Workspace]:
    (folder / "home").mkdir(mode=0o700)
    (folder / "home" / "models").symlink_to(models.resolve())
    (folder / "project").mkdir()
    application = Application(folder / "home")
    application.projects.initialize(folder / "project")
    return application, application.open(folder / "project")


def quality(workspace: Workspace) -> dict[str, dict[str, float]]:
    data = json.loads(DATASET.read_text("utf-8"))
    keys = {}
    for item in data["memories"]:
        new = NewMemory(
            item["title"], item["content"], MemoryType(item["type"]), reason=item["reason"]
        )
        keys[workspace.memories.remember(new).memory.id] = item["key"]
    report = {}
    for strategy in Strategy:
        ranks: dict[str, list[int]] = {"en": [], "uk": []}
        for case in data["queries"]:
            hits = workspace.memories.search(case["query"], limit=10, strategy=strategy).hits
            found = [keys[hit.memory.id] for hit in hits]
            position = found.index(case["relevant"][0]) + 1 if case["relevant"][0] in found else 0
            ranks["uk" if re.search("[а-яіїєґ]", case["query"]) else "en"].append(position)
        everything = ranks["en"] + ranks["uk"]
        noise = [
            len(workspace.memories.search(query, strategy=strategy).hits)
            for query in data["unanswerable"]
        ]
        report[strategy.value] = {
            "recall@1": share(everything, 1),
            "recall@5": share(everything, 5),
            "mrr": round(statistics.fmean(1 / r if r else 0 for r in everything), 3),
            "recall@5_en": share(ranks["en"], 5),
            "recall@5_uk": share(ranks["uk"], 5),
            "results_when_nothing_fits": round(statistics.fmean(noise), 1),
        }
    return report


def share(ranks: list[int], k: int) -> float:
    return round(sum(1 for r in ranks if 0 < r <= k) / len(ranks), 3)


def latency(application: Application, workspace: Workspace) -> dict[str, object]:
    """Random vectors stand in for embeddings: the scan costs the same whatever they hold."""
    rng = random.Random(7)  # noqa: S311 - reproducible data, not security
    data = json.loads(DATASET.read_text("utf-8"))
    texts = [f"{m['title']} {m['content']}" for m in data["memories"]]
    for number in range(SCALE):
        workspace.memories.remember(NewMemory(f"Note {number}", rng.choice(texts)))
    index = SqliteVectorIndex(application._databases[workspace.project.id], workspace.project.id)
    model = application.embeddings.model
    while pending := index.pending(model, 1000):
        index.store(model, [(m, [rng.gauss(0, 1) for _ in range(384)]) for m in pending])
    queries = [case["query"] for case in data["queries"]] * 2
    workspace.memories.search("warm up")
    times = []
    for query in queries:
        start = time.perf_counter()
        workspace.memories.search(query)
        times.append((time.perf_counter() - start) * 1000)
    cuts = statistics.quantiles(times, n=20)
    total = len(workspace.memories.find(MemoryFilter(), 100))
    return {
        "memories": SCALE if total == 100 else total,
        "queries": len(queries),
        "p50_ms": round(cuts[9], 1),
        "p95_ms": round(cuts[18], 1),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", type=Path, required=True)
    parser.add_argument("--skip-latency", action="store_true")
    options = parser.parse_args()
    with tempfile.TemporaryDirectory() as first:
        application, workspace = open_temporary(Path(first), options.models)
        if not application.embeddings.available():
            parser.error("the model is not installed there; run `devbrain index --download`")
        report: dict[str, object] = {
            "model": application.embeddings.model,
            "quality": quality(workspace),
        }
    if not options.skip_latency:
        with tempfile.TemporaryDirectory() as second:
            report["hybrid_latency"] = latency(*open_temporary(Path(second), options.models))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
