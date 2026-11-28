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

## Sign-in

On load the page asks the backend `GET /me`:

- **No `API_TOKENS` on the server:** demo mode. No login screen; the role you pick is trusted.
- **`API_TOKENS` set:** a sign-in screen appears. Enter the API address and an access token. The
  page checks it with `/me`, shows "Signed in as <name>", and only offers roles up to that token's
  maximum. **Sign out** clears it.
- The token is kept in `sessionStorage` (this tab only; gone when the tab closes) so a reload
  stays signed in. A saved token that no longer works returns you to the sign-in screen.

Sign-in test steps (start the backend with
`API_TOKENS="alice:alice-token-0123456789:staff,root:root-token-0123456789abc:admin"`):

| Do this | Expect |
| --- | --- |
| Open the page | Sign-in screen |
| Sign in with a wrong token | "That token was not accepted." |
| Sign in as `alice` | "Signed in as alice", roles guest and staff only |
| Ask staff / holiday | `doc-001`, `doc-003` |
| Reload the page | Still signed in |
| Sign out | Back to sign-in; reload stays signed out |
| Sign in as `root` | Roles guest, staff and admin |

Tokens in the page are readable by any script on it, which is why the page sets a strict
Content-Security-Policy and never inserts API text as HTML. This is access-token sign-in, not
username/password; a real identity provider would replace `/me` and the token field.
