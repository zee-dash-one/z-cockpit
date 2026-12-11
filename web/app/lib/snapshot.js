// Offline fallback for the Hoje screen: the API is down, nginx still serves /cockpit/snapshot.json.
// Pure helpers (no DOM); the file is written by z-cockpit-collect.timer (server/snapshot.py).
import { ageSince, agoText } from "./format.js";

export const SNAPSHOT_URL = "/cockpit/snapshot.json";

/** Validates the snapshot contract { sampled_at, today } and returns it (falls back to today.sampled_at). */
export function readSnapshot(json) {
  if (!json || typeof json !== "object" || !json.today || typeof json.today !== "object") {
    throw new Error("snapshot inválido");
  }
  const at = typeof json.sampled_at === "string" && json.sampled_at !== ""
    ? json.sampled_at
    : (typeof json.today.sampled_at === "string" ? json.today.sampled_at : null);
  return { sampled_at: at, today: json.today };
}

/** Age in seconds of the snapshot itself, or null when the timestamp cannot be read. */
export function snapshotAgeS(payload, now = Date.now()) {
  if (!payload || !payload.sampled_at) return null;
  return ageSince(payload.sampled_at, now);
}

/** "há 12 min" for the badge; "horário ilegível" when the snapshot has no readable time. */
export function snapshotAgeText(payload, now = Date.now()) {
  if (!payload || !payload.sampled_at) return "horário ilegível";
  return agoText(payload.sampled_at, now);
}

/** Fetches the static snapshot (same origin). Throws on network error, non-2xx or bad shape. */
export async function loadSnapshot(fetchImpl = globalThis.fetch, url = SNAPSHOT_URL) {
  const res = await fetchImpl(url, { cache: "no-store" });
  if (!res || !res.ok) throw new Error(`snapshot indisponível${res && res.status ? ` (${res.status})` : ""}`);
  return readSnapshot(await res.json());
}

/**
 * When the `today` block failed but `snapshot.json` loads, the block is filled from the snapshot
 * and a `snapshot` block carries its age. Any other failure is left untouched: no invented data.
 */
export async function fillTodayFromSnapshot(blocks, loader = loadSnapshot) {
  if (!blocks || !blocks.today || blocks.today.ok) return blocks;
  try {
    const snap = await loader();
    return {
      ...blocks,
      today: { ok: true, data: snap.today, error: null },
      snapshot: { ok: true, data: snap, error: null },
    };
  } catch (_) {
    return blocks;
  }
}
