# 24 — Conhecimento: busca primeiro, incidentes e eventos em abas

Onda 2. **Modelo: haiku.** Dependências: 17, 18, 19. Paraleliza com 20–23, 25–28, 36.

## Regras desta tarefa

- Leia antes: `/data/git/z-one/z-cockpit/AGENTS.md`, `.docs/principios-ui.md`, `.docs/app-web.md` (Conhecimento).
- Edite **só** os arquivos listados. Não edite `app.css`/`lib/ui.js` (anote "CSS que faltou").
- **Não commite**, não publique, não reinicie nada.
- Termine com: o que mudou, o que foi verificado, o que falta; ou `ESCALAR: <motivo>`.

## Contexto

`web/app/views/conhecimento.js`: índice (`knowledge?project=&kind=&q=&limit=500`) com filtros, Incidentes abertos (resolver: `POST events/{id}/resolve`) e Eventos recentes (`events?limit=60`), tudo numa página, com chips de tipo e severidade. A tarefa 19 criou `route.section` ∈ `incidentes, eventos`.

## Arquivos

- `web/app/views/conhecimento.js`

## Passos

1. `#/conhecimento` (section null): campo de busca inteligente (`searchBox` + `filterList` de `lib/smart-search.js`; termos = título, projeto, tipo em palavra) sobre o índice, filtros de projeto/tipo persistidos com `makeViewStore("cockpit.conhecimento.view", ...)`, contador "N de M", `/` foca. Tipo vira texto na coluna (sem chip). Acima da busca, uma linha com `countBadge(incidentes abertos, "fail")` e link "Ver incidentes".
2. `#/conhecimento/incidentes`: lista de incidentes abertos, severidade como ícone `status` (`critical|high` → fail, `medium|warn` → warn, resto unknown; confira os valores reais em `SEV_TONE` do arquivo), botão "Resolver" (mesma chamada de hoje).
3. `#/conhecimento/eventos`: eventos recentes, idade **uma vez** no cabeçalho (`status({kind:"ok", at, live:true})`), tipo em texto.
4. Barra de abas com links; cada aba busca só o que desenha.

## Critérios de aceite

- [ ] `grep -c "chip(\|ageBadge(" web/app/views/conhecimento.js` = 0
- [ ] `node --test test/` passa
- [ ] Resolver incidente continua com a mesma chamada e tratamento de erro

## Testes

```sh
cd /data/git/z-one/z-cockpit/web/app && node --test test/
```
