---
id: cockpit.design.plano.execucao
title: "Plano UI v2: senha do cockpit, ondas de execução e riscos"
summary: "Frente F (senha e modo stub), ondas de execução com regra de concorrência, dono de cada arquivo compartilhado e tabela de riscos com mitigação. Leia ao reexecutar ou auditar a ordem de trabalho."
kind: plan
tags: [design, plano, ondas, riscos]
parent: cockpit.design.plano
status: stable
updated: 2026-12-06
---

# Plano UI v2: senha do cockpit, ondas de execução e riscos

## Contexto

Ordem e salvaguardas do plano de 04/12/2026: a pendência da senha (enquanto o `stub` durou, qualquer cliente da LAN virava `hil`), as ondas 0 a 3b com a regra de que duas tarefas da mesma onda nunca tocam o mesmo arquivo e os riscos com mitigação. Texto datado: o estado atual da autenticação está em [seguranca.md](../seguranca.md) e [api.md](../api.md).

## 7. Senha do cockpit (F)

Pendência com plano na tarefa [16](../../.todo/16-senha-reativar-e-mitigacao-stub.md). Resumo: enquanto o `stub` durar, **qualquer cliente da LAN ou do Tailscale vira `hil`** (o `X-Actor` não é prova): pode criar job de modelo (inclusive `restart-cockpit`), aprovar (o `confirm_token` vai para quem chama) e o runner executa no minuto seguinte. Mitigação recomendada ao Hil: **parar `z-cockpit-runner.timer` e `z-cockpit-agent-runner.timer` durante a janela** (ele mesmo, não um agente), não aprovar job, não criar token de agente; antes de um reboot, voltar o env à mão (o timer de retorno é transitório). Depois do retorno: conferir modo `local`, auditar `jobs`, `agent_grants`, `agents` e `events` criados na janela, religar os timers.

## 8. Ondas de execução

Regra de concorrência (**obrigatória**): duas tarefas da mesma onda **nunca** tocam o mesmo arquivo; **os agentes executores não commitam**. A orquestradora commita uma tarefa por vez (`git add <caminhos da tarefa>`, nunca `-A`; `git pull --rebase` antes do `push`), na ordem em que terminam. O `AGENTS.md`, o `.docs/README.md` e o `.todo/README.md` não são tocados por nenhuma tarefa (são do Hil/outro agente). Nenhuma tarefa publica (`deploy/publish-web.sh`) nem reinicia serviço: a lista do que o Hil precisa rodar sai no relatório final de cada tarefa.

| Onda | Tarefas (paralelas dentro da onda) | Pré-requisito |
| --- | --- | --- |
| 0 | **16** senha/stub (Hil) | agora |
| 1 | **17** status-ui · **18** busca genérica · **19** rotas com abas · **30** `assigned_to` (backend) · **34** pesquisa OpenCode · **37** z-vault docs | — |
| 1b | **35** coletor OpenCode (após 34) · **38** z-vault fase 1 (após 37) | 34, 37 |
| 2 | **20** Hoje · **21** Infra · **22** Portfólio · **23** Agentes · **24** Conhecimento · **25** Configuração · **26** Tarefas/Mudanças/PRDs · **27** Bancos/Acessos · **28** Login · **36** OpenCode no front (após 35) | 17, 18, 19 |
| 2z | **29** fechamento da onda 2 (CSS, docs, checklist) | toda a onda 2 |
| 3 | **31** UI de atribuição (3a) | 29, 30 |
| 3b | **32** despacho no servidor (só com "sim" do Hil) → **33** UI de despacho | 31; decisão do Hil |

### Dono de cada arquivo compartilhado

| Arquivo | Dono (única tarefa que edita) |
| --- | --- |
| `web/app/lib/ui.js`, `web/app/app.css` | 17 (onda 1) e 29 (onda 2z); 31/33 só criam CSS novo se 29 já fechou |
| `web/app/lib/quota-ui.js` | 17 (onda 1), 36 (onda 2) |
| `web/app/lib/quota-search.js` | 18 (onda 1), 36 (onda 2) |
| `web/app/lib/quota-view.js` | 36 |
| `web/app/lib/router.js`, `web/app/app.js`, `web/app/index.html` | 19 |
| `web/app/lib/pulse-ui.js` | 20 |
| `web/app/lib/infra-dash.js`, `views/infra.js` | 21 |
| `views/portfolio.js` | 22 (onda 2), depois 31, depois 33 |
| `views/agentes.js` | 23 (onda 2), depois 31, depois 33 |
| `views/tarefas.js` | 26 (onda 2), depois 31 |
| `.docs/app-web.md`, `.todo/14-app-web.md` | 29 (e 31/33 ao fim de cada uma) |
| `.docs/api.md`, `.docs/modelo-dados.md`, `db/schema.sql`, `server/api_tasks.py`, `server/api_context.py` | 30, depois 32 |
| `server/collectors/quotas.py`, `deploy/bin/host-snapshot.sh` | 35 |
| `/data/git/z-one/z-vault/**` | 37, depois 38 |

## 9. Riscos

| Risco | Mitigação |
| --- | --- |
| Agente Haiku com pouco contexto quebra o envelhecimento dos selos | contrato do `status()` (termina em nó de texto, mesmos `data-age-*`) com teste em `test/status-ui.test.js` |
| Trocar chips apaga a invariante "nunca verde sem `state=ok`" | `statusOf` porta os casos de `test/pulse.test.js`; aceite exige a tabela inteira |
| Edição paralela do mesmo arquivo | tabela de donos acima; executor não commita |
| Rotas novas quebram links existentes (`#/infra-quotas`, `#/memoria/<slug>`) | tarefa 19 mantém aliases e testa os antigos |
| Despacho vira execução sem aprovação | job sempre nasce `requested`; só `hil` despacha; testes red de agente tentando despachar e de corpo com campo extra |
| `cwd` do runner escapa da base | realpath + prefixo `/data/git/z-one/` + diretório existente, revalidado no runner; teste red com `..` e symlink |
| Coletor OpenCode lê token do `opencode.db` | consulta fixa só em `session_message`; teste red que falha se o SQL citar `account`/`credential`; leitura como `melchior` no retrato, não pelo `zcockpit` |
| Formato do `opencode.db` muda numa versão nova | script falha fechado (arquivo antigo envelhece e vira "desatualizado"), aviso no coletor |
| Senha do z-vault perdida | sem recuperação por desenho; o Hil guarda no Bitwarden; `passwd` troca a senha sem re-cifrar valores |
| Stub esquecido após reboot | tarefa 16: voltar à mão antes de reboot; conferência pós-janela |
