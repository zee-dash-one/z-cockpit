---
id: cockpit.web.testes
title: "App web: testes e publicação"
summary: "Como rodar os testes do front (node --test) e publicar: ação Publicar front pelo commit (publish-front.sh) ou publish-web.sh (o que copia e o que nunca toca). Leia antes de testar ou publicar o app."
kind: runbook
tags: [web, app, testes, publicar]
parent: cockpit.web
status: stable
updated: 2026-12-22
---

# App web: testes e publicação

## Contexto

Duas rotinas curtas do front: rodar `node --test` em `web/app` e publicar pelo commit aprovado com `deploy/publish-front.sh` (ação **Publicar front** no relatório, via job) ou manualmente com `deploy/publish-web.sh` (idempotente, dono `zcockpit`). Leia antes de testar uma mudança no app ou de publicá-la. Estrutura dos arquivos em [casca.md](casca.md) e [libs.md](libs.md).

## Testes

`cd web/app && node --test` (descobre `test/*.test.js`: roteador, mapa do orbit, formatação, `h` com dado hostil, erros, ações de entrega).

## Publicar

**Pelo relatório (ação fixa, job `deploy`):** o servidor propõe `Publicar front` para commits que tocam `web/` e o alvo `z-cockpit-front` (allowlist com `revision: true`) aponta para `deploy/bin/publish-front.sh <commit>`. O botão da ação cria o job, aprova com a confirmação dupla e acompanha o resultado. O script usa só `git archive <commit>` (arquivos não commitados nunca são publicados) e extrai o tar com `deploy/lib/extract-tar.py`, porque o GNU tar falha no runner com `RestrictSUIDSGID=yes`. Substitui `www/app`, `www/lib`, `www/login`, `www/config` e `www/revisao` (sem `test/`, removendo arquivos que saíram do commit), imprime `z-cockpit-deploy-commit: <sha>` e não toca em `www/index.html`, `www/zui`, `www/fonts`, `www/zui-docs`, `www/snapshot.json` nem reinicia a API. Exige o script instalado em `/opt/z-cockpit/bin/` e o extrator em `/opt/z-cockpit/lib/` (decisão do Hil). As pastas `www/app`, `www/lib`, `www/login`, `www/config` e `www/revisao` ficam com dono `zcockpit`: o runner não consegue substituir árvore `root:root`. Se o script rodar como root, ele devolve esse dono.

**Manual (árvore de trabalho):** `deploy/publish-web.sh` (idempotente, usa `sudo install`, dono `zcockpit`, 644/775): copia o `dist/` do zui para `www/zui/`, `web/app` (sem `test/`) para `www/app/`, e `web/lib`, `web/login`, `web/config`, `web/revisao`. O dist do zui vem de `ZUI_DIST` ou do primeiro `dist/` com `zui.css` nos locais conhecidos (o script mostra qual usou). Nunca toca em `www/index.html` nem nos `.bak`; não apaga arquivos que saíram da origem; não mexe no nginx.
