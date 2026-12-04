# 36 — OpenCode no front da aba Quotas

Onda 2. **Modelo: haiku.** Dependências: 17 e 18 (onda 1 fechada), 35 (formato das linhas). Paraleliza com 20–28.

## Regras desta tarefa

- Leia antes: `/data/git/z-one/z-cockpit/AGENTS.md`, `.docs/principios-ui.md` (princípios 4, 5, 7), `.docs/app-web.md` ("Quotas"), `.docs/opencode-quotas.md`.
- Edite **só** os arquivos listados. Não edite `app.css`/`lib/ui.js`/`views/infra.js` (anote "CSS que faltou").
- **Não commite**, não publique, não reinicie nada.
- Termine com: o que mudou, o que foi verificado, o que falta; ou `ESCALAR: <motivo>`.

## Contexto

A tarefa 35 passa a gravar, para o agente `opencode`: `opencode:requests` e `opencode:tokens` em `daily|weekly|monthly` com limite `999999999` ("sem limite"), e `opencode:free_hits` em `daily` (quantas vezes o limite grátis foi atingido hoje). A API de infra devolve as quotas como hoje (ver como `lib/pulse.js:groupQuotas` e `lib/quota-view.js` leem `metric`/`window`/`used`/`limit`/`pct`). Não há teto publicado: nada de cor por percentual para o OpenCode.

## Arquivos

- `web/app/lib/quota-view.js` (`METRIC_WORD.free_hits = "Limite grátis atingido"`; `free_hits` nunca entra em `topMeters`; `classify` devolve `warn` para `free_hits` com `used > 0` e `null` com 0)
- `web/app/lib/quota-ui.js` (linha numérica de `free_hits`: "N vez(es) hoje", glifo △ quando > 0; sem meter)
- `web/app/lib/quota-search.js` (`METRIC_TERMS.free_hits`: "limite", "gratis", "free", "free limit", "429")
- `web/app/test/quota-view.test.js`

## Passos

1. Ajustes acima, sem mudar o comportamento dos outros agentes.
2. Card do `opencode` sem faixa: "sem limite · N pedidos" nos números; meters só se houver alguma janela com teto real.
3. Testes: `free_hits` fora do `topMeters`; `classify` de `free_hits` (0 → null, 2 → warn); busca "gratis" e "zen" encontram o card do opencode.

## Critérios de aceite

- [ ] `node --test test/` passa
- [ ] Nenhum número de faixa fixo novo

## Testes

```sh
cd /data/git/z-one/z-cockpit/web/app && node --test test/
```
