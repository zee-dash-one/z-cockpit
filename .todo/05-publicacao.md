# 05 — Publicação: nginx, systemd e portal

**Objetivo:** sair do loopback e ficar acessível por LAN e Tailscale.

## Escopo

- `location /cockpit/` no bloco `:443` de `/opt/zlab/nginx/nginx.conf`
- `allow 192.168.2.0/24; allow 100.64.0.0/10; deny all;`
- `client_max_body_size 16k` e `limit_except GET POST PATCH`
- Unidades: `z-cockpit.service`, `z-cockpit-collect.timer`, `z-cockpit-runner`
- Card "Cockpit" no array `apps` de `/opt/zlab/nginx/index.html`
- Backup diário do banco em `/home/melchior/backups`
- Smoke test por LAN e Tailscale

## Fora

- exposição pelo Tailscale Funnel
- basic auth (só se sair da LAN)

## Verificação

- [ ] nenhuma porta nova em `0.0.0.0`
- [ ] acesso por `https://192.168.2.37/cockpit/` e pelo nome Tailscale
- [ ] API fora ainda mostra último snapshot com banner
- [ ] `systemctl status` limpo após reboot simulado da unidade
- [ ] backup com 7 dias de retenção
