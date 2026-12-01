# 06 — Bancos SQLite por projeto

**Objetivo:** medir saúde, tamanho e crescimento dos bancos de cada projeto sem tocar nos dados.

## Escopo

- Registro `databases` + CLI: `proj db add <slug> <path> --engine sqlite --scope local --role app --critical`
- `proj db scan` apenas lista candidatos; nunca grava
- Coletor `sqlite`: estatísticas a cada 15 min; `quick_check` semanal abaixo de 200MB, mensal acima de 200MB, pula acima de 2GB ("não verificado")
- `POST /api/databases/{id}/check` só grava `collect_requests`; o timer executa
- `db_stats`: tamanho (db+wal+shm), páginas, freelist, `journal_mode`, `schema_hash`, `user_version`, última escrita, `open_ms`
- Abertura `file:...?mode=ro` + `PRAGMA query_only=ON`; `busy_timeout=1500`
- Seção "Bancos" no detalhe do projeto; bloco em Infra; alerta no Hoje
- Entra no RAG de Operação (o pior banco manda)
- Motores não SQLite (D1, Convex, Supabase): só link e quota, com estado "não monitorado"

## Fora

- `VACUUM`, correção, migração, qualquer escrita
- medir produção em nuvem por API

## Verificação

- [ ] `devotio.sqlite` (WAL) abre em `mode=ro`; se `-shm` faltar, registra erro em vez de fingir verde
- [ ] `quick_check` em `notifications.db` retorna `ok`
- [ ] banco removido do disco fica vermelho, não desaparece da tela
- [ ] `schema_hash` muda após uma migração e gera `event`
- [ ] mtime do `.db` não muda depois da coleta
- [ ] `.wrangler/`, `.mypy_cache` e `backups/` não entram no `scan`
