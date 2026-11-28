import assert from "node:assert/strict";
import test from "node:test";

import {
  ask,
  clearSession,
  formatErrors,
  getMe,
  loadSession,
  rolesUpTo,
  saveSession,
} from "./api.js";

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

test("token is sent as a Bearer header only when provided", async () => {
  const body = { answer: "x", excerpts: [], cited_doc_ids: [] };
  const withToken = fakeFetch(200, body);
  await ask("http://h", payload, withToken.impl, "tok");
  assert.equal(withToken.calls[0].init.headers.authorization, "Bearer tok");
  const without = fakeFetch(200, body);
  await ask("http://h", payload, without.impl);
  assert.equal("authorization" in without.calls[0].init.headers, false);
});

test("401 -> unauthorized, 403 -> rejected", async () => {
  const a = await ask("http://h", payload, fakeFetch(401, { detail: "Authentication required." }).impl);
  assert.equal(a.kind, "unauthorized");
  const f = await ask("http://h", payload, fakeFetch(403, { detail: "Forbidden." }).impl);
  assert.deepEqual([f.kind, f.message], ["rejected", "Forbidden."]);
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

test("getMe: ok with token, demo mode, 401, network, bad body", async () => {
  const f = fakeFetch(200, { auth_required: true, principal: "alice", max_role: "staff" });
  const ok = await getMe("http://h/", "tok", f.impl);
  assert.deepEqual(ok, { kind: "ok", authRequired: true, principal: "alice", maxRole: "staff" });
  assert.equal(f.calls[0].url, "http://h/me");
  assert.equal(f.calls[0].init.headers.authorization, "Bearer tok");

  const demo = fakeFetch(200, { auth_required: false, principal: null, max_role: "admin" });
  assert.equal((await getMe("http://h", "", demo.impl)).authRequired, false);
  assert.equal("authorization" in demo.calls[0].init.headers, false);

  assert.equal((await getMe("http://h", "", fakeFetch(401, {}).impl)).kind, "unauthorized");
  assert.equal((await getMe("http://h", "", async () => { throw new TypeError("x"); })).kind, "network");
  assert.equal((await getMe("http://h", "", fakeFetch(200, { max_role: "root" }).impl)).kind, "error");
});

test("rolesUpTo limits the role list", () => {
  assert.deepEqual(rolesUpTo("guest"), ["guest"]);
  assert.deepEqual(rolesUpTo("staff"), ["guest", "staff"]);
  assert.deepEqual(rolesUpTo("admin"), ["guest", "staff", "admin"]);
  assert.deepEqual(rolesUpTo("bogus"), ["guest"]);
});

test("session save/load/clear with injectable storage; ignores junk", () => {
  const data = new Map();
  const storage = {
    getItem: (k) => data.get(k) ?? null,
    setItem: (k, v) => data.set(k, v),
    removeItem: (k) => data.delete(k),
  };
  assert.equal(loadSession(storage), null);
  saveSession({ baseUrl: "http://h", token: "t", principal: "ignored" }, storage);
  assert.deepEqual(loadSession(storage), { baseUrl: "http://h", token: "t" });
  clearSession(storage);
  assert.equal(loadSession(storage), null);
  data.set("srgd.session", "{not json");
  assert.equal(loadSession(storage), null);
});

test("formatErrors tolerates missing input", () => {
  assert.deepEqual(formatErrors(undefined), []);
});
