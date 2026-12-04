# 30 — Responsável da tarefa (`tasks.assigned_to`) na API

Onda 1 (backend; paraleliza com 17, 18, 19, 34, 37). **Modelo: sonnet.** Dependências: nenhuma.

## Regras desta tarefa

- Leia antes: `/data/git/z-one/z-cockpit/AGENTS.md` (limites de segurança), `.docs/seguranca.md` ("Autenticação e autorização", "Ação por rota"), `.docs/api.md` (tarefas e `agent/context`), `.docs/modelo-dados.md`, `.docs/plano-ui-v2.md` (seção 4, fase 3a).
- Edite **só** os arquivos listados. **Não** reinicie `z-cockpit.service` nem rode migração no banco de produção (`/opt/data/z-cockpit/cockpit.db`): testes usam banco temporário (fixtures de `tests/conftest.py`).
- **Não commite**, não publique. Nunca imprima token.
- Termine com: o que mudou, o que foi verificado, o que falta (incluindo "Hil: reiniciar z-cockpit.service para a migração rodar"); ou `ESCALAR: <motivo>`.

## Contexto

Tarefas (`tasks` em `db/schema.sql`) não têm responsável. A UI vai permitir "atribuir tarefa a um agente" (tarefa 31) **sem executar nada**: é só dado, que os agentes leem pelo `GET /api/agent/context`. Agentes executáveis: `server/jobs_core.py:AGENTS = ("claude","codex","gemini","opencode","agy")`. Identidades com token: tabela `agents` (`slug`, `revoked_at`). Migrações de coluna: lista `COLUMN_MIGRATIONS` em `server/db.py` (idempotente, `ALTER TABLE ... ADD COLUMN`). Autorização: `PATCH /api/tasks/{id}` exige `editar` no escopo (ver `server/api_tasks.py` e `server/auth/core.py`); o humano `hil` pode tudo.

Decisão (plano, seção 10, item 4): `assigned_to` é texto nulo, validado contra a **união** de `jobs_core.AGENTS` e `agents.slug` ativos; sem chave estrangeira.

## Arquivos

- `db/schema.sql` (coluna `assigned_to TEXT` em `tasks` + índice `idx_tasks_assigned` em `(assigned_to, status)`)
- `server/db.py` (entrada em `COLUMN_MIGRATIONS`; índice criado de forma idempotente)
- `server/api_tasks.py`
- `server/api_context.py`
- criar `tests/blue/test_tasks_assign_blue.py` e `tests/red/test_tasks_assign_attack.py`
- `.docs/api.md`, `.docs/modelo-dados.md`

## Passos

1. Schema e migração (idempotente; rodar `migrate` duas vezes não muda nada).
2. `api_tasks.py`:
   - `TaskCreate` e `TaskPatch` ganham `assigned_to: Optional[str]` (continua `extra="forbid"`); string vazia = `null`.
   - validação no servidor: regex de slug existente + pertencer a `AGENTS` ou a `agents.slug` com `revoked_at IS NULL`; senão 422 com mensagem "agente desconhecido".
   - `GET /api/tasks?assigned_to=<slug>` (e `assigned_to=none` para sem responsável).
   - `_task_dict` devolve `assigned_to`.
   - autorização: mudar `assigned_to` conta como `editar` (agente sem `editar` no escopo → 403; agente **não** pode se atribuir tarefa de projeto sem concessão).
   - evento em `events` com ator, ref da tarefa e "atribuída a X" / "sem responsável" (use o `_event` existente).
3. `api_context.py`: quando o pedido vem com token de agente, acrescente `"assigned_to_me": [...]` (tarefas abertas atribuídas ao slug do token, no projeto pedido e de servidor). Sem token, a chave não aparece. Cada tarefa já devolve `assigned_to`.
4. Docs: `api.md` (campos, filtro, regra de autorização, evento) e `modelo-dados.md` (coluna e índice).
5. Testes **blue**: criar com responsável, trocar, limpar, filtrar, contexto do agente mostra `assigned_to_me`, migração idempotente. Testes **red**: agente desconhecido (422), agente revogado (422), slug com `../`, espaço, NUL, 200 caracteres (422), campo extra no corpo (422), agente sem `editar` tentando atribuir (403), `X-Actor` diferente do token (403), contexto sem token não vaza `assigned_to_me`.

## Critérios de aceite

- [ ] `.venv/bin/python -m pytest -q tests` passa inteiro
- [ ] Migração idempotente comprovada em teste
- [ ] Nenhuma execução nova (nenhum job criado por esta mudança)

## Testes

```sh
cd /data/git/z-one/z-cockpit && .venv/bin/python -m pytest -q tests
```
