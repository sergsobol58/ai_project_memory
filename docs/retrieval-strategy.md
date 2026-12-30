# Retrieval strategy

1. Filters (project, status, type, tags, scope) apply inside every query.
2. Keyword search: FTS5 with BM25 and prefixes; Ukrainian endings are trimmed.
3. Semantic search, when a model is installed: exact cosine scan with `sqlite-vec`.
   Results under 0.3 similarity are dropped.
4. Reciprocal Rank Fusion (k = 60) joins both lists.
5. Final score: 0.7 relevance, 0.15 trust, 0.1 importance, 0.05 recency; stale loses 0.2.
   Read counts are never used. `explain` shows the parts.

Vectors record the memory version and model, so edits and model changes trigger re-embedding.
That happens during the next semantic search, never while saving.

## Measurements

2026-12-30, Intel i9-9880H, 16 GB, macOS 26, Python 3.12.13, SQLite 3.53.1,
`paraphrase-multilingual-MiniLM-L12-v2` on the CPU.

Quality on `evaluations/retrieval_dataset.json`: 20 English memories, 40 queries
(23 English, 17 Ukrainian), one right answer each, 5 queries without an answer.

| Strategy | Recall@1 | Recall@5 | MRR | Recall@5 English | Recall@5 Ukrainian |
|---|---|---|---|---|---|
| Keyword | 0.500 | 0.500 | 0.500 | 0.783 | 0.118 |
| Semantic | 0.725 | 0.825 | 0.775 | 0.870 | 0.765 |
| Hybrid | 0.800 | 0.875 | 0.838 | 0.957 | 0.765 |

For queries without an answer, semantic and hybrid return 0.6 results on average; keyword none.

Latency with 10,000 memories, warm:

| Operation | P50 | P95 | Target |
|---|---|---|---|
| Keyword, common words | 28.3 ms | 32.3 ms | under 100 ms |
| Hybrid | 97.2 ms | 117.0 ms | under 500 ms |
| Context (keyword) | 46.6 ms | 54.4 ms | - |

Limits: the dataset is small, was written by the author of the code, and holds only English
memories, which puts keyword search at a disadvantage for Ukrainian queries. No setting was
tuned on it. The hybrid latency test uses random vectors in place of real embeddings.

Reproduce: `evaluations/retrieval.py --models <dir>` and `evaluations/lexical_latency.py`.
