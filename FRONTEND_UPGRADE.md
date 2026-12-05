# Atlas React frontend upgrade (v0.5)

Extract this patch into the existing `atlas-rag` project root. It adds `frontend/` only (plus this guide). No backend code, data, credentials, or existing static dashboard is overwritten.

From your existing PowerShell session at the project root (stop Uvicorn with Ctrl+C first):

```powershell
cd frontend
npm install
npm run build
cd ..
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000
```

Open http://localhost:8000/next/ (include the trailing slash). The original UI remains at http://localhost:8000/. The new UI uses the same-origin `/api` endpoints and the existing sessionStorage token. It does not need a new account or workspace. API secrets remain in the backend process environment. Do not place secrets in frontend source or environment files.

The Vite production build generates `app/static/next/`, which is served automatically by the existing FastAPI static mount. Node is needed only to build the frontend, not to serve it. No Docker or extra development server is necessary. If npm reports a build error, do not overwrite your old frontend; report the error without secrets.

## Verification
- Open the new UI, sign in if required, and switch between your workspaces.
- Ask a question using Hybrid + Gemini reranker; expand a citation, repeat the query, and inspect cache status.
- Check documents, upload a non-sensitive sample, and watch job statuses.
- Open evaluation, run sample cases only if the corresponding sample files are indexed; inspect history.
- Toggle light/dark theme.

The React/TypeScript syntax was checked using the installed TypeScript transpiler. API routes and fields were checked against the latest reranking patch. Full dependency installation, TypeScript semantic checking, production build, and browser testing were blocked by npm registry DNS in the build environment and must be verified locally. The dependency versions are specified in package.json; npm install creates the lockfile. Keep the lockfile for reproducibility after the first successful install.
