# Atlas RAG v0.6 — workspace access and audit

Extract into the existing atlas-rag root with the backend stopped. This patch adds two tables on startup (`workspace_members`, `audit_events`); it does not rewrite existing records. Existing workspace owners retain ownership. Back up your database before applying schema changes.

From the project root in the same configured PowerShell session:

```powershell
cd frontend
npm run build
cd ..
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000
```

Open http://localhost:8000/next/ and sign in. The health endpoint includes `authorization: workspace-rbac-v1` and `audit_log: true`.

## Permissions

Owner: all workspace operations, including member management and audit access.
Editor: ask, evaluate, read shared history, list documents/jobs, upload and delete documents.
Viewer: ask, evaluate, read shared history and list documents/jobs; no upload/delete or member management.
Nonmembers: cannot access a workspace. Existing registered accounts can be granted access by their email. Sharing grants access to existing documents and query history. Owner transfer and invitation/email verification are not implemented. Changing roles and removing members takes effect for subsequent server requests; refresh or sign in again to update the navigation. Information already disclosed cannot be revoked. Pending uploads by a user whose write permission has been revoked fail when processed; permission is checked again before indexing. In-flight processing may already have sent data to the embedding provider before revocation.

The audit view returns the latest 100 selected successful events (workspace creation, member changes, document adds/deletes, queued/completed ingestion and queries). Audit events contain actor, action, time and target metadata, not raw document content, questions, credentials or answers. Existing events are not backfilled. The log is not tamper-proof, and does not capture all failed requests or provider errors. Query history is separate and stores actual question and answer content.

## Tests

Run `python -m pytest -q` using the project virtual environment with requirements-dev installed. 37 local automated tests passed during packaging, including the previous 33 and four RBAC/audit test cases. React syntax transpilation passed; full type checking/build and live Neon testing still require verification. Tests use local SQLite and mocked external services; no production security review has been performed.

## Live smoke test

Register a separate test account using a different email (no verification emails are sent). Sign in as the original owner and choose Access & audit. Grant Viewer access to a sample-data workspace, then sign in as the test account in a private browser window. Verify reading/asking works and upload/delete controls are absent. Upgrade to Editor and refresh/relogin, test a harmless upload, then remove access. Refresh the test account, and verify the shared workspace disappears. Check the owner's audit log for events. Use only non-confidential samples. For public deployment, additional controls are needed: rate limiting, account/email verification or gated registration, HTTPS, operational monitoring, secure session review, and a production-scale security test.
