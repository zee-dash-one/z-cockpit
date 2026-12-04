import { test } from "node:test";
import assert from "node:assert/strict";
import { register } from "node:module";
import { installFakeDom } from "./fake-dom.js";

// the app imports the API client by its published URL
register(`data:text/javascript,export function resolve(s, c, n) { return s === "/cockpit/lib/cockpit-api.js" ? { url: ${JSON.stringify(new URL("../../lib/cockpit-api.js", import.meta.url).href)}, shortCircuit: true, format: "module" } : n(s, c); }`);
installFakeDom();
const { rowsPath, summaryPairs, dataGrid } = await import("../lib/db-view.js");

const all = (n, tag, out = []) => { if (n.tagName === tag) out.push(n); for (const c of n.childNodes || []) all(c, tag, out); return out; };

test("rowsPath sends filter, sort and page to the server", () => {
  assert.equal(rowsPath(3, "a b", { q: "x&y", sort: "id", dir: "desc", offset: 50 }), "databases/3/tables/a%20b?limit=50&offset=50&q=x%26y&sort=id&dir=desc");
});

test("summary leaves out what was not measured", () => {
  const keys = summaryPairs({ engine: "sqlite", scope: "local", reason: "ok", stats: null }).map(([k]) => k);
  assert.deepEqual(keys, ["Situação", "Projeto", "Motor"]);
});

test("grid: header per column, masked columns are not sortable, sorted column is announced", () => {
  const grid = dataGrid({ table: "t", columns: ["id", "password_hash"], masked: ["password_hash"], rows: [{ id: 1, password_hash: "••••" }], offset: 0 },
    { sort: "id", dir: "desc", onSort() {}, onRow() {} });
  const th = all(grid, "TH");
  assert.equal(th.length, 3);
  assert.equal(th[1].getAttribute("aria-sort"), "descending");
  assert.equal(all(th[2], "BUTTON").length, 0);
});
