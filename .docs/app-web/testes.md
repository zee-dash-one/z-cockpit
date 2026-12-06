---
id: cockpit.web.testes
title: "App web: testes e publicação"
summary: "Como rodar os testes do front (node --test) e publicar com deploy/publish-web.sh (o que copia e o que nunca toca). Leia antes de testar ou publicar o app."
kind: runbook
tags: [web, app, testes, publicar]
parent: cockpit.web
status: stable
updated: 2026-12-06
---

# App web: testes e publicação

## Contexto

Duas rotinas curtas do front: rodar `node --test test/` em `web/app` e publicar com `deploy/publish-web.sh` (idempotente, dono `zcockpit`). Leia antes de testar uma mudança no app ou de publicá-la. Estrutura dos arquivos em [casca.md](casca.md) e [libs.md](libs.md).

## Testes

`cd web/app && node --test test/` (roteador, mapa do orbit, formatação, `h` com dado hostil, erros).

## Publicar

`deploy/publish-web.sh` (idempotente, usa `sudo install`, dono `zcockpit`, 644/775): copia o `dist/` do zui para `www/zui/`, `web/app` (sem `test/`) para `www/app/`, e `web/lib`, `web/login`, `web/config`, `web/revisao`. O dist do zui vem de `ZUI_DIST` ou do primeiro `dist/` com `zui.css` nos locais conhecidos (o script mostra qual usou). Nunca toca em `www/index.html` nem nos `.bak`; não apaga arquivos que saíram da origem; não mexe no nginx.
