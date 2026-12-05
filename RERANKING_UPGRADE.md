# Atlas RAG v2 — reranking upgrade

Stop the running server, extract the patch into the existing `atlas-rag` root (merge folders and replace files), and restart with your existing PowerShell environment. No extra dependencies, database schema changes or re-indexing are needed. Existing documents and users are retained. The new response-cache key version means previous answer-cache entries expire naturally; the embedding cache is unchanged.

## Verify

1. Visit `/api/health` and confirm `reranker` is `gemini-listwise-v1` when Gemini is configured.
2. In one workspace, upload the existing sample leave, security and travel policy files (avoid uploading duplicates). Wait for ingestion to complete.
3. Refresh the dashboard (Ctrl+F5), select **Hybrid + Gemini reranker**, Top K 3, and ask `What is the daily meal allowance for business travel?` Expect INR 1,500 and a citation to travel-policy.md. If fewer than two candidates pass retrieval, reranking is intentionally skipped. Try `Which employee policy specifies a daily meal allowance and receipt requirements?` for another query.
4. In Evaluation lab paste the contents of `samples/evaluation.json`, choose Top K 1, and check Include Gemini reranking. Compare Hit@1 and MRR against baseline hybrid. The reranking run makes extra Gemini calls; skip it if quota is limited. Three sample cases are only a smoke test, not a robust benchmark.

## Design

The opt-in strategy fetches up to 20 fused candidates, asks the same configured Gemini generation model for a permutation of candidate IDs, validates the complete permutation, then sends the top K original records to the existing answer generator. The model cannot introduce new candidate IDs or change the stored text through reranking. The RRF score remains the original retrieval score, not a reranking confidence score. If the provider fails or produces invalid ranking, the system uses baseline RRF and marks fallback-rrf; these fallback answers are not cached. Local mode or fewer than two candidates skips the extra call. A cached answer reports the reranking status of the original answer generation, not a newly executed reranking call. No reranking call is made by the existing three search strategies. Reranking adds latency and API usage on misses and does not guarantee higher relevance. Source validation is structural, not independent verification of every claim.

## Tests

`python -m pytest -q` passed 33 tests in the development environment, including mocked model output, invalid ranking permutations, candidate limits, fallback and local API/cache behavior. JavaScript syntax check also passed. Live Gemini reranking and Neon/Upstash integration of this specific patch are not tested in that environment.
