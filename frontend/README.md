# Frontend (not built yet)

A thin client will live here: collect `user_id`, `role` and `question`, call `POST /ask`,
and render the answer, excerpts and `cited_doc_ids`.

Contract to build against (see the [root README](../README.md) and the backend's
`/openapi.json`):

- `POST /ask` returns 200, 400, 422 or 503; 400 and 503 bodies are generic `{"detail"}`.
- Every response carries `X-Request-ID` (matches the audit log). Browsers need CORS
  `expose_headers` to read it, and the backend has no CORS yet, so add it
  (restricted to the frontend's origin) when this client is built.
- `role` is caller-supplied in the demo; replace with server-derived auth first.
