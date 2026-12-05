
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

Built with a focus on retrieval accuracy, backend performance, workspace security, and scalable system architecture.

## Live Deployment

- **Live Application:** [Launch Atlas RAG](https://atlas-rag-mr9e.onrender.com/next/)
- **API Documentation:** [Swagger UI](https://atlas-rag-mr9e.onrender.com/docs)
- **System Health:** [Health Endpoint](https://atlas-rag-mr9e.onrender.com/api/health)
- **CI/CD Pipeline:** [GitHub Actions](https://github.com/vatsal-404/atlas-rag/actions)

> Access is restricted to authorized accounts to protect application data and AI resource quotas. A live demonstration is available upon request. The application is hosted on Render's free tier and may experience cold starts.

## Features

- React + TypeScript dashboard with light/dark themes, document library, knowledge assistant, evaluation, history and workspace access controls.
- PDF, TXT and Markdown ingestion with overlapping chunks, page provenance, SHA-256 duplicate detection, a durable PostgreSQL job queue, automatic retries and job status tracking.
- Gemini embeddings (768 dimensions), PostgreSQL pgvector cosine search, HNSW indexing, GIN full-text search, reciprocal rank fusion (RRF), and optional Gemini listwise reranking.
- Evidence-grounded generation with validated citation identifiers and explicit abstention when the model cannot produce a supported answer.
- Redis query-embedding and supported-answer caching, expiration, document-set invalidation and graceful cache failure fallback.
- Owner, editor and viewer permissions enforced in the API, hashed passwords, bearer sessions and workspace audit logging.
- Protected deployment mode with an email allowlist, restricted registration, configurable API rate limiting and daily AI usage budgets.
- Local SQLite/extractive fallback for development without external services; this mode is not semantic AI search.
- Docker containerization and automated GitHub Actions CI/CD.
- Cloud deployment on Render integrated with Neon PostgreSQL, Upstash Redis and Gemini.

## Architecture

```mermaid
flowchart TD
    UI[React + TypeScript Dashboard] --> API[FastAPI REST API]
    API --> PROTECT[Deployment Protection and Rate Limiting]
    PROTECT --> AUTH[Session Authentication and Workspace RBAC]

    AUTH --> ASK[Question and Retrieval]
    AUTH --> UP[Upload and Job Status]
    AUTH --> AUDIT[Workspace Audit Logging]

    UP --> JOB[(PostgreSQL Durable Ingestion Jobs)]
    JOB --> WORK[Single-Process Ingestion Worker]
    WORK --> PARSE[Parse and Chunk Documents]
    PARSE --> EMB[Gemini Embeddings]
    EMB --> DB[(Neon PostgreSQL + pgvector)]

    ASK --> CACHE[(Upstash Redis Cache)]
    CACHE -->|Hit| API
    CACHE -->|Miss| QE[Query Embedding]
    QE --> V[Vector Cosine Search / HNSW]
    CACHE -->|Miss| F[PostgreSQL Full-Text Search / GIN]

    DB --> V
    DB --> F
    V --> RRF[Reciprocal Rank Fusion]
    F --> RRF
    RRF --> RR[Optional Gemini Reranking]
    RR --> GEN[Gemini Answer Generation]
    GEN --> CITE[Citation Validation / Abstention]
    CITE --> API
    CITE --> CACHE

    AUDIT --> DB
    API --> DB
```

The PostgreSQL implementation creates its schema and indexes at startup. Query results are scoped to the authorized workspace and embedding mode. HNSW is available for compatible 768-dimensional vectors; actual index selection depends on the query planner and dataset.

## Technology Stack

| Layer | Technology |
|---|---|
| Frontend | React 19, TypeScript, Vite 6.4.6 |
| Backend | Python, FastAPI, Uvicorn |
| Database | PostgreSQL 17 on Neon; SQLite fallback |
| Vector Search | pgvector, HNSW, Cosine Similarity |
| Lexical Search | PostgreSQL Full-Text Search, GIN |
| Hybrid Retrieval | Reciprocal Rank Fusion (RRF) |
| Artificial Intelligence | Gemini Embeddings, Generation and Listwise Reranking |
| Caching | Redis on Upstash |
| Background Processing | PostgreSQL Durable Job Queue |
| Security | RBAC, Audit Logging, Rate Limiting, Email Allowlist |
| Testing | Pytest |
| CI/CD | GitHub Actions |
| Containerization | Docker |
| Deployment | Render |

## Measured Results

### Retrieval Performance

A local API benchmark using eight synthetic policy documents and 12 labeled retrieval questions produced the following document-level results:

| Strategy | Hit@1 | Hit@3 | MRR@3 |
|---|---:|---:|---:|
| Lexical | 66.7% | 100% | 0.819 |
| Vector | 100% | 100% | 1.000 |
| Hybrid | 83.3% | 100% | 0.917 |
| Reranked | 100% | 100% | 1.000 |

Reranking improved hybrid Hit@1 by **16.7 percentage points**, achieving a perfect Hit@1 and MRR@3 score on this benchmark. Vector-only retrieval tied reranked retrieval on the same corpus.

### Redis Caching Performance

| Metric | Without Cache | With Redis Cache |
|---|---:|---:|
| Test 1 | 7,806 ms | 3,893 ms |
| Test 2 | 9,406 ms | 3,948 ms |
| Test 3 | 8,891 ms | 4,185 ms |
| Median Latency | 8,891 ms | 3,948 ms |

- **55.6% reduction in median response latency.**
- **Approximately 2.25x faster cached responses.**
- All three cache miss/hit pairs were successfully verified.

See [benchmark methodology and results](docs/BENCHMARK.md) for detailed evaluation.

These measurements represent a controlled benchmark, not production-scale accuracy or throughput.

## Run Locally

### Prerequisites

- Python 3.12 or 3.13
- Node.js 22
- npm
- Git

The React lockfile is required for reproducible dependency installation.

### Installation

```powershell
git clone https://github.com/vatsal-404/atlas-rag.git
cd atlas-rag

python -m venv .venv

.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt

cd frontend
npm ci
npm run build
cd ..
```

### Local Demonstration Mode

No external AI or database services are required.

With `DATABASE_URL`, `REDIS_URL` and `GEMINI_API_KEY` unset, run:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open:

- React Dashboard: http://localhost:8000/next/
- Original Dashboard: http://localhost:8000/
- API Documentation: http://localhost:8000/docs

Register an account, upload the Markdown policies under `samples/`, and ask a question.

Local mode uses lexical feature hashing and extractive answers rather than Gemini semantic retrieval.

### Cloud-Backed Development Mode

Create a PostgreSQL database with the `vector` extension enabled, a TLS Redis database, and a Gemini API key.

Configure the following server-side environment variables before starting the application.

| Variable | Purpose |
|---|---|
| `DATABASE_URL` | PostgreSQL connection URI with TLS |
| `REDIS_URL` | Redis TLS TCP URI (`rediss://`) |
| `GEMINI_API_KEY` | Gemini API credential |
| `EMBEDDING_MODEL` | `gemini-embedding-001` |
| `GENERATION_MODEL` | `gemini-3.5-flash-lite` or a compatible available model |
| `ATLAS_WORKER` | Enables the ingestion worker when set to `1` |
| `DB_PATH` | SQLite path, defaults to `data/atlas.db` |
| `ATLAS_PROTECTED_MODE` | Enables protected deployment mode |
| `ATLAS_ALLOWED_EMAILS` | Authorized account email allowlist |
| `ATLAS_AI_DAILY_UNITS` | Configurable global daily AI usage budget |
| `ATLAS_ASK_PER_MINUTE` | Configurable per-user query rate limit |
| `PORT` | Application server port |

The `.env.example` file is a configuration template, not a credential store. The Python application reads process environment variables and does not automatically load a `.env` file. Docker Compose reads `.env` for substitution.

Never commit real credentials or API keys to the repository.

Use a fresh workspace or re-index documents when changing embedding models. Gemini receives document excerpts and queries, so review provider privacy policies, quotas and costs before processing sensitive information.

## Security and Access Control

Atlas implements workspace-level role-based access control with three permission levels:

| Permission | Owner | Editor | Viewer |
|---|---|---|---|
| Ask questions | Yes | Yes | Yes |
| View documents | Yes | Yes | Yes |
| View query history | Yes | Yes | Yes |
| Run evaluations | Yes | Yes | Yes |
| Upload documents | Yes | Yes | No |
| Delete documents | Yes | Yes | No |
| Manage members | Yes | No | No |
| View audit logs | Yes | No | No |

Additional security measures include:

- Password hashing and bearer-session authentication.
- Backend-enforced workspace permissions.
- Workspace isolation.
- Audit logging for selected operations.
- Restricted account access through an email allowlist.
- Disabled public registration in protected mode.
- Configurable query and authentication rate limits.
- Persistent AI usage counters.
- Daily AI usage budgets.
- Server-side environment variable management.

The hosted application runs in protected mode to prevent unauthorized use of application data and AI resources.

AI usage budgets are internal application counters, not guaranteed provider billing limits.

See [Deployment Protection](DEPLOYMENT_PROTECTION.md) for more information.

## API and Testing

### API Endpoints

| Endpoint | Purpose |
|---|---|
| `/docs` | Interactive FastAPI OpenAPI documentation |
| `/api/health` | Configured services and feature modes |
| `/api/workspaces/{id}/ask` | Retrieve evidence and generate cited answers |
| `/api/workspaces/{id}/evaluate` | Labeled retrieval evaluation |
| `/api/workspaces/{id}/ingestion-jobs` | Document ingestion and job tracking |
| `/api/workspaces/{id}/members` | Workspace membership management |
| `/api/workspaces/{id}/audit` | Workspace audit logging |

The health endpoint reports configured services and feature modes. It is not a comprehensive dependency health check.

### Run Backend Tests

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

### Build Frontend

```powershell
cd frontend
npm ci
npm run build
cd ..
```

### Security Audit

```powershell
cd frontend
npm audit
cd ..
```

### Verification Results

| Check | Result |
|---|---|
| Automated Backend Tests | 42 Passed |
| TypeScript Type Checking | Passed |
| React Production Build | Passed |
| Docker Image Build | Passed |
| Container Smoke Test | Passed |
| GitHub Actions CI | Passed |
| npm Security Audit | 0 Reported Vulnerabilities |
| Render Deployment | Successful |
| PostgreSQL Integration | Verified |
| Redis Caching | Verified |
| Gemini Retrieval and Generation | Verified |

Backend tests use SQLite and mocks for external services. Live integration tests and benchmarks were conducted separately using Neon, Upstash and Gemini. These checks do not establish production-grade security.

## Docker and Container Development

The multi-stage Dockerfile builds the React frontend and packages it with the FastAPI backend in a single container.

For local Docker development, copy `.env.example` to `.env` and optionally supply the cloud-backed settings.

```bash
docker compose up --build
```

Docker Compose binds to localhost and retains SQLite data in a named volume.

Use one application process for the current background worker design.

The Docker image build and container smoke tests have been successfully verified through GitHub Actions, and the container has been deployed on Render.

## CI/CD Pipeline

GitHub Actions automatically runs the following checks:

1. Python dependency installation.
2. Automated backend regression tests.
3. TypeScript type checking.
4. React production compilation.
5. Docker image compilation.
6. Container startup and health endpoint smoke testing.

Render is configured to automatically deploy updates from the `main` branch.

## Cloud Infrastructure

| Service | Provider |
|---|---|
| Application Hosting | Render |
| PostgreSQL Database | Neon |
| Vector Database | pgvector on Neon |
| Redis Cache | Upstash |
| Embeddings and LLM | Google Gemini |
| Source Control | GitHub |
| Continuous Integration | GitHub Actions |

The cloud application is deployed in Singapore and uses restricted account authentication.

## Known Limitations

- Retrieval performance was evaluated on a small synthetic benchmark rather than production-scale data.
- Large-scale load testing, P95 latency analysis and HNSW query-plan verification remain future improvements.
- Citation ID validation does not establish claim-level factual correctness.
- Prompt injection resistance and unsupported-question handling require broader evaluation.
- Scanned and encrypted PDFs are not currently supported.
- Redis cache entries expire according to their configured TTL.
- The ingestion worker is designed for a single application process rather than horizontally scaled deployment.
- Audit logs are not tamper-proof.
- Render's free tier may introduce cold-start delays.
- Public registration is intentionally disabled on the hosted application.
- Further session security review, operational monitoring, backup and recovery testing, and independent security assessment would be required before unrestricted production use.

Atlas is an enterprise-inspired engineering portfolio project, not a production-certified enterprise service.

## Repository Layout

```text
atlas-rag/
|
|-- app/
|   |-- main.py
|   |-- db.py
|   |-- rag.py
|   |-- retrieval.py
|   |-- rerank.py
|   |-- cache.py
|   |-- jobs.py
|   |-- security.py
|   |-- limits.py
|   |-- static/
|
|-- frontend/
|   |-- src/
|   |-- package.json
|   |-- package-lock.json
|
|-- samples/
|-- tests/
|-- docs/
|-- .github/workflows/
|
|-- benchmark_atlas.py
|-- requirements.txt
|-- requirements-dev.txt
|-- Dockerfile
|-- compose.yaml
|-- .env.example
|-- .gitignore
|-- README.md
```

## Author

**Vatsal Sharma**

- GitHub: [vatsal-404](https://github.com/vatsal-404)
- Project Repository: [Atlas RAG](https://github.com/vatsal-404/atlas-rag)

---

Atlas RAG — Intelligent retrieval, grounded answers, and secure knowledge management.
