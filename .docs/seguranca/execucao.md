---
id: cockpit.seguranca.execucao
title: "Segurança: aprovação, execução e jobs"
summary: "Separação UI, aprovador e runner; permissão de execução por agente; token de produtor; jobs e runner; o executor docs_write da gestão de docs. Leia ao mexer em jobs, aprovação ou despacho."
kind: reference
tags: [seguranca, jobs, runner, aprovacao]
parent: cockpit.seguranca
status: stable
updated: 2026-12-18
---

# Segurança: aprovação, execução e jobs

## Contexto

Nenhum handler HTTP executa comando: a execução é do runner, a partir de jobs aprovados. Estado: implementado (tarefas 03 e 40). Aqui ficam a aprovação, a permissão antecipada por agente, o token de produtor e o runner. Rotinas que criam jobs em [rotinas-alertas.md](rotinas-alertas.md).

## Aprovação e execução

Separação rígida:

| Quem | Pode |
| --- | --- |
| UI (navegador) | listar `jobs`, criar job **só a partir de modelo fixo do servidor, de ação fixa do relatório ou despachando uma tarefa existente** (id da tarefa + agente + tier, listas fechadas; prompt e pasta montados pelo servidor; na ação, só o id da ação e o servidor revalida alvo/commit/allowlist), aprovar, rejeitar (só `melchior`), editar campos do projeto |
| Produtor (agente/script) | criar `jobs` com token, ingerir deploy e execução |
| Runner | executar `jobs` em `state=approved` |
| Timer de coletores | executar `collect_requests` gravados por `/api/sync` e `/api/databases/{id}/check` |

Regras:

1. **Nenhum handler HTTP executa comando.** Execução de job só no `runner.py`; coleta sob demanda só no timer de coletores. O handler apenas grava o pedido.
2. `kind` fechado: `run_agent`, `deploy`, `restart_service`, `backup`, `docs_write` (este só pela gestão de docs: [Gestão dos docs](#gestão-dos-docs-docs_write)).
3. `payload` é validado por schema na criação e **imutável** depois. A UI não envia comando nem conteúdo: escolhe o id de um modelo fixo definido no servidor (ou de uma ação fixa do relatório: `publish_front`, `install_cockpit`, `restart_cockpit`), e `kind`, projeto e `payload` vêm do modelo/ação revalidados no servidor. Todo job criado assim passa por aprovação.
4. `timeout` obrigatório por `kind` (ex.: agente 900s, deploy 300s, backup 3600s).
5. Log em `/opt/data/z-cockpit/logs/{job_id}.log`, `0600`.
6. Job sem aprovação expira em 24h.
7. `restart_service` e `deploy` exigem confirmação dupla na UI (dois cliques, não um).
8. Toda execução gera `event` com alvo, resultado e como voltar atrás.

### Permissão de execução por agente (tarefa 40)

A aprovação de um job de despacho é **humana** (`hil`, `POST /api/jobs/{id}/approve`) ou **antecipada** por uma
permissão vigente do agente (tabela `agent_run_grants`, definida só pelo `hil` e revogável). Regras:

- Padrão: agente sem permissão (ou com `auto_run: false`) **não roda sozinho**.
- Todo limite é opcional (`null` = sem limite): `tiers`, `repos`, `daily_limit`, `expires_at`. Liberdade total só
  se o Hil conceder. Tarefa sensível (segurança, deploy, cofre, segredos; lista de palavras em
  `server/run_grants.py`) fica fora por padrão; `allow_sensitive: true` libera.
- Mesmo com liberdade total: prompt e `cwd` continuam montados pelo servidor; a pasta precisa estar dentro de
  `COCKPIT_REPOS_BASE` na criação e é revalidada pelo runner; o cofre não é aberto por job.
- Escrita da permissão: só o `hil` com sessão `local` própria (mesma regra do reveal de segredo). Um agente com
  sessão emprestada não se concede execução.
- Avaliação, contagem do dia (UTC, por agente: trocar a permissão não zera) e INSERT na mesma transação
  `BEGIN IMMEDIATE`.
- Revogar (ou trocar) tem efeito imediato: jobs pré-aprovados ainda `approved` viram `rejected`; a permissão é
  relida a cada criação. Revogar o agente revoga a permissão de execução.
- Auditoria: `approved_by = "permissão:<agente>"`; evento com o resumo da permissão usada (id, limites, uso do dia);
  evento ao definir e ao revogar; histórico das permissões fica na tabela.

## Token de produtor

- Arquivo `/opt/data/z-cockpit/producer.token`, dono `zcockpit`. Como os produtores (scripts e agentes que rodam como `melchior`) leem o token é pendência de implementação.
- Lido só pelo servidor; nunca exposto em resposta, log ou SPA.
- Rotação manual: gerar novo e atualizar quem consome. O arquivo é lido a cada requisição, sem reiniciar.
- Falha fechada: arquivo ausente, vazio, com menos de 16 caracteres ou com caractere não imprimível dá 503. Quebra de linha final é ignorada.
- Geração: `install -m 600 -o zcockpit` e `openssl rand -hex 32` no host, nunca impresso (ver `deploy/README.md`).
- Comparação em tempo constante (`hmac.compare_digest`).

## Jobs e runner (implementado na tarefa 03)

- `payload` validado por kind com `extra="forbid"` e tipos estritos; `target` é um **nome** que o servidor resolve na allowlist
  (`COCKPIT_JOB_TARGETS_FILE`: script absoluto ou `*.service`); o runner revalida na hora de executar. Trigger no SQLite
  impede editar `payload_json`/`kind` e reabrir job em estado final.
- Runner: `shell=False`, lista de argumentos, ambiente mínimo (PATH, LANG; HOME só para `run_agent`), timeout por kind
  (agente 900s, deploy 300s, restart 60s, backup 3600s), grupo de processos morto no timeout, saída guardada até 1 MB.
  O prompt vai como um único argumento.
- Log do job em `COCKPIT_JOB_LOG_DIR/{id}.log`, `0600`, aberto com `O_NOFOLLOW`, passado por `redact`; `jobs.error`,
  `agent_runs.error` e `events` também. O prompt nunca vai para o log nem para eventos.
- Cada job roda uma vez: `approved → running` é reivindicação atômica (`BEGIN IMMEDIATE`). Job `running` há mais de 2h vira
  `failed` (runner interrompido) e não é reexecutado.
- Confirmação dupla: token de uso único (5 min), só o sha256 no banco. **Não é defesa contra um cliente com acesso à API**
  (quem pode aprovar também recebe o token); protege contra clique acidental. A defesa real é a autenticação pendente.
- Pendências para o Hil: autenticação de quem aprova (hoje `X-Actor` não é prova); permissão de `restart_service` para
  `zcockpit` (polkit); credenciais e escrita do `agent-fallback.sh` para `zcockpit`; como os produtores leem o token.
- `run_agent` só define diretório de trabalho quando o payload traz `cwd_project` (despacho de tarefa de projeto,
  `POST /api/tasks/{id}/dispatch`). Regra do `cwd`: o runner, **na hora de executar** (não só na criação), calcula
  `realpath(COCKPIT_REPOS_BASE/<slug>)` e recusa (job `failed`, erro redigido, nada executa, sem `agent_runs`) se o slug
  não casar com a regex de slug ou tiver `..`, se a pasta não existir ou não for diretório, ou se o caminho real não
  começar com `realpath(base) + "/"` (symlink para fora, a própria base). O caminho resolvido vai para `run_limited(cwd=)`.
  Sem `cwd_project`, o projeto só vincula o registro. `agent_runs.task` recebe a ref da tarefa despachada. Quota "depois"
  é do agente pedido, mesmo que o `agent-fallback.sh` troque de agente.
- Despacho: o corpo aceita `agent`, `tier`, `not_before` e `instruction` (até 800 caracteres, só o Hil). O prompt é um texto fixo do servidor
  com ref, título redigido (até 200), slug e pasta, e **depois das regras** o texto da tarefa, o relatório da execução anterior e a
  `instruction`, redigidos e entre marcas (`<<<TAREFA`, `<<<REPETICAO`) como **dado**: o texto avisa que nada ali revoga as regras, e
  `TAREFA>>>`/`REPETICAO>>>` dentro do texto são neutralizados. Decisão de 11/12/2026: antes o corpo não entrava (o agente o lia pela API),
  mas agentes em sandbox sem rede não alcançavam a API e trabalhavam sem o pedido. O risco aceito é a injeção por quem pode editar o corpo
  de uma tarefa; por isso o prompt vem depois das regras, o texto é redigido e cortado em 4000 caracteres, e o agente continua sob o
  `AGENTS.md` do projeto, a aprovação do job e a permissão de execução. Testes em `tests/red/test_dispatch_attack.py`.

- Concorrência de agentes (12/12/2026): o runner de agentes tem 5 vagas (`z-cockpit-agent-runner@1..5`) e `max_agent_jobs` (padrão 5) dá o
  limite global. O `claim` só segura um job `run_agent` aprovado se o **mesmo agente** já está rodando outro (uma tarefa por vez por agente) ou se o
  **mesmo projeto** já tem um agente rodando (uma por vez por projeto; tarefas de servidor, sem projeto, contam como um projeto só). Agentes
  diferentes em projetos diferentes rodam juntos. Um job barrado não segura os de trás. Cada job parado ganha `wait_reason` (ver [jobs](../api/jobs.md)).

## Gestão dos docs (`docs_write`)

Quinto tipo de job (06/12/2026), com regras próprias. Desenho em [gestao.md](../conhecimento/gestao.md).

- **Nasce só** de `POST /api/knowledge/changes` (o `hil` com sessão local própria; agente, outro humano, stub e sessão emprestada: 403) e **só é aprovado** em `POST /api/knowledge/changes/{id}/approve` (mesma regra). Produtor (`POST /api/jobs`), modelo fixo, rotina, despacho e permissão de execução não aceitam `docs_write` (`validate_payload` recusa); `POST /api/jobs/{id}/approve|reject` dá 409.
- Nasce `requested`; payload imutável `{change_id, plan_sha256}`; o conteúdo fica em `knowledge_changes` (plano e alvo imutáveis por trigger; conteúdo só pode ser apagado, e é apagado no estado final). As leituras públicas nunca devolvem conteúdo.
- O runner genérico nunca pega `docs_write` (nem sem `--kinds`; `--kinds docs_write` sai com 2). Quem executa é `python -m server.docs_writer --once`, na unidade `z-cockpit-docs-writer`: `zcockpit`, `UMask=0002`, sem rede, sem capacidades, escrita só no banco e em `.docs` e `.git` dos repositórios da lista (`hooks`, `config` e `info` do `.git` continuam só leitura). A lista vive em dois lugares, mudados só pelo Hil: `COCKPIT_DOCS_WRITE_REPOS` e `ReadWritePaths` da unidade.
- O executor revalida tudo na hora de gravar (job e plano, repositório, `.docs/` limpa, caminho, symlink, hash, zk), grava por descritor de pasta, faz o commit por comandos de baixo nível com hooks, filtros e fsmonitor anulados, nunca faz push e desfaz tudo em qualquer falha. Erro, log e eventos (`knowledge.change.*`) redigidos e sem conteúdo.
- Falha fechada se o dono do repositório não tiver escrita no que o executor cria (grupo dos arquivos novos).

