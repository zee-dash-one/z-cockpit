import { test } from "node:test";
import assert from "node:assert/strict";
import { parseHash, hashFor, sameRoute } from "../lib/router.js";

test("empty hash and bare # go to Hoje", () => {
  assert.deepEqual(parseHash(""), { name: "hoje", slug: null, section: null, notFound: false });
  assert.deepEqual(parseHash("#"), { name: "hoje", slug: null, section: null, notFound: false });
  assert.deepEqual(parseHash("#/"), { name: "hoje", slug: null, section: null, notFound: false });
});

test("each screen parses", () => {
  for (const n of ["hoje", "portfolio", "agentes", "infra", "conhecimento", "config", "tarefas", "memoria", "prds", "bancos", "acessos"]) {
    assert.equal(parseHash(`#/${n}`).name, n);
    assert.equal(parseHash(`#/${n}`).notFound, false);
  }
});

test("portfolio with a slug", () => {
  assert.equal(parseHash("#/portfolio/z-cockpit").slug, "z-cockpit");
  assert.equal(parseHash("#/portfolio/dev-tycoon-life/").slug, "dev-tycoon-life");
  assert.equal(parseHash("#/portfolio/a%2Eb").slug, "a.b");
});

test("bad slugs are dropped, not trusted", () => {
  assert.equal(parseHash("#/portfolio/..%2Fetc").slug, null);
  assert.equal(parseHash("#/portfolio/%E0%A4%A").slug, null);
  assert.equal(parseHash("#/portfolio/<img>").slug, null);
  assert.equal(parseHash("#/portfolio/" + "a".repeat(80)).slug, null);
});

test("a slug on other screens is ignored", () => {
  assert.equal(parseHash("#/agentes/x").slug, null);
});

test("unknown screens fall back to Hoje and say so", () => {
  assert.deepEqual(parseHash("#/nada"), { name: "hoje", slug: null, section: null, notFound: true });
});

test("case and query are tolerated", () => {
  assert.equal(parseHash("#/INFRA").name, "infra");
  assert.equal(parseHash("#/infra?x=1").name, "infra");
});

test("hashFor and sameRoute", () => {
  assert.equal(hashFor("portfolio", "z cockpit"), "#/portfolio/z%20cockpit");
  assert.equal(hashFor("hoje"), "#/hoje");
  assert.equal(sameRoute(parseHash("#/portfolio/a"), parseHash("#/portfolio/a")), true);
  assert.equal(sameRoute(parseHash("#/portfolio/a"), parseHash("#/portfolio/b")), false);
  assert.equal(sameRoute(parseHash("#/infra"), parseHash("#/hoje")), false);
});

test("memoria and prds take a project slug, tarefas does not", () => {
  assert.equal(parseHash("#/memoria/z-cockpit").slug, "z-cockpit");
  assert.equal(parseHash("#/prds/z-cockpit").slug, "z-cockpit");
  assert.equal(parseHash("#/tarefas/z-cockpit").slug, null);
  assert.equal(parseHash("#/prds/..%2Fx").slug, null);
});

test("Infra & Quotas: tabs, aliases, invalid tab falls back to the dashboard", () => {
  assert.equal(parseHash("#/infra/quotas").section, "quotas");
  assert.equal(parseHash("#/infra/REDE").section, "rede");
  assert.equal(parseHash("#/infra").section, null);
  assert.equal(parseHash("#/infra/<img>").section, null);
  assert.equal(parseHash("#/infra/%E0%A4%A").section, null);
  assert.equal(parseHash("#/infra/nao-existe").section, null);
  assert.equal(parseHash("#/infra/nao-existe").name, "infra");
  assert.equal(parseHash("#/infra-quotas").name, "infra");
  assert.equal(parseHash("#/infra-quotas/certificados").section, "certificados");
  assert.equal(parseHash("#/infra/servicos").section, "host");
  assert.equal(parseHash("#/infra/docker").section, "host");
  assert.equal(parseHash("#/hoje/rede").section, null);
  for (const id of ["rede", "quotas", "backup", "bancos", "certificados", "host", "coletores"]) assert.equal(parseHash(`#/infra/${id}`).section, id);
});

test("another tab is another page: it reloads, it does not just scroll", () => {
  assert.equal(sameRoute(parseHash("#/infra"), parseHash("#/infra/rede")), false);
  assert.equal(sameRoute(parseHash("#/infra/rede"), parseHash("#/infra/quotas")), false);
  assert.equal(sameRoute(parseHash("#/infra/rede"), parseHash("#/infra/rede")), true);
  assert.equal(sameRoute(parseHash("#/infra"), parseHash("#/infra")), true);
});

test("infra/quotas/<agent> is the agent detail route (agent in slug); bad agents fall back to the list", () => {
  const r = parseHash("#/infra/quotas/Claude");
  assert.equal(r.section, "quotas"); assert.equal(r.slug, "claude");
  assert.equal(parseHash("#/infra/quotas").slug, null);
  assert.equal(parseHash("#/infra/quotas/<img>").slug, null);
  assert.equal(parseHash("#/infra/quotas/%E0%A4%A").slug, null);
  assert.equal(parseHash("#/infra/rede/claude").slug, null);
  assert.equal(sameRoute(parseHash("#/infra/quotas"), parseHash("#/infra/quotas/claude")), false);
  assert.equal(sameRoute(parseHash("#/infra/quotas/claude"), parseHash("#/infra/quotas/claude")), true);
});
