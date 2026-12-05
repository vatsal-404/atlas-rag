# Retrieval and cache benchmark

## Recorded development run

Run ID: `20261205T163823290945Z` (2026-12-05, UTC). Results transcribed from the developer's terminal output; the raw JSON report was not supplied for this documentation.

- Corpus: eight synthetic Markdown company policies (annual leave, sick leave, domestic travel, international travel, expense claims, incident response, account security and remote work).
- Evaluation: 12 questions, each with an expected source filename; top K = 3.
- Environment: locally served FastAPI; Gemini embeddings and generation, Neon PostgreSQL/pgvector/FTS, Upstash Redis; client wall-clock timing.
- Hit@K: fraction of questions whose expected document appeared in the top K results. MRR@3: mean reciprocal rank, with zero when the expected document is absent in the top three. These measure document retrieval, not end-to-end answer accuracy.

| Strategy | Hit@1 | Hit@3 | MRR@3 | Reranker status |
|---|---:|---:|---:|---|
| Lexical | 66.7% | 100% | 0.819 | Disabled, 12/12 |
| Vector | 100% | 100% | 1.000 | Disabled, 12/12 |
| Hybrid | 83.3% | 100% | 0.917 | Disabled, 12/12 |
| Reranked | 100% | 100% | 1.000 | Applied, 12/12 |

Reranking raised hybrid Hit@1 from 10/12 to 12/12. Vector-only search also achieved 12/12; no universal superiority can be inferred.

## Cache measurements

| Pair | First request (miss), ms | Repeat (hit), ms |
|---|---:|---:|
| 1 | 7806 | 3893 |
| 2 | 9406 | 3948 |
| 3 | 8891 | 4185 |
| Median | 8891 | 3948 |

Reduction in median client latency: `(8891 - 3948) / 8891 × 100 = 55.6%` (rounded). All three pairs were verified misses followed by hits. Timing includes the complete API round trip, not just Redis; it does not isolate embedding caching from response caching. No P95 or throughput claim is supported by three pairs.

## Reproduce

Start the configured Atlas server with an account and the live services enabled. In another terminal, from the repository root, run:

```powershell
.\.venv\Scripts\python.exe benchmark_atlas.py
```

Enter the Atlas account credentials when prompted. The benchmark creates a separate workspace with synthetic data, evaluates four retrieval modes and compares cache misses/hits. It also attempts unsupported-question checks, but their results were not included in the terminal output used for this report. A timestamped JSON report is saved locally. API quota and usage costs may apply. Keep raw results local until checked for sensitive data.

## Further evaluation

Expand the corpus and include harder negatives and multi-document questions, repeat measurements across workloads, record latency distributions, compare exact versus approximate search and inspect PostgreSQL query plans. Evaluate answer grounding separately with human-labeled claims. Do not interpret the reported Hit@1 as 100% answer accuracy.
