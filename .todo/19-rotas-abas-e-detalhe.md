# 19 — Rotas com abas e detalhe para Portfólio, Agentes e Conhecimento

Onda 1. **Modelo: haiku** (escalar para sonnet se os testes do roteador não fecharem em 2 tentativas). Dependências: nenhuma. Paraleliza com 17, 18, 30, 34, 37.

## Regras desta tarefa

- Leia antes: `/data/git/z-one/z-cockpit/AGENTS.md`, `.docs/principios-ui.md` (princípios 2 e 3), `.docs/app-web.md` ("Rotas").
- Edite **só** os arquivos listados. **Não commite**, não publique, não reinicie nada. Código em inglês.
- Termine com: o que mudou, o que foi verificado, o que falta; ou `ESCALAR: <motivo>`.

## Contexto

`web/app/lib/router.js` (puro) transforma o hash em `{ name, slug, section, notFound }`. Hoje: `#/portfolio/<slug>`, `#/memoria/<slug>`, `#/prds/<slug>` levam slug; `#/infra/<aba>[/<agente>]` leva `section` (ids em `INFRA_SECTION_IDS` de `lib/pulse.js`, aliases `servicos`/`docker` → `host`) e, na aba quotas, `slug` = agente. `sameRoute` considera a aba do Infra como outra página. `app.js` carrega a view, cria o agendador e põe o foco no título ao trocar de rota/aba.

Novas rotas decididas no plano (`.docs/plano-ui-v2.md`, seção 10, item 2):

| Hash | name | section | slug |
| --- | --- | --- | --- |
| `#/portfolio/<slug>` | portfolio | null | slug |
| `#/portfolio/<slug>/<aba>` (aba ∈ `tarefas, saude, bancos, memoria, prds`) | portfolio | aba | slug |
| `#/agentes/<aba>` (aba ∈ `fila, execucoes, propostas, acessos`) | agentes | aba | null |
| `#/agentes/agente/<agente>` | agentes | `agente` | agente (mesma regex de slug) |
| `#/conhecimento/<aba>` (aba ∈ `incidentes, eventos`) | conhecimento | aba | null |

Aba inválida → `section: null` (a view mostra o dashboard). Rotas antigas continuam iguais (`#/infra-quotas`, `#/memoria/<slug>`, `#/prds/<slug>`, `#/infra/quotas/<agente>`).

## Arquivos

- criar `web/app/lib/sections.js` (mapa `SECTIONS = { infra: INFRA_SECTION_IDS, portfolio: [...], agentes: [...], conhecimento: [...] }` e `SECTION_ALIASES`; importa os do Infra de `./pulse.js`)
- editar `web/app/lib/router.js`
- editar `web/app/test/router.test.js`
- editar `web/app/app.js` **só se** o foco no título/recarga ao trocar de aba depender de `name === "infra"` (generalizar para "qualquer mudança de `section` ou `slug`")

## Passos

1. Crie `sections.js` com as listas da tabela e `sectionFor(name, raw)` (normaliza minúsculas, aplica alias, devolve id ou `null`).
2. Em `router.js`, use `sectionFor` para `infra`, `agentes`, `conhecimento` (section no 1º segmento) e para `portfolio` (slug no 1º, section no 2º). Para `agentes`, se o 1º segmento for `agente`, o 2º é o slug (validado pela regex `SLUG` existente). `sameRoute` passa a comparar `name`, `slug` e `section` para todas as telas.
3. Se `app.js` tiver casos especiais de Infra para foco/recarga, generalize (qualquer `section`/`slug` diferente = página nova; foco no `<h1>`/título da view).
4. Testes: cada linha da tabela, abas inválidas, slug inválido (`..`, espaço, `%00`), escapes malformados, aliases antigos do Infra, `sameRoute` para portfolio com e sem aba.

## Critérios de aceite

- [ ] `node --test test/` passa inteiro (router antigo e novo)
- [ ] Nenhuma view editada
- [ ] Rotas antigas intactas (testes existentes não mudam de expectativa)

## Testes

```sh
cd /data/git/z-one/z-cockpit/web/app && node --test test/
```
