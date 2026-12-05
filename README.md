# Atlas RAG

![CI](https://github.com/vatsal-404/atlas-rag/actions/workflows/test.yml/badge.svg)
![Deployment](https://img.shields.io/badge/Deployment-Render-success)
![Frontend](https://img.shields.io/badge/Frontend-React%20%2B%20TypeScript-blue)
![Backend](https://img.shields.io/badge/Backend-FastAPI-009688)
![Database](https://img.shields.io/badge/Database-PostgreSQL-336791)
![AI](https://img.shields.io/badge/AI-Gemini-orange)
![Tests](https://img.shields.io/badge/Tests-42%20Passed-brightgreen)

**Enterprise Knowledge Intelligence Platform**

Atlas is a cloud-deployed Retrieval-Augmented Generation (RAG) platform that transforms private documents into an intelligent, searchable knowledge base using hybrid retrieval, AI-powered reranking, and evidence-grounded generation with source citations.

## Live Deployment

- **Live Application:** [Launch Atlas RAG](https://atlas-rag-mr9e.onrender.com/next/)
- **API Documentation:** [Swagger UI](https://atlas-rag-mr9e.onrender.com/docs)
- **System Health:** [Health Endpoint](https://atlas-rag-mr9e.onrender.com/api/health)

> Access is restricted to authorized accounts to protect application data and AI resource quotas. A live demonstration is available upon request. The application is hosted on Render's free tier and may experience cold starts.


## Features

- React + TypeScript dashboard with light/dark themes, document library, knowledge assistant, evaluation, history and workspace access controls.
- PDF, TXT and Markdown ingestion with overlapping chunks, page provenance, SHA-256 duplicate detection, a durable PostgreSQL job queue, retries and job status.
- Gemini embeddings (768 dimensions); PostgreSQL pgvector cosine search, HNSW index, GIN full-text search, reciprocal rank fusion (RRF), and optional Gemini listwise reranking.
- Evidence-grounded generation with validated citation identifiers and explicit abstention when the model cannot produce a supported answer.
- Redis query-embedding and supported-answer caching, expiration, document-set invalidation and graceful cache failure fallback.
- Owner, editor and viewer permissions enforced in the API, hashed passwords and bearer sessions, and selected workspace audit events.
- Local SQLite/extractive fallback for development without external services; this mode is not semantic AI search.

## Architecture

```mermaid
flowchart TD
    UI[React + TypeScript dashboard] --> API[FastAPI REST API]
    API --> AUTH[Session authentication + workspace RBAC]
    AUTH --> ASK[Question and retrieval]
    AUTH --> UP[Upload and job status]
    UP --> JOB[(PostgreSQL durable ingestion jobs)]
    JOB --> WORK[Single-process ingestion worker]
    WORK --> PARSE[Parse and chunk documents]
    PARSE --> EMB[Gemini embeddings]
    EMB --> DB[(Neon PostgreSQL + pgvector)]
    ASK --> CACHE[(Upstash Redis cache)]
    CACHE -->|Hit| API
    ASK -->|Miss| QE[Query embedding]
    QE --> V[Vector cosine search / HNSW-compatible]
    ASK --> F[PostgreSQL full-text search / GIN]
    DB --> V
    DB --> F
    V --> RRF[Reciprocal rank fusion]
    F --> RRF
    RRF --> RR[Optional Gemini reranking]
    RR --> GEN[Gemini answer generation]
    GEN --> CITE[Citation validation / abstention]
    CITE --> API
    CITE --> CACHE
    API --> DB
```

The PostgreSQL implementation creates its schema and indexes at startup. Query results are scoped to the authorized workspace and embedding mode. HNSW is available for compatible 768-dimensional vectors; actual index selection depends on the query planner and dataset.

## Technology stack

| Layer | Technology |
|---|---|
| Web | React 19, TypeScript, Vite |
| API | Python, FastAPI, Uvicorn |
| Storage | PostgreSQL 17 on Neon; SQLite fallback |
| Retrieval | pgvector, HNSW, PostgreSQL FTS, GIN, RRF |
| AI | Gemini embeddings, generation, optional listwise reranking |
| Cache | Redis on Upstash |
| Ingestion | PostgreSQL durable queue and in-process worker |
| Engineering | Pytest, GitHub Actions, Docker configuration |

## Measured results

A local API benchmark using eight synthetic policy documents and 12 labeled retrieval questions produced the following document-level results:

| Strategy | Hit@1 | Hit@3 | MRR@3 |
|---|---:|---:|---:|
| Lexical | 66.7% | 100% | 0.819 |
| Vector | 100% | 100% | 1.000 |
| Hybrid | 83.3% | 100% | 0.917 |
| Reranked | 100% | 100% | 1.000 |

Reranking improved hybrid Hit@1 by 16.7 percentage points on this corpus; vector-only retrieval tied reranked retrieval. Three verified Redis cache miss/hit pairs yielded median client latency of **8,891 ms uncached vs 3,948 ms cached (55.6% reduction)**. See [benchmark methodology and results](docs/BENCHMARK.md). This is a small demonstration, not a claim of production-scale accuracy or throughput.

## Run locally

Prerequisites: Python 3.12 or 3.13 and Node.js 22 with npm. The React lockfile is required for reproducible installation.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
cd frontend
npm ci
npm run build
cd ..
```

### Local demonstration mode (no paid services required)

With `DATABASE_URL`, `REDIS_URL` and `GEMINI_API_KEY` unset, run:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open <http://localhost:8000/next/> for React, or <http://localhost:8000/> for the original dashboard. Register, upload the Markdown policies under `samples/`, and ask a question. Local mode uses lexical feature hashing and extractive answers, not Gemini semantic retrieval.

### Cloud-backed development mode

Create a PostgreSQL database with the `vector` extension enabled, a TLS Redis database, and a Gemini API key. Configure the following **server-side environment variables** before launching the same Uvicorn command. Do not paste real credentials into tracked files, screenshots or shell commands that will be shared.

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | PostgreSQL connection URI (TLS required for Neon) |
| `REDIS_URL` | Redis TLS TCP URI (`rediss://`) |
| `GEMINI_API_KEY` | Gemini API credential |
| `EMBEDDING_MODEL` | `gemini-embedding-001` (768-dimensional output) |
| `GENERATION_MODEL` | `gemini-3.5-flash-lite` was used in the local demonstration; select an available compatible model |
| `ATLAS_WORKER` | `1` enables the in-process ingestion worker |
| `DB_PATH` | SQLite path, defaults to `data/atlas.db` |

The `.env.example` is a template, not a credential store. The Python app reads process environment variables; it does not automatically load a `.env` file. Docker Compose reads `.env` for substitution. Use a fresh workspace or re-index documents if the embedding model changes. Gemini receives document excerpts and queries; use non-confidential sample data and review provider quotas and costs.

## API and testing

- `/docs`: interactive FastAPI OpenAPI documentation.
- `/api/health`: configured services and feature modes (not a comprehensive dependency health check).
- `/api/workspaces/{id}/ask`: retrieve and answer; lexical, vector, hybrid or reranked.
- `/api/workspaces/{id}/evaluate`: labeled retrieval evaluation.
- `/api/workspaces/{id}/ingestion-jobs`: queue documents and inspect job status.
- `/api/workspaces/{id}/members` and `/audit`: owner-only membership and audit operations.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
cd frontend
npm run build
cd ..
```

The reconstructed v0.6 source passed 37 automated backend tests in a local environment. Tests use SQLite and mocks for external services, and do not establish production security or PostgreSQL performance. The React production build has also passed on the development laptop. See [benchmark instructions](docs/BENCHMARK.md) for live evaluation.

## Container development

The multi-stage Dockerfile builds React and packages it with FastAPI. For local Docker development, copy `.env.example` to `.env` and optionally supply the cloud-backed settings, then run `docker compose up --build`. Compose binds to localhost and retains SQLite data in a named volume. Use one application process for the current worker design. Docker and the revised GitHub Actions workflow still require execution on a Docker-capable machine or GitHub runner.

## Known limitations and deployment readiness

- Small synthetic benchmark; no production load test, P95 latency study or confirmed HNSW query plan at scale.
- Citation ID validation is not claim-level factual verification. Prompt injection and unsupported questions need broader testing.
- Scanned/encrypted PDFs are not supported; upload parsing and embedding quotas are bounded.
- Redis retains old cache entries until TTL expires; the ingestion worker is intended for a single application process, not a horizontally scaled deployment.
- Workspace roles are enforced by the API, but audit logs are not tamper-proof. Public registration, email verification, rate limiting, secure session review, cost controls, HTTPS, operational monitoring and backup/recovery need further hardening before unrestricted public access.
- Current cloud services are used by a locally hosted application; a public frontend/backend deployment has not yet been verified.

## Repository layout

```text
app/           FastAPI, database, retrieval, jobs, cache, security
frontend/      React + TypeScript source
samples/       Fictional sample policies and evaluation cases
tests/         Automated backend regression tests
docs/          Benchmark methodology and results
.github/       CI workflow
benchmark_atlas.py  Reproducible live benchmark runner
```
