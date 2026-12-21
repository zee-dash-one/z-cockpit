import { test } from "node:test";
import assert from "node:assert/strict";
import { parseHash, hashFor, sameRoute } from "../lib/router.js";

test("empty hash and bare # go to Hoje", () => {
  assert.deepEqual(parseHash(""), { name: "hoje", slug: null, section: null, notFound: false });
  assert.deepEqual(parseHash("#"), { name: "hoje", slug: null, section: null, notFound: false });
  assert.deepEqual(parseHash("#/"), { name: "hoje", slug: null, section: null, notFound: false });
});

test("each screen parses", () => {
  for (const n of ["hoje", "portfolio", "agentes", "infra", "conhecimento", "config", "tarefas", "memoria", "prds", "bancos", "acessos", "rotinas", "notificacoes"]) {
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

test("portfolio: slug, then tab (valid tabs only)", () => {
  assert.deepEqual(parseHash("#/portfolio/z-cockpit"), { name: "portfolio", slug: "z-cockpit", section: null, notFound: false });
  for (const t of ["tarefas", "saude", "bancos", "memoria", "prds"]) {
    assert.deepEqual(parseHash(`#/portfolio/z-cockpit/${t}`), { name: "portfolio", slug: "z-cockpit", section: t, notFound: false });
  }
  assert.equal(parseHash("#/portfolio/z-cockpit/TAREFAS").section, "tarefas");
  assert.equal(parseHash("#/portfolio/z-cockpit/nao-existe").section, null);
  assert.equal(parseHash("#/portfolio/z-cockpit/nao-existe").slug, "z-cockpit");
  assert.equal(parseHash("#/portfolio/z-cockpit/%E0%A4%A").section, null);
  assert.equal(parseHash("#/portfolio/z-cockpit/saude/extra").section, "saude");
  assert.equal(parseHash("#/portfolio/..%2Fx/saude").section, null);
  assert.equal(parseHash("#/portfolio/..%2Fx/saude").slug, null);
  assert.equal(parseHash("#/portfolio/%00/tarefas").slug, null);
  assert.equal(parseHash("#/portfolio/a%20b/tarefas").slug, null);
  assert.equal(parseHash("#/portfolio/saude").section, null);
});

test("portfolio: sameRoute with and without tab", () => {
  assert.equal(sameRoute(parseHash("#/portfolio/a"), parseHash("#/portfolio/a/saude")), false);
  assert.equal(sameRoute(parseHash("#/portfolio/a/saude"), parseHash("#/portfolio/a/tarefas")), false);
  assert.equal(sameRoute(parseHash("#/portfolio/a/saude"), parseHash("#/portfolio/a/saude")), true);
  assert.equal(sameRoute(parseHash("#/portfolio/a/saude"), parseHash("#/portfolio/b/saude")), false);
});

test("agentes: tabs and agent detail", () => {
  for (const t of ["fila", "execucoes", "propostas", "acessos"]) {
    assert.deepEqual(parseHash(`#/agentes/${t}`), { name: "agentes", slug: null, section: t, notFound: false });
  }
  assert.equal(parseHash("#/agentes").section, null);
  assert.equal(parseHash("#/agentes/nao-existe").section, null);
  assert.equal(parseHash("#/agentes/%E0%A4%A").section, null);
  assert.deepEqual(parseHash("#/agentes/agente/claude"), { name: "agentes", slug: "claude", section: "agente", notFound: false });
  assert.equal(parseHash("#/agentes/agente/..%2Fx").section, null);
  assert.equal(parseHash("#/agentes/agente/..%2Fx").slug, null);
  assert.equal(parseHash("#/agentes/agente/a%20b").slug, null);
  assert.equal(parseHash("#/agentes/agente/%00").slug, null);
  assert.equal(parseHash("#/agentes/agente").section, null);
  assert.equal(sameRoute(parseHash("#/agentes/fila"), parseHash("#/agentes/agente/claude")), false);
  assert.equal(sameRoute(parseHash("#/agentes/agente/claude"), parseHash("#/agentes/agente/codex")), false);
  assert.equal(sameRoute(parseHash("#/agentes/agente/claude"), parseHash("#/agentes/agente/claude")), true);
});

test("conhecimento: tabs (incidentes, eventos)", () => {
  assert.equal(parseHash("#/conhecimento/incidentes").section, "incidentes");
  assert.equal(parseHash("#/conhecimento/EVENTOS").section, "eventos");
  assert.equal(parseHash("#/conhecimento/outra").section, null);
  assert.equal(parseHash("#/conhecimento/outra").name, "conhecimento");
  assert.equal(parseHash("#/conhecimento").section, null);
  assert.equal(sameRoute(parseHash("#/conhecimento/incidentes"), parseHash("#/conhecimento/eventos")), false);
});

test("sections do not leak across screens", () => {
  assert.equal(parseHash("#/portfolio/fila").section, null);
  assert.equal(parseHash("#/conhecimento/fila").section, null);
  assert.equal(parseHash("#/agentes/rede").section, null);
  assert.equal(parseHash("#/agentes/servicos").section, null);
  assert.equal(parseHash("#/infra/fila").section, null);
});

test("Infra aliases still work through sectionFor", () => {
  assert.equal(parseHash("#/infra/Docker").section, "host");
  assert.equal(parseHash("#/infra-quotas/servicos").section, "host");
});

test("rotinas: lista, pipe e rotina por id (id inválido é descartado)", () => {
  assert.deepEqual(parseHash("#/rotinas"), { name: "rotinas", slug: null, section: null, notFound: false });
  assert.deepEqual(parseHash("#/rotinas/pipe"), { name: "rotinas", slug: null, section: "pipe", notFound: false });
  assert.equal(parseHash("#/rotinas/PIPE").section, "pipe");
  assert.equal(parseHash("#/rotinas/12").slug, "12");
  assert.equal(parseHash("#/rotinas/12").section, null);
  assert.equal(parseHash("#/rotinas/abc").slug, null);
  assert.equal(parseHash("#/rotinas/1%2F2").slug, null);
  assert.equal(parseHash("#/rotinas/1234567890").slug, null);
});

test("notificacoes: abas e query do link das mensagens", () => {
  assert.deepEqual(parseHash("#/notificacoes"), { name: "notificacoes", slug: null, section: null, notFound: false });
  assert.equal(parseHash("#/notificacoes/canais").section, "canais");
  assert.equal(parseHash("#/notificacoes/REGRAS").section, "regras");
  assert.equal(parseHash("#/notificacoes/catalogo").section, "catalogo");
  assert.equal(parseHash("#/notificacoes/xyz").section, null);
  assert.deepEqual(parseHash("#/notificacoes?alerta=12"), { name: "notificacoes", slug: null, section: null, notFound: false });
});

test("conhecimento: a node id and the query travel in the route (deep link)", () => {
  const r = parseHash("#/conhecimento/cockpit.api.alertas?secao=n%C3%ADveis&projeto=z-vault&inteiro=1");
  assert.equal(r.slug, "cockpit.api.alertas");
  assert.equal(r.section, null);
  assert.deepEqual(r.params, { projeto: "z-vault", secao: "níveis", caminho: null, inteiro: "1" });
  assert.equal(parseHash("#/conhecimento/Cockpit.Api").slug, "cockpit.api");
  assert.equal(parseHash("#/conhecimento/incidentes").slug, null); // a tab, not a node
  assert.equal(parseHash("#/conhecimento?caminho=.docs/api.md").params.caminho, ".docs/api.md");
  for (const bad of ["..%2Fx", "a..b", "a.", "-a", "a b", "%E0%A4%A", "<x>", "a".repeat(81)]) assert.equal(parseHash(`#/conhecimento/${bad}`).slug, null, bad);
  for (const bad of ["../x.md", "/etc/x.md", ".docs/../x.md", ".docs//x.md", "x.txt", ".docs/a%5Cb.md"]) assert.equal(parseHash(`#/conhecimento?caminho=${bad}`).params.caminho, null, bad);
  assert.equal(parseHash("#/conhecimento?secao=%3Cscript%3E").params.secao, null);
  assert.equal(parseHash("#/hoje?secao=x").params, undefined);
});

test("conhecimento: another node, section or project is another page", () => {
  const a = parseHash("#/conhecimento/a.b?secao=x");
  assert.equal(sameRoute(a, parseHash("#/conhecimento/a.b?secao=x")), true);
  assert.equal(sameRoute(a, parseHash("#/conhecimento/a.b?secao=y")), false);
  assert.equal(sameRoute(a, parseHash("#/conhecimento/a.c?secao=x")), false);
  assert.equal(sameRoute(parseHash("#/conhecimento"), parseHash("#/conhecimento?projeto=z-vault")), false);
});

test("tarefas?q= carries a validated search; anything odd is dropped", () => {
  assert.deepEqual(parseHash("#/tarefas?q=devotio%2305").params, { q: "devotio#05" });
  assert.deepEqual(parseHash("#/tarefas/complexas?q=servidor%23S-02").params, { q: "servidor#S-02" });
  assert.equal(parseHash("#/tarefas?q=%3Cscript%3E").params, undefined);
  assert.equal(parseHash("#/tarefas").params, undefined);
});

test("script do catálogo abre com o caminho do link da rotina", () => {
  const route = parseHash("#/scripts?q=%2Fopt%2Fz-cockpit%2Fbin%2Fcoleta-noticias.sh");
  assert.equal(route.name, "scripts");
  assert.deepEqual(route.params, { q: "/opt/z-cockpit/bin/coleta-noticias.sh" });
});
