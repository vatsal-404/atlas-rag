# Atlas RAG 0.2.1 — database-side retrieval

Extract this patch into the existing atlas-rag v2 directory. Stop the server first. Keep your existing DATABASE_URL, GEMINI_API_KEY, EMBEDDING_MODEL and GENERATION_MODEL environment variables. No extra dependencies or document re-ingestion are needed. The existing rag.py citation fix is not replaced.

Startup creates the partial 768-dimensional HNSW index if absent and an English full-text GIN index. The database remains unchanged apart from index creation. For large existing datasets, schedule index builds separately to avoid startup delays and write locks.

For PostgreSQL + Gemini, candidate retrieval uses the pgvector cosine distance operator with a dimension predicate and a 30-row limit per strategy; the lexical path uses English full-text search with ts_rank_cd (not BM25). RRF merges candidates in Python. The original SQLite and local lexical-vector demo paths remain intact. Workspace and embedding-mode filters are applied in both SQL queries; iterative HNSW scans are enabled to improve filtered retrieval recall. Approximate retrieval can still miss results; the planner can choose an exact scan, especially for small tables. The 0.18 cosine similarity cutoff is retained and has not yet been calibrated.

Verify /api/health reports retrieval_engine: postgresql-pgvector-fts. In the existing workspace with the sample file, test Hybrid, Vector and Lexical (use literal terms for lexical). The UI shows the retrieval engine after each query. Ask an unrelated question to verify abstention. The label describes the configured retrieval path, not the actual database execution plan. Check EXPLAIN and benchmark on a larger dataset before claiming HNSW acceleration.

Local verification: 15 pytest tests passed (8 existing regression tests and 7 new retrieval tests with a mocked SQL connection). Live PostgreSQL execution, Gemini and browser behavior require user verification. No credentials are included.
