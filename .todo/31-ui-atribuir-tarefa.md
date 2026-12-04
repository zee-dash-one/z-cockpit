# 31 — UI: atribuir tarefa a agente (atalho inline e modal curto)

Onda 3. **Modelo: sonnet.** Dependências: 29 (onda 2 fechada), 30 (API `assigned_to` no ar **no ambiente de teste**; na produção depende do Hil reiniciar a API).

## Regras desta tarefa

- Leia antes: `/data/git/z-one/z-cockpit/AGENTS.md`, `.docs/principios-ui.md`, `.docs/plano-ui-v2.md` (seção 4: UX e segurança), `.docs/api.md` (tarefas com `assigned_to`, feito na tarefa 30), `.docs/app-web.md` (CRUD).
- Edite **só** os arquivos listados. **Não commite**, não publique, não reinicie nada.
- Esta tarefa **não executa nada**: sem job, sem `dispatch` (isso é a tarefa 33, que depende do "sim" do Hil).
- Termine com: o que mudou, o que foi verificado, o que falta; ou `ESCALAR: <motivo>`.

## Contexto

Depois da onda 2: `views/portfolio.js` (cartões de projeto ativo e resumo do projeto com `data-slot="assign"`), `views/agentes.js` (cartões por agente com `data-slot="assign"`; detalhe com `data-slot="assigned"`), `views/tarefas.js` (menu "Mais" por linha com item `data-slot="assign"`). Escrita pela `api()` de `/cockpit/lib/cockpit-api.js` (401 → login). Formulários: `formDialog`/`runForm`/`doWrite` de `lib/crud.js`; validação espelhando a API em `lib/forms.js` (padrão: só campos do modelo, PATCH só o que mudou).

Agentes possíveis no menu: os executáveis (`claude, codex, gemini, opencode, agy`) + agentes ativos de `GET /api/agents` (sem duplicar), com "Ninguém" no fim.

## Arquivos

- criar `web/app/lib/assign-ui.js` (menu de agentes e modal) e `web/app/lib/task-templates.js` (modelos de texto de tarefa)
- criar `web/app/test/assign-ui.test.js`
- `web/app/lib/forms.js` (só acrescentar `assigned_to` ao validador/corpo de tarefa, se a tarefa 30 não tiver espelhado; e teste em `test/forms.test.js`)
- `web/app/views/portfolio.js`, `web/app/views/agentes.js`, `web/app/views/tarefas.js` (só preencher os `data-slot`)
- `web/app/app.css` (classes novas do menu/modal, se faltarem; a onda 2 já fechou)
- `.docs/app-web.md` (linha das telas: nova escrita `PATCH tasks/{id}` com `assigned_to`; seção curta "Atribuir tarefa")

## Passos

1. `task-templates.js`: lista fixa `{ id, title, body }` com "Revisar segurança (somente leitura)", "Corrigir testes falhando", "Atualizar documentação", "Triagem das tarefas abertas", "Em branco". O texto é da tarefa (dado), não de job.
2. `assign-ui.js`:
   - `agentMenu({ agents, current, onPick })`: `<details class="app-menu">` + `<summary>` "Atribuir" (ou "Atribuída a X"), botões por agente; o último escolhido primeiro (`sessionStorage` `cockpit.assign.last`); Esc fecha e devolve foco ao `summary`.
   - `assignInline(ctx, task, agents)`: ao escolher, `PATCH tasks/{id}` com `{ assigned_to }` (ou `null`), `withBusy`, erro em `z-alert`, sucesso → toast e `ctx.reload()`. Sem confirmação (não executa nada; desfaz com "Ninguém").
   - `assignDialog(ctx, { project, agent, tasks, agents })`: modal curto (`formDialog`): projeto pré-preenchido (ou seletor se vier do agente), "Tarefa existente" (select das abertas do projeto) **ou** "Nova a partir de modelo" (select de `task-templates` + título editável), agente pré-preenchido (se vier do cartão do agente). Salvar: tarefa nova = `POST tasks` com `assigned_to`; existente = `PATCH`.
3. Telas:
   - Portfólio: botão "Atribuir tarefa" no cartão ativo e no resumo do projeto → `assignDialog` com o projeto;
   - Agentes: botão "Atribuir tarefa" no cartão do agente → `assignDialog` com o agente; detalhe do agente lista as tarefas com `assigned_to=<agente>` (`GET tasks?assigned_to=`) com `agentMenu` em cada uma;
   - Tarefas: coluna "Responsável" (texto) e o item do menu "Mais" abre `agentMenu`; a busca inteligente ganha o termo do responsável.
4. Testes: ordem do menu (último usado primeiro, sem duplicar), corpo do PATCH só com `assigned_to`, "Ninguém" envia `null`, modelos de tarefa geram título/corpo esperados, texto hostil em título vira texto.

## Critérios de aceite

- [ ] `node --test test/` passa
- [ ] Nenhum `POST jobs*` nem `dispatch` no código novo (`grep -n "jobs\|dispatch" web/app/lib/assign-ui.js` vazio)
- [ ] Sem sessão, atribuir leva ao login com `?next=`
- [ ] Atribuição funciona do Portfólio, de Agentes e de Tarefas

## Testes

```sh
cd /data/git/z-one/z-cockpit/web/app && node --test test/
```
