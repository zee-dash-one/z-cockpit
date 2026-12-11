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

- [x] nenhuma porta nova em `0.0.0.0` (11/12/2026: `z-cockpit` só em `127.0.0.1:9090`)
- [x] acesso por `https://${COCKPIT_LAN_IP}/cockpit/` e pelo nome Tailscale (11/12/2026: 200 nos dois)
- [ ] com `z-cockpit.service` parado, o nginx serve a casca e `snapshot.json`, e a tela mostra o selo de idade (código pronto; depende de publicar e de parar o serviço com o "sim")
- [ ] `systemctl status` limpo após reboot simulado da unidade (status limpo hoje; o reboot simulado exige o "sim")
- [x] backup com 7 dias de retenção (`z-cockpit-backup.timer`, 03/12/2026)

## Progresso (01/12/2026)

- [x] rota `/cockpit/` no nginx (bloco 443, só LAN, Tailscale e loopback) e `/cockpit/api/` para `127.0.0.1:9090`
- [x] casca nova em `web/shell/index.html` (copiada para `/opt/data/z-cockpit/www`): menu de cinco telas e seções coloridas, sem imagens, sem percentual e sem dado inventado
- [x] card "z-cockpit" no portal, com filtro por nome do serviço e do link
- [x] API no ar em `127.0.0.1:9090` (somente leitura), via `/cockpit/api/` (documentada em `.docs/api.md`)
- [x] unidade `z-cockpit.service` e usuário `zcockpit`; banco de produção em `/opt/data/z-cockpit/cockpit.db`
- [x] autenticação de agentes e do Hil antes de liberar escrita (`COCKPIT_READONLY=0`; verificado 11/12/2026: `/api/health` com `readonly: false` e escrita sem sessão em 401; agentes usam token)

## Progresso (11/12/2026)

- [x] `server/snapshot.py`: grava `snapshot.json` ao fim de cada ciclo do coletor, com o mesmo conteúdo de `/api/today` (fonte única em `server/today.py`), escrita atômica em `COCKPIT_WWW` (padrão `/opt/data/z-cockpit/www`); falha não derruba os coletores. Testes em `tests/blue/test_snapshot_blue.py`.
- [x] app web: com a API fora, o Hoje lê `/cockpit/snapshot.json` e mostra o aviso e o selo da idade real (`lib/snapshot.js`; testes em `web/app/test/snapshot.test.js`).
- [x] unidade `z-cockpit.service` versionada em `deploy/systemd/` (era só cópia instalada).
- [ ] publicar o código novo em `/opt/z-cockpit/app` e reiniciar a API (exige o "sim" do Hil).
- [ ] reconciliar o nginx com o escopo: `client_max_body_size 16k` e `limit_except` não estão no bloco ativo. Atenção: `limit_except GET POST PATCH` barraria `PUT`/`DELETE`, que a UI usa hoje (ex.: layout do Hoje e alvos de rede). Mudança no nginx e no modelo (`nginx.conf.template`) só com o "sim".
