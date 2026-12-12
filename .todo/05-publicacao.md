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
- [x] com `z-cockpit.service` parado, o nginx serve o app e `snapshot.json`, e a tela mostra o selo de idade (12/12/2026: serviço parado, `/cockpit/` 301 -> `/cockpit/app/` 200, `snapshot.json` 200, API 502; selo coberto por `web/app/test/snapshot.test.js` e pelo banner de `views/hoje.js`)
- [x] `systemctl status` limpo após reboot simulado da unidade (12/12/2026: `systemctl restart z-cockpit.service`, `active (running)`, sem falha; `/api/health` ok)
- [x] backup com 7 dias de retenção (`z-cockpit-backup.timer` em 03/12/2026; reconfirmado em 12/12/2026 com um backup novo e 7 arquivos)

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
- [x] publicar o código novo em `/opt/z-cockpit/app` e reiniciar a API (12/12/2026, com o "sim").
- [x] reconciliar o nginx com o escopo (`client_max_body_size 16k` e `limit_except`); a lista inclui `PUT`/`DELETE` porque a UI os usa (decisão registrada em 12/12/2026).

## Progresso (12/12/2026)

- [x] a raiz `/cockpit/` estava servindo o `www/index.html` antigo; agora `/cockpit`, `/cockpit/` e `/cockpit/index.html` respondem 301 para `/cockpit/app/` (front novo). Card do portal atualizado.
- [x] nginx: `client_max_body_size 16k` e `limit_except GET POST PUT PATCH DELETE` em `/cockpit/` e `/cockpit/api/`; `/cockpit/api/knowledge` mantém 64k. `TRACE`/`CONNECT`/`OPTIONS` barrados; verificados 413 para corpo de 20k e 401 para `PUT`/`DELETE` sem sessão.
- [x] código do commit `e9e6b08` em `/opt/z-cockpit/app` e front com `snapshot.js` publicado em `www/app/`.
- [x] `snapshot.json` real em produção (`2026-12-12T03:55:06Z`) e smoke test com `z-cockpit.service` parado: nginx serve o app e o snapshot, API devolve 502; serviço volta limpo.
- [x] testes novos em `tests/blue/test_publication_blue.py` travam o redirecionamento, os métodos e os limites de corpo.
