---
id: cockpit.codex-quotas
title: "Codex CLI: por que a leitura da conta some do cockpit"
summary: "Auditoria do caminho coleta, retrato, API e tela das cotas do Codex: onde a leitura é descartada, origem dos tetos mensais, cadência, decisão de gravar em ~/.codex e diferenças de implantação."
kind: reference
tags: [codex, quotas, coletores]
parent: cockpit
status: stable
updated: 2026-12-23
---

# Codex CLI: por que a leitura da conta some do cockpit

## Contexto

Auditoria de [z-cockpit#32.01](https://z-server-01.mandrill-court.ts.net/cockpit/app/#/tarefas?q=z-cockpit%2332.01) no z-server-01, em 18/12/2026, com codex-cli 0.173.0.
A consulta da conta falha dentro da unidade do retrato, o plano B esvazia o arquivo e os tetos mensais locais voltam.
A unidade com escrita em `~/.codex` está instalada e o retrato voltou a vir da consulta da conta (verificado em 22/12/2026, 17:31). Ver a [fonte oficial](#fonte-oficial).
Veja o [caminho](#caminho), a [causa](#causa-do-descarte), os [tetos e a cadência](#tetos-mensais-e-cadência) e as [pendências](#decisão-e-pendências).

## Caminho

1. `z-cockpit-host-snapshot.timer` roda `host-snapshot.sh` como root; ele chama `codex-quota.py` como `melchior`.
2. `codex-quota.py` consulta `account/rateLimits/read` no `codex app-server`. Se falhar, lê eventos `token_count` das sessões.
3. O resultado vai para `/opt/data/z-cockpit/host/codex-quota.json`.
4. `server/codex_quota.py` normaliza na leitura: `account_windows` (barras) e `account_is_paid` (esconde o teto local).
5. A API expõe `codex_plan`, `codex_windows` e `codex_paid` em `GET /api/agents/overview`. `web/app/views/agentes.js` desenha as janelas oficiais a partir de `codex_plan`.

As telas Quotas (`/api/infra`), Hoje, sino, `quota_overview` e o detector de alerta não usam as janelas da conta.
Com conta paga, Quotas mostra só as linhas de 1 min e 30 min do Codex.
Hoje, sino, `quota_overview` e o detector ficam sem nenhuma linha do Codex.

## Causa do descarte

| Elo | Verificado | Como |
| --- | --- | --- |
| 1. A consulta da conta falha na unidade | `codex app-server` não inicia: `failed to initialize sqlite state runtime under ~/.codex` (sistema de arquivos somente leitura) | reproduzido com `bwrap --ro-bind / /`, mais restrito que o `ProtectHome=read-only` da unidade, mas com `~/.codex` somente leitura nos dois; o `ReadWritePaths` não inclui `~/.codex` |
| 2. O plano B só vale por 300 s | sem sessão do Codex nos últimos 5 min, devolve `{"sampled_at": 0, "windows": []}` | código de `recent_session_limits` |
| 3. O vazio sobrescreve a última leitura boa | o script sai com 0 e `write()` troca o arquivo | produção: 16:47:05, arquivo passou a 33 bytes, vazio |
| 4. O teto local volta | `codex_paid=false`; `without_local_codex` deixa de filtrar | produção: API devolveu 387846/1000000 (38,8%) e 65/1000 (6,5%) |

A fonte em si funciona: a mesma consulta fora do isolamento devolveu as janelas de 300 e 10080 min (17% e 63% usados).
O retrato real também mostrava o plano B: `sampled_at` 16:41:26 com arquivo gravado às 16:43:04, e percentual `17.0` em vez do inteiro `17`.
O stderr da unidade vai para `/dev/null`, por isso o erro não aparece no journal.
O `PAID_MAX_AGE` de 7 dias não protege: o conteúdo já foi esvaziado.

**Segundo descarte, independente.** `account_windows` e o `accountPanel` da tela recusam amostra com mais de 300 s.
Em produção, aos 321 s, a API devolveu `codex_paid=true` sem nenhuma janela.
Preservar o arquivo antigo não basta: as barras só se mantêm com leitura nova da conta.

## Tetos mensais e cadência

Os tetos vêm de `/opt/data/MALICE/scripts/agent-control.sh` (padrões "Free tier": 1.000.000 tokens e 1.000 requisições por mês).
O arquivo `/opt/data/MALICE/agent-control/limits.conf`, que poderia trocá-los, não existe.
O consumo é o controle local desse script, não o da conta.

| Etapa | Cadência |
| --- | --- |
| retrato do host (`codex-quota.json`) | 60 s |
| coletor `quotas` (linhas `codex:*` no banco) | 180 s desde o commit `792456d` (era 3600 s em 18/12); o timer `collect` roda a cada 1 min |
| API | lê o retrato a cada pedido |
| telas Agentes, Hoje e Infra | 5 s (`REFRESH.fastMs`) |

## Implantação comparada com o repositório

`codex-quota.py`, `codex_quota.py`, `derive.py`, `api_agent_runs.py`, `api_infra.py`, `alert_detectors.py` e, na tela publicada, `agentes.js` e `agents-view.js` são iguais ao repositório.
As diferenças achadas são do AGY, à frente no repositório: `host-snapshot.sh`, `collectors/quotas.py` e a unidade instalada.
Elas pertencem a [z-cockpit#29](https://z-server-01.mandrill-court.ts.net/cockpit/app/#/tarefas?q=z-cockpit%2329).
Republicar o repositório não corrige o Codex: a unidade versionada tem a mesma falta.

## Reconferência em 22/12/2026

Verificado no z-server-01, ainda com codex-cli 0.173.0. O defeito continua.

- O retrato tinha as duas janelas (40% em 5 h, 34% na semana), vindas do plano B: `sampled_at` 11:05:29, anterior ao início da unidade às 11:05:31, com uma sessão recente do Codex. A consulta da conta carimba a própria hora; só o plano B usa a hora do evento. A API devolvia `codex_paid=true` com as duas janelas.
- A unidade instalada segue com `ProtectHome=read-only` e sem `~/.codex` em `ReadWritePaths`. Sem sessão recente, o descarte volta a ocorrer pelo mesmo caminho.
- O coletor `quotas` instalado roda a cada 180 s.
- `codex-quota.py`, `host-snapshot.sh` e `agentes.js` publicados são iguais ao repositório. A diferença em `collectors/quotas.py` é o commit `62247fa` ([z-cockpit#31.03](https://z-server-01.mandrill-court.ts.net/cockpit/app/#/tarefas?q=z-cockpit%2331.03)), ainda não instalado; as linhas do diff conferidas são do Claude. Isso substitui, para o `host-snapshot.sh`, a comparação de 18/12 acima.

## Reconferência às 12:47 de 22/12/2026

Verificado de novo no z-server-01, ainda com codex-cli 0.173.0. O descarte está ativo agora.

- `/opt/data/z-cockpit/host/codex-quota.json` tinha 33 bytes: `{"sampled_at": 0, "windows": []}`.
- `GET /api/agents/overview` devolveu `codex_paid=false` e `codex_windows=[]`. As linhas locais eram `codex:tokens` 433846/1000000 e `codex:requests` 77/1000.
- A mesma consulta fora do isolamento devolveu janelas de 300 min (90% usados) e 10080 min (42% usados). Sem credencial na saída.
- A unidade instalada continua igual à versão anterior do repositório: `ProtectHome=read-only` e sem `~/.codex` em `ReadWritePaths`.
- `codex-quota.py` publicado segue igual ao repositório. `host-snapshot.sh` publicado difere só no intervalo da consulta do plano Claude ([z-cockpit#31.05](https://z-server-01.mandrill-court.ts.net/cockpit/app/#/tarefas?q=z-cockpit%2331.05)); essa diferença não entra nesta mudança.

## Impacto de instalar a unidade alterada

Não exige reinstalar o Codex nem mudar permissão de pasta. `~/.codex` já pertence a `melchior`, com escrita; o bloqueio é o `ProtectHome=read-only` da unidade.
A mudança é uma linha em `z-cockpit-host-snapshot.service`: acrescentar `/home/melchior/.codex` ao `ReadWritePaths`.

Verificado em 22/12/2026, chamando só a consulta da conta (sem o plano B) em `bwrap` com `/` somente leitura, como `melchior`:

- sem `~/.codex` gravável: falha (`JSONDecodeError`, o `app-server` não responde);
- com `~/.codex` gravável: janelas de 300 e 10080 min em 0,5 s.

O `bwrap` aproxima a unidade, sem reproduzi-la; a confirmação final é o retrato depois da instalação.

- **Instalar:** copiar a unidade para `/etc/systemd/system/` e rodar `systemctl daemon-reload`. É `oneshot` com timer: o próximo disparo já usa a versão nova. API, servidor e sessões do Codex não reiniciam. Com a linha já no repositório, a cópia leva só `/home/melchior/.codex` a mais em `ReadWritePaths`. Não copiar `host-snapshot.sh` neste passo.
- **Reverter:** restaurar o arquivo anterior e rodar `daemon-reload`.
- **Acesso ampliado:** todos os comandos da unidade, inclusive os de root, passam a poder gravar em `~/.codex` (credencial, configuração, sessões e bancos).
- **Efeito contínuo:** o `app-server` passa a abrir de fato a cada 60 s, ao lado das sessões em uso, e grava estado e logs ali. O crescimento dos logs não foi medido.
- **Falha ou travamento:** o `write` do `host-snapshot.sh` limita a consulta a 20 s.
- **Continua pendente:** falha da consulta sem sessão recente ainda grava retrato vazio, e as outras telas seguem sem as janelas.

## Decisão e pendências

**Decisão (22/12/2026):** o Hil autorizou escrita em `~/.codex` e a instalação da unidade com `daemon-reload`.

**Verificado no repositório:** `deploy/systemd/z-cockpit-host-snapshot.service` acrescenta `/home/melchior/.codex` ao `ReadWritePaths` e mantém `ProtectHome=read-only`. O teste `test_host_snapshot_keeps_home_read_only_and_allows_codex_state` cobre essa linha.

**Instalação verificada (17:31):** a unidade em `/etc/systemd/system/` é igual à do repositório (`NeedDaemonReload=no`). Para reverter, restaure a unidade anterior e rode `daemon-reload`.

- [z-cockpit#32.03](https://z-server-01.mandrill-court.ts.net/cockpit/app/#/tarefas?q=z-cockpit%2332.03) e [z-cockpit#32.05](https://z-server-01.mandrill-court.ts.net/cockpit/app/#/tarefas?q=z-cockpit%2332.05): falha não sobrescreve a última leitura válida; leitura velha aparece como velha.
- [z-cockpit#32.06](https://z-server-01.mandrill-court.ts.net/cockpit/app/#/tarefas?q=z-cockpit%2332.06): o cartão Codex usa `codex_plan` (publicado em 23/12/2026, commit `3030bcf`).

## Fonte oficial

Verificado no z-server-01 em 22/12/2026, codex-cli 0.173.0 (o CLI já anuncia a 0.179.0; reconferir o esquema ao atualizar).

- **Chamada:** `codex app-server` por stdio, `initialize` e `account/rateLimits/read`. Respondeu em 0,4 s, sem inferência. O esquema sai de `codex app-server generate-json-schema --out <pasta>`.
- **Autenticação:** login ChatGPT do usuário `melchior`, plano `plus`. Com `CODEX_HOME` vazio devolve erro `-32600`, `codex account authentication required to read rate limits`. Chave de API não foi testada.
- **Percentual:** `usedPercent` é o **utilizado**, inteiro. A fonte deu 11 e 44; o `/status` do CLI mostrou 89% e 56% *left*. A coleta preserva o valor e a tela deriva o disponível.
- **Resets:** `resetsAt` em segundos Unix, um por janela. 22/12 22:15 e 28/12 12:52 (-03) iguais aos do CLI.
- **Campos opcionais:** `primary`, `secondary`, `resetsAt`, `windowDurationMins` e `rateLimitsByLimitId` podem ser nulos. A janela se identifica pela duração (300 ou 10080 min), não pela posição. A resposta traz `planType`.
- **Fora das janelas:** `individualLimit.remainingPercent` é **restante** e trata de limite de gasto. `account/usage/read` e a notificação `account/rateLimits/updated` constam no esquema e não foram testados. `account/rateLimitResetCredit/consume` altera a conta: o coletor não deve chamá-lo.
- **Retrato real:** `sampled_at` igual à data do arquivo, percentual inteiro e nova amostra a cada 60 s, ou seja, veio da consulta da conta e não do plano B.

A comparação usou `codex --no-daemon` e só `/status`, sem enviar prompt. Sem `--no-daemon`, o TUI desta instalação não abre (`no complete local package`).

### Falhas a tratar no coletor

Lido no código, sem reproduzir nesta rodada:

- Fim de arquivo ou erro de protocolo cai no plano B; sem sessão recente ele sai com 0 e retrato vazio, que **sobrescreve** a última leitura boa.
- Resposta válida sem janela aproveitável também grava `windows: []` e sobrescreve.
- `readline()` não tem limite próprio. Se o `app-server` travar, o `timeout 20` de `host-snapshot.sh` encerra o script: o arquivo anterior fica e o plano B não roda.

O armazenamento e os estados de leitura estão em [armazenamento e atualização](codex-quotas/armazenamento.md).
