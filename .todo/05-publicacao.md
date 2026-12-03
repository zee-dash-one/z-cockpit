# 05 — Publicação: nginx, systemd e portal

**Objetivo:** sair do loopback e ficar acessível por LAN e Tailscale.

## Escopo

- `location /cockpit/` no bloco `:443` de `/opt/zlab/nginx/nginx.conf`
- `allow ${COCKPIT_LAN_CIDR}; allow ${COCKPIT_TAILNET_CIDR}; deny all;`
- `client_max_body_size 16k` e `limit_except GET POST PATCH`
- nginx serve a casca da SPA e `snapshot.json` de `/opt/data/z-cockpit/www/` e faz proxy de `/cockpit/api/` (exige montar o diretório no container do nginx; mudança no nginx só com o "sim" do Hil)
- Usuário de sistema `zcockpit` (sem `DynamicUser`) com ACLs de leitura nos caminhos dos coletores; nenhuma permissão de arquivo para MALICE/SIX
- Unidades: `z-cockpit.service` (só `127.0.0.1`), `z-cockpit-collect.timer` (saída liberada; grava `snapshot.json`), `z-cockpit-runner`
- Card "Cockpit" no array `apps` de `/opt/zlab/nginx/index.html`
- Backup diário do banco em `${COCKPIT_BACKUP_DIR}`
- Smoke test por LAN e Tailscale

## Fora

- exposição pelo Tailscale Funnel
- basic auth (só se sair da LAN)

## Verificação

- [ ] nenhuma porta nova em `0.0.0.0`
- [ ] acesso por `https://${COCKPIT_LAN_IP}/cockpit/` e pelo nome Tailscale
- [ ] com `z-cockpit.service` parado, o nginx serve a casca e `snapshot.json`, e a tela mostra o selo de idade
- [ ] `systemctl status` limpo após reboot simulado da unidade
- [x] backup com 7 dias de retenção (`z-cockpit-backup.timer`, 03/12/2026)

## Progresso (01/12/2026)

- [x] rota `/cockpit/` no nginx (bloco 443, só LAN, Tailscale e loopback) e `/cockpit/api/` para `127.0.0.1:9090`
- [x] casca nova em `web/shell/index.html` (copiada para `/opt/data/z-cockpit/www`): menu de cinco telas e seções coloridas, sem imagens, sem percentual e sem dado inventado
- [x] card "z-cockpit" no portal, com filtro por nome do serviço e do link
- [x] API no ar em `127.0.0.1:9090` (somente leitura), via `/cockpit/api/` (documentada em `.docs/api.md`)
- [x] unidade `z-cockpit.service` e usuário `zcockpit`; banco de produção em `/opt/data/z-cockpit/cockpit.db`
- [ ] autenticação de agentes e do Hil antes de liberar escrita (`COCKPIT_READONLY=0`)
