# 04 — Infra e Conhecimento

**Objetivo:** fechar as duas visões restantes.

## Escopo

- **Infra:** consumir `/snapshot` do `zlab-dashboard` (CPU/RAM/disco/portas), somar backups, certs, quotas, docker e deploys
- Free tiers, DNS e terminal web aparecem como "não monitorado" (sem coletor; fora do MVP)
- **Conhecimento:** índice de `docs/adr/*.md`, `.docs/` e runbooks; sem editor
- Incidentes como `events` com `resolved_at`
- Card de carga cognitiva no topo

## Fora

- Grafana/Prometheus
- Uptime Kuma (só se faltar histórico)

## Verificação

- [x] idade do backup e validade do cert corretas (`test_backup_age_bands_and_borders`, `test_cert_days_and_bands_in_api`, `test_cert_days_recomputed_with_current_time`)
- [x] quota >80% aparece em amarelo (`test_quota_over_80_is_yellow`)
- [x] ADR novo em um repo aparece no índice após o coletor (`test_new_adr_appears_after_collector`)
- [x] incidente aberto entra no `load` e some ao resolver (`test_open_incident_enters_load_and_leaves_on_resolve`)
