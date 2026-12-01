# 01 — Fundação: schema, API e Hoje

**Objetivo:** ter a fatia que já dá valor diário, sem coletores.

## Escopo

- `db/schema.sql` aplicado e `server/db.py` com WAL, `busy_timeout` e migração idempotente
- `server/app.py` com `/api/health`, `/api/today`, `/api/projects`, `PATCH /api/projects/{slug}`
- SPA (Vite + Svelte) com tokens de cor do portal
- Rotas **Hoje** e **Portfólio**, com edição inline de `next_action`, `stage`, `is_active`
- Seed manual dos projetos atuais (um por pasta em `/data/git/z-one`)

## Fora

- coletores, RAG automático, jobs

## Verificação

- [ ] `sqlite3 cockpit.db < db/schema.sql` roda duas vezes sem erro
- [ ] editar próxima ação na tela persiste e aparece no `GET /api/projects`
- [ ] `is_active` avisa acima de 3, mas não bloqueia
- [ ] Hoje carrega com dados reais e sem coletor
