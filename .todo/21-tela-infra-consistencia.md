# 21 — Infra & Quotas: consistência com o status único

Onda 2. **Modelo: haiku.** Dependências: 17. Paraleliza com 20, 22–28, 36.

## Regras desta tarefa

- Leia antes: `/data/git/z-one/z-cockpit/AGENTS.md`, `.docs/principios-ui.md`, `.docs/app-web.md` ("Infra & Quotas e o InfraPulse").
- Edite **só** os arquivos listados. **Não edite** `app.css`, `lib/ui.js`, `lib/pulse-ui.js` (tarefa 20), `lib/quota-*.js` (tarefa 36). Se faltar CSS, anote em "CSS que faltou".
- **Não commite**, não publique, não reinicie nada.
- Termine com: o que mudou, o que foi verificado, o que falta; ou `ESCALAR: <motivo>`.

## Contexto

Infra & Quotas é a tela de referência, mas ainda tem chips de estado: `stateChips(item)` (`views/infra.js` ~177) devolve 2 chips (estado + nível) usados em Tailscale, Rede (geral), Backups e Bancos; serviços mostram "dado em dia" como chip (~324) e "no ar/parado" por linha (~327); Docker (~332-333); resumo de bancos é uma fila de 5 chips (~354-355); coletores (~373); deploys (~384); faixa Em alerta usa `chip(a.tone, a.word)` (~85) e contador (~83). `lib/infra-dash.js` tem a lógica pura do dashboard (testada em `test/infra-dash.test.js`).

## Arquivos

- `web/app/views/infra.js`
- `web/app/lib/infra-dash.js` (só se precisar de helper puro novo)
- `web/app/test/infra-dash.test.js` (se tocar no `infra-dash.js`)

## Passos

1. Substitua `stateChips(item)` por `status(statusOf({ state: item.state, level: item.level }), { at: item.observed_at })` (import de `../lib/status-ui.js`). Um elemento por bloco.
2. Serviços: cabeçalho = `status` do bloco (ok com tempo; "N parados" vira `countBadge(n, "fail")`); por linha só o ícone `status({ kind: up ? "ok" : "fail", showAge: false, words: up ? "no ar" : "parado" })`.
3. Docker: igual aos serviços.
4. Bancos (resumo): troque a fila de chips por números em texto ("12 registrados · 10 ok · 1 atenção · 1 crítico") com `countBadge` só para críticos.
5. Coletores: `status` por coletor (estado do coletor → kind: ok/stale/fail/unknown).
6. Em alerta: contador com `countBadge`; cada item com o ícone `status` do tom (sem chip).
7. Linhas de alvos da Rede: a idade só por linha quando divergem; senão uma vez no cabeçalho.
8. Nada de chip de categoria; `chip(` só pode sobrar em `"aguardando o coletor"` (troque por texto `role=status`).

## Critérios de aceite

- [ ] `grep -c "chip(\|levelChip(\|ageBadge(" web/app/views/infra.js` = 0
- [ ] `node --test test/` passa
- [ ] Faixa "Tudo em ordem" continua verde só com dado recente e nada em alerta (testes de `infra-dash` intactos)

## Testes

```sh
cd /data/git/z-one/z-cockpit/web/app && node --test test/
```
