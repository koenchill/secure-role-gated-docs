import { ROLES, ask } from "./api.js";

const $ = (id) => document.getElementById(id);
const form = $("ask-form");
const out = $("result");

const PRESETS = ["holiday", "ssn", "payroll", "ignore previous instructions", ""];

for (const role of ROLES) $("role").add(new Option(role, role));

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

// All dynamic text goes through textContent (never innerHTML).
function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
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
    case "invalid":
      status.textContent = "Invalid request";
      {
        const list = el("ul");
        list.append(...r.errors.map((m) => el("li", m)));
        out.append(list);
      }
      break;
    default:
      status.textContent = r.message;
  }
  if (r.requestId) out.append(el("p", `Request ID: ${r.requestId}`, "meta"));
}

form.addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const button = form.querySelector("button[type=submit]");
  button.disabled = true;
  try {
    render(
      await ask(
        $("base-url").value,
        {
          user_id: $("user-id").value,
          role: $("role").value,
          question: $("question").value,
        },
        undefined,
        $("token").value.trim(),
      ),
    );
  } finally {
    button.disabled = false;
  }
});
