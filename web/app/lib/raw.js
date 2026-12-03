// Raw POST for the one call whose error body matters: job approve answers 428 with { confirm_token },
// which the shared api() client folds into a message. Same rules as cockpit-api.js: cookie, 401 -> login.
import { loginUrl, ApiError } from "/cockpit/lib/cockpit-api.js";

export async function rawPost(path, body) {
  const opts = { method: "POST", credentials: "same-origin", headers: { Accept: "application/json" } };
  if (body !== undefined) { opts.headers["Content-Type"] = "application/json"; opts.body = JSON.stringify(body); }
  const res = await fetch("/cockpit/api/" + String(path).replace(/^\/+/, ""), opts);
  let data = null;
  try { data = await res.json(); } catch (_) { /* empty body */ }
  if (res.status === 401) location.assign(loginUrl());
  return { status: res.status, ok: res.ok, data, error: res.ok ? null : new ApiError(res.status, data && data.detail !== undefined ? data.detail : res.statusText) };
}
