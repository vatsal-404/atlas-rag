# Protected Atlas deployment

This upgrade is opt-in for local development. On Render, configuring a Gemini key without protected mode stops startup. In protected mode PostgreSQL and a nonempty allowlist are mandatory. Existing accounts must already exist in the selected database. Registration is disabled; an allowlisted email alone does not create an account. Existing sessions are checked against the allowlist on authenticated requests. Keep passwords private. Use a dedicated demo database or only synthetic data; all shared workspace members can read shared history.

Set these Render environment variables together after CI passes:

- `ATLAS_PROTECTED_MODE=1`
- `ATLAS_ALLOWED_EMAILS`: comma-separated, pre-existing approved account emails
- `ATLAS_AI_DAILY_UNITS=300` (adjust to your provider quota; counts each embedding input and each generation/reranking request, including retries)
- `ATLAS_ASK_PER_MINUTE=6`
- `DATABASE_URL`, `REDIS_URL`, `GEMINI_API_KEY`: actual secret values, entered in Render only
- `EMBEDDING_MODEL=gemini-embedding-001`
- `GENERATION_MODEL=gemini-3.5-flash-lite` (use the model verified locally)
- `PORT=8000`

Daily windows reset at midnight UTC; per-minute windows reset at minute boundaries. Limits are atomic database counters and fail closed when storage is unavailable. Login has global 30/minute and per-approved-email 5/minute limits. Workspace creation and upload submissions each have a 5/day per-account limit, evaluation has 2/day per account, and queries have the configured per-minute cap. Cached queries count toward the query rate but do not consume AI units. The daily AI counter is a safety ceiling, not provider token accounting or a billing guarantee. Existing queued jobs also consume AI units. If running a local instance against the same live provider/database, turn on the same protected settings locally or local unprotected requests bypass the budget. A shared global login cap may temporarily deny legitimate users during abuse; dedicated edge rate limiting, request body limits, load testing and operational monitoring are future work. The current registration form remains visible but its endpoint refuses registration when protected. A public URL does not imply open account access.

Verify `/api/health`: protected_mode true, public_registration false, usage_limits true. Check allowed-account login and denied registration, then ask a sample question. Do not send or commit credentials. Local tests cover limits and access decisions; live PostgreSQL behavior still requires verification.
