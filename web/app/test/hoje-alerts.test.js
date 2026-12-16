import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";
import { installFakeDom } from "./fake-dom.js";
import { dedupeTodayWarnings, warningsBlock } from "../views/hoje.js";

beforeEach(() => installFakeDom());

test("dedupeTodayWarnings: drops database warning already present in database_alerts", () => {
  const today = {
    active: [{ slug: "a" }],
    warnings: [
      "Ativos sem próxima ação: a",
      "Banco crítico em vermelho: anima (CUBU)",
    ],
    database_alerts: [
      { id: "anima", label: "anima", reason: "CUBU" },
    ],
    secret_alerts: [],
  };
  assert.deepEqual(dedupeTodayWarnings(today), ["Ativos sem próxima ação: a"]);
});

test("warningsBlock: shows critical DB alert once (fail) instead of twice (warn + fail)", () => {
  const r = {
    today: {
      ok: true,
      data: {
        active: [{ slug: "a" }],
        warnings: ["Banco crítico em vermelho: anima (CUBU)"],
        database_alerts: [{ id: "anima", label: "anima", reason: "CUBU" }],
        secret_alerts: [],
      },
    },
  };
  const node = warningsBlock(r);
  assert.equal(node.children.length, 1);
  assert.equal(node.children[0].getAttribute("data-tone"), "fail");
  assert.match(node.textContent, /Banco crítico/);
  assert.match(node.textContent, /anima: CUBU/);
});

test("dedupeTodayWarnings: avoids duplicating active limit warning when > 9 active projects", () => {
  const today = {
    active: Array.from({ length: 10 }, (_, i) => ({ slug: `p${i}` })),
    warnings: [
      "10 projetos ativos (limite recomendado: 9). Aviso, não bloqueio.",
      "Ativos sem próxima ação: p9",
    ],
    database_alerts: [],
    secret_alerts: [],
  };
  assert.deepEqual(dedupeTodayWarnings(today), ["Ativos sem próxima ação: p9"]);
});
