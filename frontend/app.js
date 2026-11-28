import {
  ask,
  clearSession,
  getMe,
  loadSession,
  rolesUpTo,
  saveSession,
} from "./api.js";

const DEFAULT_BASE_URL = "http://127.0.0.1:8000";
const PRESETS = ["holiday", "ssn", "payroll", "ignore previous instructions", ""];

const $ = (id) => document.getElementById(id);
const form = $("ask-form");
const out = $("result");

let session = null; // { baseUrl, token, principal, maxRole, authRequired } while signed in

// All dynamic text goes through textContent (never innerHTML).
function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function showLogin(message = "") {
  session = null;
  $("app-view").hidden = true;
  $("login-view").hidden = false;
  $("login-error").textContent = message;
  $("token").value = "";
}

function showApp(s) {
  session = s;
  $("whoami").textContent = s.authRequired
    ? `Signed in as ${s.principal} (can use roles up to ${s.maxRole})`
    : "Demo mode: no sign-in required, the chosen role is trusted.";
  $("api-url").textContent = s.baseUrl;
  $("sign-out").hidden = !s.authRequired;
  $("role").replaceChildren(...rolesUpTo(s.maxRole).map((r) => new Option(r, r)));
  out.replaceChildren();
  $("login-view").hidden = true;
  $("app-view").hidden = false;
}

/** Check the token with the API; show the app on success, the login form otherwise. */
async function signIn(baseUrl, token, { quiet = false } = {}) {
  const r = await getMe(baseUrl, token);
  if (r.kind === "ok") {
    if (r.authRequired) saveSession({ baseUrl, token });
    else clearSession();
    showApp({ baseUrl, token, principal: r.principal, maxRole: r.maxRole, authRequired: r.authRequired });
  } else if (r.kind === "unauthorized") {
    clearSession();
    showLogin(quiet ? "" : "That token was not accepted.");
  } else {
    showLogin(r.message);
  }
}

$("login-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const button = ev.target.querySelector("button[type=submit]");
  button.disabled = true;
  try {
    await signIn($("base-url").value.trim() || DEFAULT_BASE_URL, $("token").value.trim());
  } finally {
    button.disabled = false;
  }
});

$("sign-out").addEventListener("click", () => {
  clearSession();
  showLogin();
});

for (const q of PRESETS) {
  const b = document.createElement("button");
  b.type = "button";
  b.textContent = q === "" ? "(blank)" : q;
  b.addEventListener("click", () => {
    $("question").value = q;
    form.requestSubmit();
  });
  $("presets").append(b);
}

function render(r) {
  out.replaceChildren();
  const status = el("p", "", `status ${r.kind}`);
  out.append(status);

  switch (r.kind) {
    case "ok":
    case "empty":
      status.textContent = r.answer;
      for (const e of r.excerpts) {
        const card = el("article", undefined, "excerpt");
        card.append(el("h3", `${e.title} (${e.doc_id})`), el("p", e.excerpt));
        out.append(card);
      }
      out.append(el("p", `Cited: ${r.citedDocIds.join(", ") || "none"}`, "meta"));
      break;
    case "invalid": {
      status.textContent = "Invalid request";
      const list = el("ul");
      list.append(...r.errors.map((m) => el("li", m)));
      out.append(list);
      break;
    }
    default:
      status.textContent = r.message;
  }
  if (r.requestId) out.append(el("p", `Request ID: ${r.requestId}`, "meta"));
}

form.addEventListener("submit", async (ev) => {
  ev.preventDefault();
  if (!session) return;
  const button = form.querySelector("button[type=submit]");
  button.disabled = true;
  try {
    const result = await ask(
      session.baseUrl,
      { user_id: $("user-id").value, role: $("role").value, question: $("question").value },
      undefined,
      session.token,
    );
    if (result.kind === "unauthorized") {
      clearSession();
      showLogin("Your session ended: the token is no longer accepted. Please sign in again.");
    } else {
      render(result);
    }
  } finally {
    button.disabled = false;
  }
});

// Start: reuse this tab's saved session if any, otherwise see whether sign-in is needed.
const saved = loadSession();
$("base-url").value = saved?.baseUrl ?? DEFAULT_BASE_URL;
signIn($("base-url").value, saved?.token ?? "", { quiet: true });
