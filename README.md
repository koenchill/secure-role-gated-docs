# Secure Role-Gated Docs

Ask a question. Get an answer from company documents, but only from the documents your role is
allowed to see, with secrets blacked out and every request logged.

## The problem it solves

Teams keep documents with different sensitivity: public info, staff-only policies, and admin
material that contains secrets. Anyone searching these should see only what they are allowed to,
and nobody should ever see raw secrets (like SSNs or API keys), even in a document they can open.
You also need a record of who asked for what.

This project is a small, predictable starter that does exactly that. It uses no AI and no
internet, so the same question always gives the same answer.

## How it works (the business rules)

1. **Three roles:** `guest`, `staff`, `admin`. Each level sees its own documents plus everything below it.
   - guest sees guest documents
   - staff sees guest and staff documents
   - admin sees everything
2. **Secrets are hidden first.** Before anything is searched or shown, SSNs, API keys, tokens and
   passwords are replaced with `[REDACTED]`. This applies to every role, admins included.
3. **Search is simple.** Your words are matched against document titles and text (whole words only,
   ignoring filler words like "the" and "is").
4. **Best matches first.** Documents with more matching words rank higher. At most two come back.
5. **Short answers.** Each result is the first matching sentence (up to 200 characters), with its title
   and document ID.
6. **Some requests are refused.** Blank questions and a short list of blocked phrases
   (like "ignore previous instructions") are turned down.
7. **Everything is logged.** Each request writes one line to an audit log: time, request ID, who
   (if sign-in is on), role, and result. The question text and user ID are never logged.
8. **If logging breaks, nothing is returned.** Safer to fail than to answer without a record.

Example: asking "holiday" as a guest returns one document; as staff it returns two.

## Architecture

### The big picture

The web page never touches documents directly. It only talks to the backend, and the backend is
the one place where the rules are enforced.

```mermaid
flowchart LR
    U([Person]) --> F

    subgraph Browser
        F["Frontend page<br/>sign-in, ask form, results"]
    end

    F -- "HTTP + JSON<br/>(the contract)" --> A

    subgraph Backend["Backend (FastAPI)"]
        A["API layer<br/>main.py"]
        AU["Sign-in check<br/>auth.py"]
        P["Rules<br/>policy.py<br/>roles, redaction, blocked phrases"]
        S["Document store<br/>store.py<br/>search and excerpts"]
        L["Audit writer<br/>audit.py"]
        A --> AU
        A --> P
        A --> S
        A --> L
    end

    S -. "read once at startup" .-> D[("data/docs.json<br/>4 sample documents")]
    L -- "one line per request" --> G[("logs/audit.jsonl")]
```

| Part | Job | Why it is separate |
| --- | --- | --- |
| **Frontend** | Shows the sign-in screen and the ask form, displays answers and error messages. | It is only a display. It decides nothing about who may see what. |
| **API layer** | Receives requests, runs the steps in order, sends back the reply. | One place that defines the contract. |
| **Sign-in check** | Confirms the access token and finds the highest role it allows. | Easy to swap for a real login system later. |
| **Rules** | Role levels, hiding secrets, blocked phrases. | The business rules live here, not scattered around. |
| **Document store** | Loads and checks documents at startup, hides secrets once, then searches. | Raw secrets are never kept in memory for searching. |
| **Audit writer** | Adds one line per request to the log. | Logging problems are handled in one place. |

### What happens when someone asks a question

```mermaid
sequenceDiagram
    actor User
    participant Page as Frontend
    participant API as Backend API
    participant Rules as Rules and Store
    participant Log as Audit log

    User->>Page: Sign in with token
    Page->>API: GET /me (token)
    API-->>Page: name and highest role allowed
    Note over Page: Only roles up to that level are offered

    User->>Page: Pick a role, type a question
    Page->>API: POST /ask (token, role, question)
    API->>API: Check size, check token (401 if bad)
    API->>API: Check input (422 if bad), check role is allowed (403 if too high)
    API->>Rules: Blank or blocked phrase? (400 if so)
    API->>Rules: Search only documents this role may see
    Rules-->>API: Up to two redacted excerpts
    API->>Log: Write one audit line
    alt Log written
        API-->>Page: 200 with answer and cited documents
    else Log failed
        API-->>Page: 503 with no content
    end
    Page-->>User: Show answer, citations and request ID
```

Every step can stop the request early with a plain error, and nothing after that step runs. The
audit line is written before the answer is sent, so an answer is never given without a record.

### When the service starts

1. Read `data/docs.json` and check every document (required fields, unique IDs, valid roles).
2. Hide secrets in every title and body, then build the search index from the cleaned text.
3. Read the sign-in settings and check them.

If any check fails, the service refuses to start instead of running with bad data.

## The frontend (`frontend/`)

A simple web page. If the server has sign-in turned on, you first see a sign-in screen where you
enter an access token; the page then shows who you are and offers only the roles you may use.
Then pick a role, type a question, and see the answer, the cited documents and a request ID that
matches the audit log. It has one-click example questions and shows clear messages for refused
requests, bad input, a wrong or expired token, or a server that is down.

No build step, no install. See [`frontend/README.md`](frontend/README.md) for how to open it and a
checklist for manual testing.

## The contract (what the backend promises)

Endpoints:

- `GET /health` replies `{"status": "ok"}` when the service is up.
- `GET /me` tells the page who is signed in: `auth_required`, `principal` (the token's name) and
  `max_role`. With sign-in on, a missing or wrong token gets 401. With sign-in off, it says
  `auth_required: false`.
- `POST /ask` takes `user_id`, `role` and `question` and returns:

| Result | Meaning |
| --- | --- |
| **200** | `answer`, up to two `excerpts`, and `cited_doc_ids`. If nothing matches: "No matching documents found." with empty lists. |
| **400** | Blank question or blocked phrase. Same generic message for both. |
| **401 / 403** | Only when sign-in is on: missing/wrong token, or asking for a role above your token's limit. |
| **413** | Request body too large. |
| **422** | Bad input (for example an unknown role). Names the field, never repeats what you sent. |
| **503** | The audit log could not be written, so no content is returned. |

Every response includes an `X-Request-ID` header. Interactive docs are at `/docs` when the server is running.

## The backend (`backend/`)

A Python [FastAPI](https://fastapi.tiangolo.com) service in three simple layers:

- **API** (`main.py`): receives requests and replies.
- **Rules** (`policy.py`): roles, secret hiding, blocked phrases.
- **Documents** (`store.py`): loads the four sample documents in `data/docs.json`, checks them at
  startup (the service refuses to start if they are broken), then searches them.

Plus `audit.py` (the log) and `auth.py` (optional sign-in).

## Run it

You need Python 3.11+ (and Node 20+ only for the frontend tests).

```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate     Mac/Linux: source .venv/bin/activate
pip install -e ".[dev]"
uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8000
```

Open <http://127.0.0.1:8000/docs> to try it. For the web page, follow
[`frontend/README.md`](frontend/README.md).

Try it in PowerShell:

```powershell
$body = '{"user_id":"demo","role":"staff","question":"holiday"}'
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8000/ask -ContentType application/json -Body $body
Get-Content logs\audit.jsonl
```

## Run the tests

```bash
cd backend && pytest && ruff check .
cd frontend && npm test
```

GitHub runs the same checks automatically on every push.

## Turning on sign-in and other settings

Set these as environment variables before starting the backend:

- `API_TOKENS` turns on sign-in. Format: `name:secret-token:role,name2:token2:role2`. Each token
  (at least 16 characters) sets the highest role that person can use. The audit log records the
  name, never the token.
- `REQUIRE_AUTH=1` refuses to start if no tokens are set, so you cannot run open by accident.
- `CORS_ORIGINS` lists the web page addresses allowed to call the API (for example
  `http://127.0.0.1:5173`).
- `DISABLE_DOCS=1` hides the `/docs` pages.
- `DOCS_PATH` and `AUDIT_PATH` change where documents and the log live.

Without `API_TOKENS`, the role you send is trusted. That is fine for a local demo only.

## Before real use

This is a starter, not a finished product. Known limits:

- Secret hiding looks for known patterns (SSNs, common key formats, labeled secrets). Other secret
  shapes can slip through.
- Tokens are static: no expiry, no user management.
- The audit log is a local file with no rotation. Several server workers can safely share it
  (tested with 4 workers and 600 simultaneous requests). Watch for 503 errors if the disk fills up.
- Run behind HTTPS and a reverse proxy that limits request size and rate.

More detail is in [`SECURITY.md`](SECURITY.md).

## Contributing

Fork, make a change with tests, run the test commands above, open a pull request.

## License

MIT
