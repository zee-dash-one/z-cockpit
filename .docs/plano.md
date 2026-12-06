---
id: cockpit.plano
title: "Plano: MVP, fase 2, riscos e definition of done"
summary: "Plano de entrega do MVP (9 dias) e da fase 2 (cofre): ordem de implementação, fora do escopo, modos de falha, riscos e definition of done. Leia ao planejar ou conferir o que falta."
kind: plan
tags: [plano, mvp, riscos, cofre]
parent: cockpit
status: stable
updated: 2026-12-06
---

# Plano

## Contexto

**TL;DR:** MVP em 9 dias úteis, depois a fase 2 (cofre). Ver [ordem](#ordem-de-implementação), [fora do escopo](#fora-do-escopo), [modos de falha](#modos-de-falha), [riscos](#riscos) e as [definitions of done](#definition-of-done-do-mvp).

## MVP: dias 1–8 + publicação (9 dias úteis)

| Dias | Entrega | Critério de aceite |
| --- | --- | --- |
| 1–2 | `schema.sql`, `db.py`, `/api/today`, `/api/projects`, `PATCH`; shell da SPA + Hoje + Portfólio | editar próxima ação na tela e ver refletido no `GET` |
| 3–4 | coletores git, http, tls, todo; `collect_requests`; cálculo de RAG; selo `stale` | projeto com 3 falhas seguidas fica vermelho; coletor parado aparece como atrasado; `/api/sync` só grava pedido |
| 5–6 | `jobs`, modelos fixos de job, runner, token de produtor, wrapper do `agent-fallback.sh`; visão Agentes + aprovações | aprovar job na tela executa uma vez, com log e `event`; UI só cria job por id de modelo |
| 7–8 | Infra (consome `zlab-dashboard`, quotas, backups, certs, bancos) + Conhecimento (índice) | idade de backup, validade de cert e saúde dos bancos corretas; fontes sem coletor aparecem como "não monitorado" |
| 9 | publicação: usuário `zcockpit` + ACLs, unidades systemd, nginx `/cockpit/` (casca + `snapshot.json` + proxy da API), card no portal, backup diário do DB, smoke test | acesso por LAN e Tailscale; com a API parada, o nginx serve a casca e `snapshot.json` com selo de idade |

## Fase 2: cofre (fora do MVP)

| Etapa | Entrega | Critério de aceite |
| --- | --- | --- |
| 1 | componente `zvault`: crypto, store, chaves de dados e admin separadas, tokens, auditoria, CLI (`set/get/list/rotate/lock/unlock`) e testes | valor cifrado em repouso; listagem sem valor; falha fechada sem chave |
| 2 | broker em socket UNIX com `consumer_token`, auto-lock e `unlock` pela CLI | broker nunca vê a chave admin; trancado = chave fora da memória |
| 3 | integração no cockpit: espelho de metadados, aba Segredos, reveal dev/homol (só `melchior`), selo "rotação vencida" | `prod` recusa reveal na tela; rotação só pela CLI |

## Ordem de implementação

1. `db/schema.sql` + `server/db.py` (WAL, `busy_timeout`, migração idempotente)
2. `server/app.py` com `/api/health`, `/api/today`, `/api/projects`, `PATCH`
3. SPA: layout, tokens do portal, rotas Hoje e Portfólio
4. Coletores em `server/collectors/`, um por arquivo, todos idempotentes, mais execução de `collect_requests`
5. Derivação de RAG e `load` em módulo isolado e testável
6. `jobs` + modelos fixos + `runner.py` + token de produtor
7. Wrapper de agente que grava `agent_runs`
8. Infra e Conhecimento
9. Publicação: `zcockpit`, systemd, nginx, `snapshot.json`, portal, backup, smoke test
10. Fase 2: `zvault`, broker e integração do cofre

## Fora do escopo

- webhook do GitHub (polling local basta; os repos são locais)
- Grafana/Prometheus
- templates múltiplos por categoria
- custo em R$
- editor de markdown
- multiusuário além dos papéis já definidos (mecanismo de autenticação ainda pendente; ver [seguranca.md](seguranca.md))
- exposição pelo Funnel
- cofre de segredos (fase 2)
- rotação de segredo pelo cockpit (só na CLI do `zvault`)
- fontes sem coletor, exibidas como "não monitorado": 9router, free tiers, DNS, terminal web, drift de `.env`

## Modos de falha

| Falha | Comportamento esperado |
| --- | --- |
| coletor parado | bloco `stale` com idade; a tela não mente |
| API fora | nginx serve a casca e `snapshot.json` (gravado pelo timer) com selo de idade |
| banco corrompido | restaurar do backup diário; WAL reduz a janela |
| job órfão | expira em 24h |
| escrita concorrente | WAL + retry curto; `409` em conflito |
| runner travado | job em `running` há >2× o timeout é marcado `failed` |

## Riscos

1. **Próxima ação apodrece** — mitigação: comando `proj next` + edição inline; a tela mostra `next_action` vazio como vermelho (projeto ativo) ou amarelo (parking lot).
2. **Coletor vira carga** — mitigação: 1 req/min por URL, cache de 5s como no `zlab-dashboard`.
3. **Cockpit vira Jira** — mitigação: escopo fechado; o valor é ver, não replanejar.
4. **UI parece outro produto** — mitigação: copiar os tokens de cor e a tipografia do portal.
5. **Cofre vira ponto único** (fase 2) — mitigação: falha fechada, metadados no cockpit e CLI que não depende do HTTP.
6. **Papéis sem autenticação** — enquanto o mecanismo não for decidido, a aplicação não distingue `melchior` de MALICE/SIX. Pendência aberta em [seguranca.md](seguranca.md).

## Definition of done do MVP

- [ ] Hoje abre em <1s com dados reais
- [ ] Portfólio filtra por estágio e RAG
- [ ] Editar próxima ação persiste e aparece no Hoje
- [ ] Aprovar job executa com log e evento
- [ ] Infra mostra backup, cert e quota
- [ ] Bancos: tamanho, crescimento, integridade e backup por projeto
- [ ] Nenhum valor de segredo no banco, na SPA ou em log
- [ ] Nenhuma rota HTTP executa comando (`/api/sync` e `check` só gravam pedido)
- [ ] Com a API parada, a tela abre pelo `snapshot.json` com selo de idade
- [ ] Acesso por LAN e Tailscale, sem porta nova em `0.0.0.0`
- [ ] Backup do banco rodando há 7 dias

## Definition of done da fase 2 (cofre)

- [ ] Cofre: metadados por ambiente, reveal dev/homol só pelo `melchior`, `prod` só na CLI
- [ ] Rotação só pela CLI; cockpit mostra "rotação vencida"
- [ ] Broker nunca vê a chave admin; `lock` tira a chave de dados da memória até `unlock`
