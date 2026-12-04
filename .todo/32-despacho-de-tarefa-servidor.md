# 32 — Despacho de tarefa para execução (servidor) — SÓ COM O "SIM" DO HIL

Onda 3b. **Modelo: opus.** Dependências: 30, 31 e **decisão explícita do Hil** (ver abaixo). A orquestradora **não inicia** esta tarefa sem uma mensagem do próprio Hil aprovando.

## Por que precisa do Hil

O `AGENTS.md` diz: "A UI só cria job escolhendo o id de um modelo fixo do servidor". Esta tarefa amplia isso: a UI passa a escolher **id de tarefa + agente + tier** (listas fechadas) e o servidor monta o prompt e o diretório de trabalho. Continua sem texto vindo do cliente e com aprovação obrigatória, mas é mudança de regra não negociável. O texto novo do `AGENTS.md` é do Hil (proposta no fim).

## Regras desta tarefa

- Leia antes: `/data/git/z-one/z-cockpit/AGENTS.md`, `.docs/seguranca.md` ("Aprovação e execução", "Jobs e runner"), `.docs/api.md` (jobs), `server/jobs_core.py`, `server/job_templates.py`, `server/api_jobs.py`, `server/runner.py`, `server/agent_wrapper.py`, `server/execproc.py`, `.docs/plano-ui-v2.md` (seção 4, fase 3b).
- Edite **só** os arquivos listados. **Não** reinicie serviços, não rode o runner de verdade, não aprove job real. Testes com banco temporário e executável falso.
- **Não commite**, não publique. Nunca imprima token.
- Termine com: o que mudou, o que foi verificado, o que falta; ou `ESCALAR: <motivo>`.

## Contexto

- `run_agent` hoje: payload `{agent, tier, prompt, project}` validado por `RunAgentPayload` (`extra="forbid"`); `agent_wrapper.run_agent_job` chama `agent-fallback.sh <task_type> <tokens> <prompt>` com `run_limited`, ambiente mínimo, **sem diretório de trabalho**. O runner de agentes roda como `melchior` (`z-cockpit-agent-runner.service`).
- Projetos: `projects.slug` = pasta em `/data/git/z-one/<slug>`.
- Aprovação: `POST /api/jobs/{id}/approve` só humano `hil`; job `requested` expira em 24 h; `payload_json` imutável (trigger).

## Arquivos

- `server/jobs_core.py` (payload `run_agent` ganha `task_id: Optional[int]` e `cwd_project: Optional[str]`; validação)
- `server/api_tasks.py` (rota `POST /api/tasks/{id}/dispatch`)
- `server/agent_wrapper.py` e/ou `server/execproc.py` (passar `cwd`)
- `server/runner.py` (revalidar `cwd` na hora de executar)
- `server/config.py` (base dos repositórios: `COCKPIT_REPOS_BASE`, padrão `/data/git/z-one`)
- criar `tests/blue/test_dispatch_blue.py`, `tests/red/test_dispatch_attack.py`
- `.docs/api.md`, `.docs/seguranca.md`

## Passos

1. `POST /api/tasks/{id}/dispatch`, corpo **exatamente** `{ "agent": <AGENTS>, "tier": "light"|"heavy" }` (qualquer outro campo → 400/422). **Só humano `hil`** (`require_human_owner`); token de agente → 403.
2. Tarefa precisa estar `aberta` ou `em_andamento`. O servidor monta o prompt a partir de um **texto fixo** no código:
   `"Você foi designado para a tarefa {ref} do cockpit ({title}). Antes de editar, leia GET /cockpit/api/agent/context?project={slug} e siga o AGENTS.md do projeto. Trabalhe só em {repo}. Ao terminar, registre a mudança e atualize a tarefa."` com `ref`, `title` (redigido por `redact`, cortado em 200) e `slug` validados. O corpo da tarefa **não** entra no prompt (o agente lê pela API).
3. Cria o job `run_agent` pelo caminho existente (`_insert_job`), estado `requested`, `summary` "Tarefa {ref} → {agent}", `payload` com `task_id` e `cwd_project=slug` (tarefas de servidor: `cwd_project=null`). Atualiza `tasks.assigned_to = agent` se vazio. Evento com ator.
4. Runner/wrapper: se `cwd_project` vier, `cwd = realpath(base/slug)`; recusar (job `failed`, erro redigido) se não existir, não for diretório, não começar com `realpath(base) + "/"`, ou se `slug` não casar com a regex de slug. Revalidar **na execução**, não só na criação. Passar `cwd` a `run_limited` (acrescente o parâmetro se faltar). `agent_runs.task` recebe a ref da tarefa.
5. `GET /api/job-templates` não muda. `POST /api/jobs/from-template` não muda.
6. Docs: `api.md` (rota, corpo, erros, que o job nasce `requested`) e `seguranca.md` (nova linha na tabela "Ação por rota"; regra do `cwd`).
7. Testes **blue**: despacho cria job `requested` com payload esperado; aprovar e rodar com `agent-fallback.sh` falso grava `agent_runs` com `cwd` certo (o falso escreve `pwd` num arquivo temporário). Testes **red**: agente com token (403), corpo com `prompt`/`cwd`/`project` extra (422/400), agente fora da lista, tier inválido, tarefa `feita`/`descartada`/`proposta` (409), slug que vira symlink para fora da base, slug com `..` gravado direto no banco (runner recusa), job criado e nunca aprovado não roda, `payload_json` continua imutável.

## Critérios de aceite

- [ ] `.venv/bin/python -m pytest -q tests` passa inteiro
- [ ] Nenhum caminho executa sem `approved`
- [ ] Nenhum texto do cliente entra no prompt
- [ ] `cwd` sempre dentro da base, revalidado no runner

## Proposta de texto para o Hil pôr no `AGENTS.md` (não edite o arquivo)

> A UI só cria job escolhendo o id de um modelo fixo do servidor **ou despachando uma tarefa existente (id da tarefa + agente + tier, listas fechadas); o prompt e o diretório de trabalho são montados pelo servidor.** Todo job criado pela UI passa por aprovação.

## Testes

```sh
cd /data/git/z-one/z-cockpit && .venv/bin/python -m pytest -q tests
```
