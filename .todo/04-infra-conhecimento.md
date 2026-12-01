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

- [ ] idade do backup e validade do cert corretas
- [ ] quota >80% aparece em amarelo
- [ ] ADR novo em um repo aparece no índice após o coletor
- [ ] incidente aberto entra no `load` e some ao resolver
