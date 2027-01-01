# Retrieval strategy

1. Filters (project, status, type, tags, scope) apply inside every query.
2. Keyword search: FTS5 with BM25 and prefixes; Ukrainian endings are trimmed.
3. Semantic search, when a model is installed: exact cosine scan with `sqlite-vec`.
   Results under 0.3 similarity are dropped.
4. Reciprocal Rank Fusion (k = 60) joins both lists.
5. Memories linked to the five best matches are added with half of their score.
6. Final score: 0.7 relevance, 0.15 trust, 0.1 importance, 0.05 recency; stale loses 0.2.
   Read counts are never used. `explain` shows the parts.

Vectors record the memory version and model, so edits and model changes trigger re-embedding.
That happens during the next semantic search, never while saving.

Measurements are in [Evaluation](evaluation.md).
