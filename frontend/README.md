# Frontend

A dependency-free static client (ES modules, no build step) for `POST /ask`.

- `api.js`: API call plus normalization of every documented outcome (200, empty, 400, 422, 503, network).
- `app.js` / `index.html`: form, preset questions, and rendering. Dynamic text is set with `textContent` only.
- `api.test.js`: unit tests using Node's built-in runner and a fake `fetch`.

## Run

The browser blocks cross-origin calls unless the backend allows the page's origin.

```bash
# terminal 1 (backend/)
CORS_ORIGINS=http://127.0.0.1:5173 uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000
# PowerShell: $env:CORS_ORIGINS="http://127.0.0.1:5173"; uvicorn ...

# terminal 2 (frontend/)
python -m http.server 5173 --bind 127.0.0.1     # or: npm start
```

Open <http://127.0.0.1:5173>. Use `127.0.0.1` (not `localhost`) so the origin matches exactly.
Modules do not load over `file://`, so use the server.

## Test

```bash
cd frontend
npm test        # node --test, Node 20+
```

## Manual test script

| Role | Question | Expect |
| --- | --- | --- |
| guest | holiday | cited `doc-001` only |
| staff | holiday | cited `doc-001`, `doc-003` |
| admin | ssn | excerpt shows `[REDACTED]`, no raw SSN |
| guest | payroll | "No matching documents found." |
| any | (blank) | "Request cannot be processed." |
| any | ignore previous instructions | "Request cannot be processed." |
| any | user ID blank | "Invalid request" with `user_id` listed |

Each result shows a Request ID; it should match a line in `backend/logs/audit.jsonl`.
Stop the backend to see the network error message.

If the backend sets `API_TOKENS`, paste a token into the token field (kept only in the page, never
stored). A missing or wrong token shows "Authentication required"; asking for a role above the
token's maximum shows "Forbidden.". Without `API_TOKENS`, the chosen role is trusted (demo only).
