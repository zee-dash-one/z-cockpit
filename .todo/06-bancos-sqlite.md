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

- [x] `devotio.sqlite` (WAL) abre em `mode=ro`; se `-shm` faltar, registra erro em vez de fingir verde (`tests/blue/test_databases_blue.py::test_wal_db_opens_ro_and_records_stats`, `::test_wal_without_shm_in_readonly_dir_is_an_error_not_green`; `tests/red/test_databases_attack.py::test_wal_without_shm_readonly_dir_never_green`)
- [x] `quick_check` em `notifications.db` retorna `ok` (`test_quick_check_returns_ok`, janelas: `test_check_window_small_db_weekly`, `test_check_due_logic`)
- [x] banco removido do disco fica vermelho, não desaparece da tela (`test_removed_file_turns_red_and_stays_on_screen`)
- [x] `schema_hash` muda após uma migração e gera `event` (`test_schema_change_creates_event`; red: `test_malicious_schema_names_are_sanitized_in_event`)
- [x] mtime do `.db` não muda depois da coleta (`test_collection_leaves_db_mtime_and_content_untouched`; red: `test_collector_never_opens_in_write_mode`)
- [x] `.wrangler/`, `.mypy_cache` e `backups/` não entram no `scan` (`test_scan_ignores_artifact_dirs`; red: `test_scan_with_symlink_loop_terminates`, `test_scan_ignores_symlinks_out_of_root`)
