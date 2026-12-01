# z-cockpit

Cockpit pessoal de portfólio e operações do homelab. Cinco visões sobre uma única base SQLite: **Hoje**, **Portfólio**, **Agentes de IA**, **Infra & Quotas** e **Conhecimento/Decisões**.

O objetivo não é medir tudo. É reduzir o número de contextos ativos e mostrar o próximo passo certo.

Ele também rastreia os **bancos de dados de cada projeto** — tamanho, crescimento, fragmentação, WAL, integridade e backup — sempre em modo somente leitura.

Na **fase 2** (fora do MVP), inclui um **cofre de segredos por projeto e ambiente** (`dev`, `homol`, `prod`), num componente separado (`zvault`), sem dividir chave nem banco com o cofre de login do CUBU.

> **Estado:** casca visual no ar em `/cockpit/` (menu + cinco telas, seções coloridas, sem dados). Backend e schema prontos para a fatia 01; coletores ainda não.
> Ordem de execução em [.docs/plano.md](.docs/plano.md).

## Decisões fechadas

| Tema | Decisão |
| --- | --- |
| Frontend | SPA estática (Vite + Svelte), sem runtime no servidor |
| Escrita | A UI lê **e** edita: próxima ação, estágio, ativo/parking lot, marcos |
| Aprovações | Acionáveis na tela, via fila de `jobs` + runner com allowlist; a UI só cria job a partir de modelo fixo do servidor; só `melchior` aprova |
| Papéis | `melchior` aprova e revela; MALICE e SIX só leem. Autenticação: **pendente** |
| Acesso | Interno (LAN/Tailscale), atrás do TLS atual, em `/cockpit/` |
| Dados | SQLite em `/opt/data/z-cockpit/cockpit.db` (WAL) |
| Backend | Python/FastAPI em `127.0.0.1:9090` (porta verificada livre), usuário de sistema `zcockpit` |
| Estático | Casca da SPA e `snapshot.json` servidos pelo nginx; a tela abre mesmo com a API fora |
| Bancos | Registro curado por projeto; abertura read-only, nunca escrita |
| Cofre | Fase 2: componente `zvault` separado; cockpit guarda só metadados; rotação só na CLI |

## Princípios

1. **Cockpit barato de manter.** Todo widget tem fallback e selo "desatualizado há X". Se um coletor morre, a tela diz que morreu em vez de mentir.
2. **"Hoje" é calculado, nunca curado.** Se você tiver que montar a tela de manhã, ela morre na primeira semana.
3. **A UI aprova; não compõe comando.** Nenhuma requisição HTTP executa shell. O runner só executa jobs já existentes, de uma allowlist.

## O que já existe e é reaproveitado

| Peça | Onde | Uso |
| --- | --- | --- |
| Portal do homelab | `/opt/zlab/nginx/index.html` | card de entrada para o cockpit |
| Métricas do host | `zlab-dashboard` em `127.0.0.1:9087` | visão Infra consome o `/snapshot` |
| Notificações | `opencode-notify-api` em `127.0.0.1:9089` | aprovações e alertas no sino |
| Projetos | `/data/git/z-one/*` | coletores de git, `.todo/` e `.docs/` |
| Agentes e cotas | `agent-control.sh`, `rate-limiter.sh`, `agent-fallback.sh` | `agent_runs` e `quotas` |
| Backups | `${COCKPIT_BACKUP_DIR}` | idade do último backup |

## Documentação

| Arquivo | Conteúdo |
| --- | --- |
| [.docs/visoes.md](.docs/visoes.md) | as 5 visões, layout do Hoje, regras de RAG e KPIs |
| [.docs/design.md](.docs/design.md) | casca visual: regiões, navegação, cores e regras desta fase |
| [.docs/arquitetura.md](.docs/arquitetura.md) | componentes, fluxo de escrita, coletores |
| [.docs/modelo-dados.md](.docs/modelo-dados.md) | tabelas, derivação e retenção |
| [.docs/api.md](.docs/api.md) | endpoints e payloads |
| [.docs/seguranca.md](.docs/seguranca.md) | acesso, token de produtor, allowlist |
| [.docs/bancos.md](.docs/bancos.md) | bancos por projeto: métricas, saúde, abertura segura |
| [.docs/cofre.md](.docs/cofre.md) | cofre por projeto/ambiente e o componente `zvault` |
| [.docs/componentes.md](.docs/componentes.md) | modularização, contrato de componente, extração |
| [.docs/plano.md](.docs/plano.md) | cronograma, fora de escopo, modos de falha |
| [db/schema.sql](db/schema.sql) | DDL SQLite |

## Como vai rodar

```
navegador (LAN / Tailscale)
  └─ https://${COCKPIT_HOST}.../cockpit/     nginx :443 (casca + snapshot.json)
       └─ /cockpit/api/ → 127.0.0.1:9090 z-cockpit (FastAPI)
            ├─ /opt/data/z-cockpit/cockpit.db
            ├─ z-cockpit-collect.timer   coletores, pedidos de coleta, snapshot.json
            └─ z-cockpit-runner          jobs aprovados
```
