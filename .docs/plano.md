# Plano

## Cronograma (10 dias úteis)

| Dias | Entrega | Critério de aceite |
| --- | --- | --- |
| 1–2 | `schema.sql`, `db.py`, `/api/today`, `/api/projects`, `PATCH`; shell da SPA + Hoje + Portfólio | editar próxima ação na tela e ver refletido no `GET` |
| 3–4 | coletores git, http, tls, todo; cálculo de RAG; selo `stale` | projeto com 3 falhas seguidas fica vermelho; coletor parado aparece como atrasado |
| 5–6 | `jobs`, runner, token de produtor, wrapper do `agent-fallback.sh`; visão Agentes + aprovações | aprovar job na tela executa uma vez, com log e `event` |
| 7–8 | Infra (consome `zlab-dashboard`, quotas, backups, certs, bancos) + Conhecimento (índice) | idade de backup, validade de cert e saúde dos bancos corretas |
| 9–10 | componente `zvault`: crypto, store, tokens, auditoria, CLI e testes | valor cifrado em repouso; listagem sem valor; falha fechada sem chave |
| 11 | integração do cofre no cockpit: espelho de metadados, aba Segredos, reveal dev/homol, rotação como job | `prod` recusa reveal na tela; rotação gera job e auditoria |
| 12 | nginx `/cockpit/`, systemd, card no portal, backup diário do DB, smoke test | acesso por LAN e Tailscale; API fora ainda mostra último snapshot |

## Ordem de implementação

1. `db/schema.sql` + `server/db.py` (WAL, `busy_timeout`, migração idempotente)
2. `server/app.py` com `/api/health`, `/api/today`, `/api/projects`, `PATCH`
3. SPA: layout, tokens do portal, rotas Hoje e Portfólio
4. Coletores em `server/collectors/`, um por arquivo, todos idempotentes
5. Derivação de RAG e `load` em módulo isolado e testável
6. `jobs` + `runner.py` + token de produtor
7. Wrapper de agente que grava `agent_runs`
8. Infra e Conhecimento
9. `zvault`: crypto, store, tokens, auditoria, CLI e testes
10. Integração do cofre no cockpit
11. nginx, systemd, portal, backup, smoke test

## Fora do escopo

- webhook do GitHub (polling local basta; os repos são locais)
- Grafana/Prometheus
- templates múltiplos por categoria
- custo em R$
- editor de markdown
- multiusuário
- exposição pelo Funnel

## Modos de falha

| Falha | Comportamento esperado |
| --- | --- |
| coletor parado | bloco `stale` com idade; a tela não mente |
| API fora | SPA usa último snapshot em `localStorage` + banner |
| banco corrompido | restaurar do backup diário; WAL reduz a janela |
| job órfão | expira em 24h |
| escrita concorrente | WAL + retry curto; `409` em conflito |
| runner travado | job em `running` há >2× o timeout é marcado `failed` |

## Riscos

1. **Próxima ação apodrece** — mitigação: comando `proj next` + edição inline; loja mostra `next_action` vazio como amarelo.
2. **Coletor vira carga** — mitigação: 1 req/min por URL, cache de 5s como no `zlab-dashboard`.
3. **Cockpit vira Jira** — mitigação: escopo fechado; o valor é ver, não replanejar.
4. **UI parece outro produto** — mitigação: copiar os tokens de cor e a tipografia do portal.
5. **Cofre vira ponto único** — mitigação: falha fechada, metadados no cockpit e CLI que não depende do HTTP.

## Definition of done do MVP

- [ ] Hoje abre em <1s com dados reais
- [ ] Portfólio filtra por estágio e RAG
- [ ] Editar próxima ação persiste e aparece no Hoje
- [ ] Aprovar job executa com log e evento
- [ ] Infra mostra backup, cert e quota
- [ ] Bancos: tamanho, crescimento, integridade e backup por projeto
- [ ] Cofre: metadados por ambiente, reveal dev/homol, `prod` só na CLI
- [ ] Nenhum valor de segredo no banco, na SPA ou em log
- [ ] Acesso por LAN e Tailscale, sem porta nova em `0.0.0.0`
- [ ] Backup do banco rodando há 7 dias
