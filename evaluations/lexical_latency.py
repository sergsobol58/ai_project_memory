"""Latency of keyword search and context building. Run: uv run python evaluations/lexical_latency.py

Uses a temporary directory, never the real memory. Reports measurements only.
"""

import json
import platform
import random
import sqlite3
import statistics
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

from devbrain.application.memories import NewMemory
from devbrain.application.ports import MemoryFilter
from devbrain.bootstrap import Application

MEMORIES = 10_000
RUNS = 200
WORDS = """navigation authentication cache token refresh coordinator network subscription database
migration deeplink actor session payment screen module build test release logging
навігація авторизація кеш токен оновлення мережа підписка база міграція модуль збірка
""".split()  # noqa: SIM905 - a word list is easier to read


def measure(action: Callable[[str], object], queries: list[str]) -> dict[str, float]:
    action(queries[0])
    times = []
    for query in queries:
        start = time.perf_counter()
        action(query)
        times.append((time.perf_counter() - start) * 1000)
    cuts = statistics.quantiles(times, n=20)
    return {"p50_ms": round(cuts[9], 1), "p95_ms": round(cuts[18], 1)}


def main() -> None:
    rng = random.Random(7)  # noqa: S311 - reproducible data, not security
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder) / "project"
        root.mkdir()
        application = Application(Path(folder) / "home")
        application.projects.initialize(root)
        workspace = application.open(root)
        start = time.perf_counter()
        for number in range(MEMORIES):
            text = " ".join(rng.choices(WORDS, k=40)) + f" unique{number}"
            workspace.memories.remember(NewMemory(f"{rng.choice(WORDS)} {number}", text))
        writing = time.perf_counter() - start
        broad = [" ".join(rng.sample(WORDS, 3)) for _ in range(RUNS)]
        narrow = [f"unique{rng.randrange(MEMORIES)}" for _ in range(RUNS)]
        report = {
            "machine": f"{platform.platform()} {platform.processor()}",
            "sqlite": sqlite3.sqlite_version,
            "memories": MEMORIES,
            "write_ms_each": round(writing / MEMORIES * 1000, 2),
            "search_common_words": measure(workspace.memories.search, broad),
            "search_rare_word": measure(workspace.memories.search, narrow),
            "context": measure(workspace.context.build, broad[:60]),
            "list": measure(lambda _: workspace.memories.find(MemoryFilter()), broad),
        }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
