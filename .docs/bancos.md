# Bancos de dados por projeto

O cockpit acompanha os bancos que cada projeto usa: saúde, tamanho e o que importa para não ser surpreendido.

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

Não são lidos dados de tabela. Só catálogo (`sqlite_master`, `sqlite_stat1`) e pragmas.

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
