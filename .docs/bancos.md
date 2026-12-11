---
id: cockpit.bancos
title: "Bancos de dados por projeto"
summary: "Como o cockpit mede a saúde dos bancos dos projetos (SQLite): sinais, faixas, abertura segura, registro curado, inventário, modos de monitoramento e armadilhas. Leia ao mexer em bancos."
kind: reference
tags: [bancos, sqlite, saude, coletor]
parent: cockpit
status: stable
updated: 2026-12-06
---

# Bancos de dados por projeto

## Contexto

O cockpit acompanha os bancos que cada projeto usa: saúde, tamanho e o que importa para não ser surpreendido.

**TL;DR:** mede-se o banco real, não a cópia de dev (`scope`). Ver [o que é medido](#o-que-é-medido-sqlite), [saúde](#saúde), [implementação](#o-que-está-implementado-tarefa-06), [abertura segura](#como-abre-seguro), [registro](#registro-curado-não-varredura-cega) e [modo de monitoramento](#modo-de-monitoramento-por-banco-03122026).

## Princípio

**Medir o banco real, não a cópia de desenvolvimento.** Vários projetos guardam SQLite local, mas a produção vive em outro lugar (Convex, Supabase, D1). O campo `scope` separa os dois e o cockpit nunca reporta a cópia local como saúde de produção.

## O que é medido (SQLite)

| Sinal | Como | Por quê |
| --- | --- | --- |
| tamanho total | `size(db) + size(-wal) + size(-shm) + size(-journal)` | cresce sem ninguém ver |
| crescimento 24h / 7d | derivado do histórico de `db_stats` | detectar anomalia antes do disco encher |
| fragmentação | `freelist_count / page_count` | espaço morto; candidato a `VACUUM` |
| modo journal | `PRAGMA journal_mode` | WAL mal configurado explica lock |
| tamanho do WAL | arquivo `-wal` | WAL gigante = checkpoint atrasado |
| última escrita | mtime de `db` e `-wal` | banco parado ou app morto |
| integridade | `PRAGMA quick_check` | corrupção silenciosa |
| deriva de schema | hash de `sqlite_master` + `user_version` | migração inesperada após deploy |
| tempo de abertura | medido no coletor | lock ou I/O ruim |
| último backup | cruzado com a tabela `backups` | banco sem cópia |
| orçamento | `budget_mb` no registro | alerta antes de estourar |

O coletor não lê dados de tabela: só catálogo (`sqlite_master`, `sqlite_stat1`) e pragmas. Linhas só são lidas pela tela, a pedido do dono (ver [leitura de dados pela tela](#leitura-de-dados-pela-tela-11122026)).

## Saúde

| Sinal | Verde | Amarelo | Vermelho |
| --- | --- | --- | --- |
| abre | abre em <200ms | abre em >1s | não abre / locked |
| `quick_check` | ok | não rodou na janela (semanal <200MB, mensal >200MB) | erro |
| tamanho | <80% do orçamento | 80–100% | >100% |
| crescimento 24h | <10% | 10–25% | >25% e >50MB |
| fragmentação | <15% | 15–30% | >30% |
| WAL | <32MB | 32–128MB | >128MB |
| última escrita (produção) | <7d | 7–30d | >30d |
| backup | <3d | 3–7d | >7d |

O banco entra no RAG de **Operação** do projeto: o pior banco manda.

## O que está implementado (tarefa 06)

Faixas **do usuário** (régua `database` em `/cockpit/config/`; nenhuma fica fixa no código). O sinal `db.health` do projeto é o pior entre os bancos SQLite dele:

| Condição | Nível | Campo da régua (padrão) |
| --- | --- | --- |
| arquivo ausente, não abre, travado, WAL sem `-shm` e sem permissão para criá-lo | vermelho | - |
| `quick_check` falhou | vermelho | - |
| tamanho total (db+wal+shm) acima do perigo do orçamento (`budget_mb`) | vermelho | `danger_budget_pct` (100) |
| entre aviso e perigo do orçamento | amarelo | `warn_budget_pct` (80) |
| WAL acima do limite | amarelo | `wal_warn_mb` (64) |
| páginas livres / total acima do limite | amarelo | `freelist_warn_pct` (25) |
| sem coleta, coletor parado ou nunca rodou, sinal desligado | `unknown` (nunca verde) | `enabled` |

Janela do `quick_check`: abaixo de `quick_check_large_mb` (200) a cada `quick_check_small_days` (7); acima disso a cada `quick_check_large_days` (30); acima de `skip_check_above_mb` (2048) nunca ("não verificado"). Relógio que volta conta como janela vencida. Um pedido de check (`POST /api/databases/{id}/check`) força, salvo acima do limite de pulo. A tabela de saúde acima (crescimento, fragmentação em 3 faixas, última escrita, backup) é a visão completa planejada; por ora valem só as linhas desta seção.

Coleta: `server/collectors/sqlite.py` (15 min). Abre só em `file:<path>?mode=ro` com `query_only=ON` e `busy_timeout=1500`, num único ponto (`open_ro`). Recusa symlink, FIFO, diretório, arquivo vazio e arquivo sem o cabeçalho SQLite antes de abrir. Cada banco que falha vira uma linha `ok=0` com a mensagem; um banco ruim não derruba os outros e o ciclo para em 45 s. `schema_hash` novo gera um evento `note`/`warning` com o banco e os hashes truncados (nomes do schema nunca entram no texto). Retenção de `db_stats`: 30 dias detalhado, depois uma amostra por dia até 1 ano (linhas com resultado de `quick_check` ficam).

Registro: `python -m server.dbreg {scan|add|list|remove}` ou `POST/DELETE /api/databases` (só o dono humano). `scan` só lista (ignora pastas de artefato e symlinks) e nunca grava.

Limites conhecidos: há uma janela entre a checagem do tipo do arquivo e a abertura (um FIFO trocado nesse instante bloquearia só a thread do coletor, que o executor abandona no timeout de 60 s). O WAL é somado ao tamanho; o `-journal` não.

## Como abre (seguro)

- URI `file:/caminho?mode=ro` e `PRAGMA query_only=ON`.
- `busy_timeout=1500`; nunca esperar mais que isso.
- **Nunca** `mode=rw`, `VACUUM`, `integrity_check` rotineiro ou escrita de qualquer tipo.
- `quick_check` semanal para bancos abaixo de 200MB; mensal acima de 200MB. Pula acima de 2GB e registra "não verificado".
- O coletor roda como `zcockpit` com ACL só de leitura no arquivo e no diretório (ver [seguranca.md](seguranca.md)).
- Se não abrir (lock, `-shm` ausente, permissão), grava `ok=0` com o erro. **Nunca inventa verde.**

## Registro curado, não varredura cega

O coletor lê uma lista explícita. Nada de varrer o disco e auto-registrar.

```bash
proj db add devotio .data/devotio.sqlite --engine sqlite --scope local --role app
proj db add custo-zero automacao/ceagesp_prices.db --engine sqlite --scope local --role analytics
proj db scan          # só lista candidatos, nunca grava
```

`scan` ignora `node_modules`, `.git`, `.mypy_cache`, `.wrangler`, `.turbo`, `dist`, `backups`, `venv` e caches de ferramenta.

## Inventário conhecido (01/12/2026)

| Projeto | Banco real | SQLite local | Observação |
| --- | --- | --- | --- |
| devotio | Convex | `.data/devotio.sqlite` (9MB, WAL), `.data/bibles/corpus.sqlite` (5,6MB) | produção no Convex |
| neon-maze | Supabase | — | produção no Supabase |
| custo-zero | Cloudflare D1 | `produtos/reserva-em-dia/portal/app/.data/conteudo.sqlite`, `produtos/reserva-em-dia/portal/app/.data/contas.sqlite`, `automacao/ceagesp_prices.db` (200KB) | `.wrangler/` é artefato de dev |
| striviapp | SQLite | `web/data/app.db` (426KB), `win/data/app.db` (49KB) | dois alvos: web e Windows |
| z-cockpit | SQLite | `/opt/data/z-cockpit/cockpit.db` | o próprio cockpit |
| notificações | SQLite | `~/.config/opencode/cron/notifications.db` | infra |
| portal notícias | SQLite | `~/data/portal_noticias.db` (315KB) | fora de repositório |

Esse inventário é ponto de partida, não verdade eterna: o registro no banco manda.

## Motores não SQLite

Para `d1`, `convex`, `supabase`, `postgres` e `outro` não há arquivo para medir. O cockpit mostra:

- link para o painel do provedor
- uso de free tier, quando o coletor de `quotas` já souber
- estado explícito **"não monitorado"** quando não houver dado

Nunca marcar como verde o que não foi medido.

## Onde aparece

- **Detalhe do projeto:** seção "Bancos" com tamanho, crescimento, WAL, integridade, último backup.
- **Infra & Quotas:** total somado, os 5 maiores, crescimento da semana, corrompidos, sem backup.
- **Hoje:** alerta quando um banco crítico fica vermelho.

## Armadilhas

- Banco em WAL aberto em `mode=ro` pode precisar criar `-shm`; se o diretório não permitir, reportar em vez de falhar calado.
- Banco em SMB/NFS tem locking estranho; medir, não corrigir.
- `quick_check` em banco grande consome I/O; por isso a janela semanal (<200MB) / mensal (>200MB) e o pulo acima de 2GB.
- Contar `.wrangler/` ou `.mypy_cache` como banco de projeto é ruído.
- A cópia local não prova nada sobre a produção.

## Modo de monitoramento por banco (03/12/2026)

| `databases.monitor` | O que o coletor faz |
| --- | --- |
| `full` (padrão) | abre em `mode=ro`, mede páginas, schema e roda `quick_check` na janela da régua |
| `metadata` | só `lstat` do arquivo, do `-wal` e do `-shm` (tamanho e última escrita). **Nunca abre nem lê o banco**, nem o cabeçalho. Para bancos sensíveis (ex.: `anima.db` do CUBU) |

No modo `metadata`, se o `zcockpit` não tiver acesso à pasta, os números vêm do retrato do host
(`db-meta.tsv`, gravado pelo root em `host-snapshot.sh`, também só com `stat`). Assim o `zcockpit` não
recebe permissão nenhuma na pasta do banco. Registro: `dbreg add <caminho> --metadata-only` ou
`"monitor": "metadata"` na API.

Arquivo de 0 bytes é aceito no registro e aparece **amarelo, "vazio: candidato a limpeza"**. Nunca é
aberto, porque abrir criaria um banco novo (decisão do Hil: é bom saber que esses arquivos existem).

## Leitura de dados pela tela (11/12/2026)

**Decisão do Hil:** ver os bancos e ler e filtrar o conteúdo, somente leitura. Em `#/bancos`, o nome do banco abre a janela de documento (`z-docedit`) com **Resumo** (o que o coletor mediu) e **Dados** (tabela com cabeçalho, ordenação, filtro e páginas).

Regras (`server/dbview.py`, rotas `/api/databases/{id}/tables`):

- Só o dono logado. Agente recebe 403, sem login 401.
- Abre pelo mesmo `open_ro` do coletor, com as mesmas recusas (symlink, vazio, sem cabeçalho). Banco `metadata` nunca é aberto.
- Colunas com nome de segredo (senha, token, TOTP, chave, cifrado, cookie, salt) saem como `••••` e ficam fora do filtro e da ordem. **Limite:** o critério é o nome da coluna; segredo guardado em coluna genérica (`value`) aparece.
- Filtro e ordem rodam sobre a tabela inteira, no servidor; consulta é interrompida em 2 s.
