# 18 — Busca inteligente genérica (`lib/smart-search.js`)

Onda 1. **Modelo: sonnet.** Dependências: nenhuma. Paraleliza com 17, 19, 30, 34, 37.

## Regras desta tarefa

- Leia antes: `/data/git/z-one/z-cockpit/AGENTS.md`, `.docs/principios-ui.md` (princípio 7) e `.docs/app-web.md` ("Busca e filtros da lista").
- Edite **só** os arquivos listados. **Não commite**, não publique, não reinicie nada. Código em inglês.
- Termine com: o que mudou, o que foi verificado, o que falta; ou `ESCALAR: <motivo>`.

## Contexto

`web/app/lib/quota-search.js` tem a busca da aba Quotas: normalização (minúsculas sem acento, `normalizeMap` guardando posições para o realce), `editDistance` (1 erro em termos de 4+ letras, inclui troca de vizinhas), aliases (`AGENT_ALIASES`, `WINDOW_TERMS`, `METRIC_TERMS`, `STATE_TERMS`), `filterGroups`, `highlightRanges`/`highlightParts`. `lib/quota-ui.js` tem o atalho `/` (`installShortcut`, fixo no id `quota-search`), Esc limpa, contador "N de M" e estado em `sessionStorage` (`loadView`/`saveView` de `lib/quota-view.js`). Outras telas (Tarefas, Portfólio, Conhecimento, Agentes) vão precisar do mesmo comportamento na onda 2.

## Arquivos

- criar `web/app/lib/smart-search.js`
- criar `web/app/test/smart-search.test.js`
- editar `web/app/lib/quota-search.js` (passa a importar o núcleo de `smart-search.js` e reexportar os mesmos nomes; a API pública não muda)

Não edite `quota-ui.js` (é da tarefa 17 nesta onda).

## Passos

1. `smart-search.js` (puro, sem DOM exceto `searchBox` e `installSlashShortcut`):
   - mova para cá `normalizeMap`, `normalize`, `editDistance`, `tokenMatchesTerm`, `queryTokens`, `highlightRanges`, `highlightParts` (copie a implementação e os testes de comportamento).
   - `matchItem(item, query, termsOf)`: `termsOf(item)` devolve a lista de termos (texto e aliases) do item; todos os tokens da busca precisam casar com algum termo (E entre tokens, substring ou 1 erro).
   - `filterList(items, query, termsOf)` → itens que casam (ordem preservada).
   - `makeViewStore(key, defaults)` → `{ load(store), save(store, view) }`, tolerante a `sessionStorage` indisponível e a JSON inválido (volta aos padrões).
   - `installSlashShortcut(getInput)`: um único listener de `keydown` no documento (instalado uma vez), que ignora `/` quando o foco está em `INPUT|TEXTAREA|SELECT` ou com modificador, e foca/seleciona o campo devolvido por `getInput()` (a view atual registra qual é; se nenhum, não faz nada).
   - `searchBox({ id, value, placeholder, onInput, describedBy })` → `<input type="search">` com Esc limpando (`stopPropagation`), `aria-keyshortcuts="/"`, `autocomplete=off`, `spellcheck=false`.
   - aliases comuns exportados: `STATE_TERMS` (ok/em dia/normal; alerta/atenção/aviso; perigo/crítico/falha; desatualizado/stale; sem dado), `AGENT_ALIASES` e `AGENT_PROVIDER` (mova de `quota-search.js`; acrescente em `opencode`: `zen`, `opencode zen`, `opencode go`, `free`, `gratis`), `TASK_STATUS_TERMS` (proposta; aberta; em andamento/andamento/doing; feita/concluida/done; descartada).
2. `quota-search.js`: importe e reexporte o que mudou de lugar; mantenha `WINDOW_TERMS`, `METRIC_TERMS`, `itemTerms`, `filterGroups` aqui (são da Quotas). Todos os testes atuais de quotas continuam passando sem alteração.
3. Testes em `test/smart-search.test.js`: normalização com acento, typo de 1 letra só em termos de 4+, troca de vizinhas, E entre tokens, realce com acento (posições corretas), `makeViewStore` com storage que lança erro e com JSON quebrado, `installSlashShortcut` não rouba `/` de um `<input>` (DOM falso de `test/fake-dom.js`), alias `zen` → opencode.

## Critérios de aceite

- [ ] `node --test test/` passa inteiro
- [ ] `quota-search.js` mantém a mesma API pública (nenhum import quebrado)
- [ ] `smart-search.js` não depende de nada da Quotas

## Testes

```sh
cd /data/git/z-one/z-cockpit/web/app && node --test test/
```
