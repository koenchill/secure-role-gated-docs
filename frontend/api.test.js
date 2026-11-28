import assert from "node:assert/strict";
import test from "node:test";

import { ask, formatErrors } from "./api.js";

const payload = { user_id: "u", role: "guest", question: "holiday" };

function fakeFetch(status, body, headers = { "X-Request-ID": "rid123" }) {
  const calls = [];
  const impl = async (url, init) => {
    calls.push({ url, init });
    return {
      status,
      headers: { get: (k) => headers[k] ?? null },
      json: async () => {
        if (body === undefined) throw new Error("not json");
        return body;
      },
    };
  };
  return { impl, calls };
}

test("200 with matches -> ok, sends JSON to /ask without double slash", async () => {
  const f = fakeFetch(200, {
    answer: "Found 1 matching document(s).",
    excerpts: [{ doc_id: "doc-001", title: "Holiday Schedule", excerpt: "x" }],
    cited_doc_ids: ["doc-001"],
  });
  const r = await ask("http://h:8000/", payload, f.impl);
  assert.equal(r.kind, "ok");
  assert.deepEqual(r.citedDocIds, ["doc-001"]);
  assert.equal(r.requestId, "rid123");
  assert.equal(f.calls[0].url, "http://h:8000/ask");
  assert.equal(f.calls[0].init.method, "POST");
  assert.deepEqual(JSON.parse(f.calls[0].init.body), payload);
});

test("200 with no matches -> empty", async () => {
  const f = fakeFetch(200, { answer: "No matching documents found.", excerpts: [], cited_doc_ids: [] });
  const r = await ask("http://h", payload, f.impl);
  assert.equal(r.kind, "empty");
  assert.equal(r.answer, "No matching documents found.");
});

test("400 -> rejected with generic message", async () => {
  const r = await ask("http://h", payload, fakeFetch(400, { detail: "Request cannot be processed." }).impl);
  assert.deepEqual([r.kind, r.message], ["rejected", "Request cannot be processed."]);
});

test("413 -> rejected", async () => {
  const r = await ask("http://h", payload, fakeFetch(413, { detail: "Request too large." }).impl);
  assert.deepEqual([r.kind, r.message], ["rejected", "Request too large."]);
});

test("422 -> invalid with formatted field errors", async () => {
  const body = { detail: "Invalid request.", errors: [{ field: "role", type: "enum" }] };
  const r = await ask("http://h", payload, fakeFetch(422, body).impl);
  assert.deepEqual([r.kind, r.errors], ["invalid", ["role: enum"]]);
});

test("503 -> unavailable", async () => {
  const r = await ask("http://h", payload, fakeFetch(503, { detail: "Service temporarily unavailable." }).impl);
  assert.equal(r.kind, "unavailable");
});

test("unexpected status and non-JSON body -> error", async () => {
  const r = await ask("http://h", payload, fakeFetch(500, undefined).impl);
  assert.deepEqual([r.kind, r.status], ["error", 500]);
});

test("fetch rejection -> network", async () => {
  const r = await ask("http://h", payload, async () => {
    throw new TypeError("Failed to fetch");
  });
  assert.equal(r.kind, "network");
});

test("formatErrors tolerates missing input", () => {
  assert.deepEqual(formatErrors(undefined), []);
});
