# Evaluation

```bash
devbrain eval                                  # Markdown, about half a minute
devbrain eval --scale 10000 --format json      # with the full latency test
```

It works in a temporary folder and never opens your memory. Without the embedding model only
keyword search is measured. The data is `src/devbrain/evaluation/dataset.json`.

## Results

2026-12-31, DevBrain 0.1.0, Intel i9-9880H, 16 GB, macOS 26, Python 3.12.13,
SQLite 3.53.1, `paraphrase-multilingual-MiniLM-L12-v2` on the CPU.

### Finding memories

20 English memories, 40 queries (23 English, 17 Ukrainian) with one right answer
each, and 5 without any.

| Search | Recall@1 | Recall@5 | Recall@5 English | Recall@5 Ukrainian | Precision@5 | Mrr | Ndcg@10 | Results when nothing fits |
|---|---|---|---|---|---|---|---|---|
| Keyword | 0.5 | 0.5 | 0.783 | 0.118 | 0.415 | 0.5 | 0.5 | 0.0 |
| Semantic | 0.725 | 0.825 | 0.87 | 0.765 | 0.568 | 0.775 | 0.788 | 0.6 |
| Hybrid | 0.8 | 0.875 | 0.957 | 0.765 | 0.589 | 0.838 | 0.847 | 0.6 |

### Context

With a budget of 1000 tokens, 90% of the contexts held the right memory. They took
400 tokens on average (an estimate), 0 were over budget, and every item named its source.

### Review

| Kind | Cases | Precision | Recall | Accuracy |
|---|---|---|---|---|
| Conflicts | 24 | 1.0 | 0.6 | 0.833 |
| Duplicates | 24 | 1.0 | 0.714 | 0.917 |
| Conflicts, unseen pairs | 20 | 0.8 | 0.571 | 0.8 |
| Duplicates, unseen pairs | 20 | 1.0 | 0.5 | 0.85 |
| Extracted statements | 7 | 1.0 | 0.857 | 0.857 |
| Outdated memories | 4 | 1.0 | 1.0 | 1.0 |

"Unseen" pairs were written before the present rules ran on them. The other 24 pairs were looked
at while the rules were changed, so their scores are too kind.

What the rules miss: contradictions without a common keyword ("the server refreshes tokens" against
"the app refreshes them itself") and duplicates in quite different words. One false alarm came
from two unrelated statements that differ mainly in a number.

### Speed with 10,000 memories, warm

| Operation | P50 ms | P95 ms |
|---|---|---|
| Keyword search | 13.7 | 17.7 |
| Semantic search | 72.8 | 82.6 |
| Hybrid search | 87.1 | 100.8 |
| Context | 96.5 | 119.2 |

The targets were a P95 under 100 ms for keyword and under 500 ms for hybrid search.

## How it is measured

- Recall@K: share of the right memories among the first K. MRR and nDCG also reward a high place.
  Precision@5 divides by the number of results returned, and with one right answer it is low by nature.
- Projects do not leak: all queries are repeated in an empty second project and must find nothing.
- Speed: 100 queries of three words that many memories hold. Random vectors stand in for embeddings,
  because comparing them costs the same; embedding the query itself is real.

## Limits

The dataset is small and was written by the author of the code. All memories are English, which
puts keyword search at a disadvantage for Ukrainian queries. No ranking weight was tuned on it.
Speed was measured on one computer.
