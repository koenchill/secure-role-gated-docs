# Secure Role-Gated Docs

A small, fully deterministic FastAPI service that answers questions from four synthetic
documents, gated by caller role, with redaction applied before indexing and an audit log.
No network calls, no models, no real secrets.

> **Demo mode:** with no `API_TOKENS` set, the caller supplies `role` and it is trusted.
> Set `API_TOKENS` (and `REQUIRE_AUTH=1`) before any non-local exposure; see
> [Authentication](#authentication). The service binds to `127.0.0.1` by default.

## Architecture

```
Client ──HTTP/JSON──▶ API layer (main.py)
                          │
                          ├─▶ Policy layer (policy.py): blocked phrases, redaction, role rank
                          ├─▶ Store layer  (store.py):  validated docs, search, excerpts
                          └─▶ Audit        (audit.py):  one JSON line per handled /ask
Data: backend/data/docs.json (validated at startup)
Log:  backend/logs/audit.jsonl (created on first write)
```

## Repository layout

```
backend/    FastAPI service: src/app, tests/, data/, pyproject.toml
frontend/   Static client, no build step; run and test steps in frontend/README.md
.github/    CI (runs in backend/) and Dependabot
```

`create_app(docs_path, audit_path)` injects paths, so tests and local runs stay isolated.
Bad document data makes `create_app` raise, so the service refuses to start.

## Quickstart

Requires Python 3.11+.

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -e ".[dev]"
uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000/docs> for Swagger UI. All backend commands run from `backend/`.

Configuration (environment variables):

| Variable | Purpose |
| --- | --- |
| `DOCS_PATH` | Documents file. Defaults to `backend/data/docs.json`; **required** if installed non-editably. |
| `AUDIT_PATH` | Audit log file. Defaults to `backend/logs/audit.jsonl`. |
| `DISABLE_DOCS=1` | Turn off Swagger UI, ReDoc and `/openapi.json`. |
| `CORS_ORIGINS` | Comma-separated allowed browser origins (e.g. `http://127.0.0.1:5173`). Off by default; `*` is ignored. |
| `API_TOKENS` | `label:token:role,...` (token >= 16 chars). Enables bearer auth; see below. |
| `REQUIRE_AUTH=1` | Refuse to start unless `API_TOKENS` is set (prevents accidentally running open). |

### Authentication

When `API_TOKENS` is set, `POST /ask` requires `Authorization: Bearer <token>`. A token grants a
**maximum role**; the request's `role` may be that role or lower (least privilege), otherwise `403`.
Missing or wrong tokens return `401`. Auth runs before body validation. `/health` and `/ready`
stay open. Audit lines record the token's `label` as `principal` (never the token).
Generate tokens with e.g. `python -c "import secrets; print(secrets.token_urlsafe(32))"` and
keep them out of the repo.

`GET /ready` returns `200 {"status": "ready"}` when the audit location is writable
(otherwise 503). It is not audited and creates nothing.

## Test and lint

```bash
cd backend
pytest
ruff check .
ruff format --check .
```

## API contract

| Endpoint | Result |
| --- | --- |
| `GET /health` | `200 {"status": "ok"}` (not audited) |
| `POST /ask` | see below |

`POST /ask` body: `{"user_id": str (non-blank, <=64), "role": "guest|staff|admin", "question": str (<=500)}`

- **200** `{"answer", "excerpts": [{"doc_id","title","excerpt"}], "cited_doc_ids": [...]}`:
  up to 2 ranked, redacted excerpts. With no match, `answer` is `No matching documents found.`
  and both lists are empty. Every response carries an `X-Request-ID` header that matches the
  audit line (422 and unhandled 500 responses carry it too, but are not audited).
- **400** `{"detail": "Request cannot be processed."}`: blank question or blocked phrase.
- **401** `{"detail": "Authentication required."}` and **403** `{"detail": "Forbidden."}`: only when auth is enabled.
- **413** `{"detail": "Request too large."}`: declared body over 8 KB (not audited).
- **422** `{"detail": "Invalid request.", "errors": [{"field","type"}]}`: never echoes input.
- **503** `{"detail": "Service temporarily unavailable."}`: audit write failed; no content returned.

### Rules

- Roles: `guest < staff < admin`. A caller sees docs at or below their role.
- Title and body are redacted (SSNs, labeled API keys) before indexing; `[REDACTED]` is not searchable.
- Whole-word, case-insensitive match; common filler words ignored.
- Rank by number of distinct matching words, ties by document ID; max two results.
- Excerpt: first matching body sentence (opening sentence for title-only matches), max 200 chars.
- Audit line: UTC timestamp, request ID, principal (token label, or null), role (null when
  unauthenticated), outcome (`ok`, `no_match`, `blank`, `blocked`, `forbidden`, `unauthorized`),
  result count. No `user_id`, question, or answer. 413 and 422 are not audited.
- Redaction (pattern-based, applied to every role): dashed or labeled SSNs, `sk_/pk_/rk_` keys,
  AWS `AKIA...` and GitHub `ghp_...` tokens, and labeled `api key`/`secret`/`token`/`password` values.

## Demo (about 5 minutes)

```bash
# Guest: only doc-001
curl -s -X POST localhost:8000/ask -H "content-type: application/json" \
  -d '{"user_id":"demo","role":"guest","question":"holiday"}'
# Staff: doc-001 and doc-003
curl -s -X POST localhost:8000/ask -H "content-type: application/json" \
  -d '{"user_id":"demo","role":"staff","question":"holiday"}'
# Admin: redacted excerpt
curl -s -X POST localhost:8000/ask -H "content-type: application/json" \
  -d '{"user_id":"demo","role":"admin","question":"ssn"}'
# Matching audit events
cat logs/audit.jsonl
```

Windows PowerShell (where `curl` is an alias, so use `Invoke-RestMethod`):

```powershell
$body = '{"user_id":"demo","role":"staff","question":"holiday"}'
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/ask -ContentType application/json -Body $body
Get-Content logs\audit.jsonl
```

## Production notes

Run with `API_TOKENS` and `REQUIRE_AUTH=1` (token auth is basic: static tokens, no expiry or
per-user management; use an identity provider for anything larger). Also:

- Run behind a TLS-terminating reverse proxy; enforce request-size and rate limits there.
  The app rejects a declared `Content-Length` over 8 KB with `413` but cannot cap chunked bodies.
- Set `DISABLE_DOCS=1` and list only your real frontend origin in `CORS_ORIGINS`.
- Each audit line is a single `O_APPEND` write, so multiple workers can share one file.
  Rotate and ship `AUDIT_PATH` externally (e.g. logrotate with `copytruncate`), and alert on `503`s:
  a full or unwritable disk makes `/ask` fail closed. Use `/ready` as the readiness probe.
- Responses send `Cache-Control: no-store` because content is role-gated.
- CI enforces ruff, pytest with 90% coverage, `pip-audit`, and Node tests.

## Contributing

1. Fork, branch, then `cd backend` and `pip install -e ".[dev]"`.
2. Keep changes deterministic (no network or model calls) and add tests in `tests/`.
3. Run `ruff check .`, `ruff format .` and `pytest` before opening a PR; CI runs the same.

## Deferred

LLM/embeddings, user management and token expiry, containers/cloud, rate limiting, CORS, metrics.

## License

MIT
