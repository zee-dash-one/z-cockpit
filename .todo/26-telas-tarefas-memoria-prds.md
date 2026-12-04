# 26 — Gerir: Tarefas, Mudanças e PRDs na UI v2

Onda 2. **Modelo: haiku.** Dependências: 17, 18. Paraleliza com 20–25, 27, 28, 36.

## Regras desta tarefa

- Leia antes: `/data/git/z-one/z-cockpit/AGENTS.md`, `.docs/principios-ui.md`, `.docs/app-web.md` (CRUD e a linha de cada tela).
- Edite **só** os arquivos listados. Não edite `app.css`/`lib/ui.js`/`lib/forms.js`/`lib/crud.js`.
- **Não commite**, não publique, não reinicie nada.
- Termine com: o que mudou, o que foi verificado, o que falta; ou `ESCALAR: <motivo>`.

## Contexto

- `web/app/views/tarefas.js`: tabela de tarefas com filtros projeto/estado/origem guardados numa variável de módulo (`filters`), estado como chip (`STATUS_TONE`), criar/editar/aprovar por `runForm`/`doWrite` (`lib/crud.js`) e validadores de `lib/forms.js`.
- `web/app/views/memoria.js`: seletor de projeto + tabela de mudanças (chip de ambiente/tipo), registrar mudança e resumo.
- `web/app/views/prds.js`: seletor de projeto + tabela de documentos (chips de tipo e estado), criar, tornar vigente, substituir.

## Arquivos

- `web/app/views/tarefas.js`
- `web/app/views/memoria.js`
- `web/app/views/prds.js`

## Passos

1. **Tarefas**:
   - busca inteligente (`lib/smart-search.js`: `searchBox`, `filterList`, `TASK_STATUS_TERMS`; termos = código, título, projeto, estado em palavra, prioridade, origem) e filtros persistidos em `sessionStorage` com `makeViewStore("cockpit.tarefas.view", ...)` (substitui a variável de módulo; continue relendo a cada desenho), contador "N de M", `/` foca, Esc limpa;
   - estado com `flowState` (cor só em `proposta` = info e `em_andamento` = active), origem em texto;
   - por linha: **uma** ação primária "Editar"; as demais (Aprovar quando `proposta`, mudar estado) num menu `<details class="app-menu">` com `<summary>Mais</summary>` e botões; reserve no menu um item oculto `data-slot="assign"` para a tarefa 31;
   - `countBadge(propostas, "info")` no cabeçalho.
2. **Mudanças**: ambiente e tipo em texto na coluna "Onde" (ex.: "prod · deploy"); idade uma vez no cabeçalho com `status`.
3. **PRDs**: tipo em texto; estado com `flowState` (vigente = ok com ícone, substituído = texto neutro, rascunho = texto); idade uma vez.
4. Nenhum `chip(` ou `ageBadge(` sobra nos três arquivos.

## Critérios de aceite

- [ ] `grep -c "chip(\|ageBadge(" web/app/views/tarefas.js web/app/views/memoria.js web/app/views/prds.js` = 0 em cada
- [ ] `node --test test/` passa (incluindo `forms.test.js`)
- [ ] Criar, editar, aprovar tarefa usam as mesmas funções de `crud.js`/`forms.js`
- [ ] Filtros sobrevivem à atualização de 30 s e à troca de tela (sessionStorage)

## Testes

```sh
cd /data/git/z-one/z-cockpit/web/app && node --test test/
```
