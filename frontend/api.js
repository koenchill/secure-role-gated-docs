// Thin API client. Pure logic (no DOM) so it can be tested with `node --test`.

export const ROLES = ["guest", "staff", "admin"];

/**
 * POST /ask and normalize every documented outcome into one shape:
 * { kind: "ok" | "empty" | "rejected" | "invalid" | "unavailable" | "network" | "error", ... }
 */
export async function ask(baseUrl, payload, fetchImpl = globalThis.fetch, token = "") {
  const headers = { "content-type": "application/json" };
  if (token) headers.authorization = `Bearer ${token}`;
  let res;
  try {
    res = await fetchImpl(`${baseUrl.replace(/\/+$/, "")}/ask`, {
      method: "POST",
      headers,
      body: JSON.stringify(payload),
    });
  } catch {
    return {
      kind: "network",
      message: "Could not reach the API. Is it running, and is this page's origin in CORS_ORIGINS?",
    };
  }

  const requestId = res.headers.get("X-Request-ID");
  let body = null;
  try {
    body = await res.json();
  } catch {
    // non-JSON body; handled by status below
  }

  if (res.status === 200 && body && Array.isArray(body.excerpts)) {
    return {
      kind: body.cited_doc_ids.length ? "ok" : "empty",
      requestId,
      answer: body.answer,
      excerpts: body.excerpts,
      citedDocIds: body.cited_doc_ids,
    };
  }
  if (res.status === 401) {
    return { kind: "unauthorized", requestId, message: "Authentication required: set a valid token." };
  }
  if ([400, 403, 413].includes(res.status)) {
    return { kind: "rejected", requestId, message: body?.detail ?? "Request cannot be processed." };
  }
  if (res.status === 422) {
    return { kind: "invalid", requestId, errors: formatErrors(body?.errors) };
  }
  if (res.status === 503) {
    return { kind: "unavailable", requestId, message: body?.detail ?? "Service unavailable." };
  }
  return { kind: "error", requestId, status: res.status, message: "Unexpected response from the API." };
}

/** [{field, type}] -> ["field: type"] */
export function formatErrors(errors) {
  return (errors ?? []).map((e) => `${e.field}: ${e.type}`);
}
