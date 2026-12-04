# 25 — Configuração: faixas em números, sem chip

Onda 2. **Modelo: haiku.** Dependências: 17. Paraleliza com 20–24, 26–28, 36.

## Regras desta tarefa

- Leia antes: `/data/git/z-one/z-cockpit/AGENTS.md`, `.docs/principios-ui.md`.
- Edite **só** `web/app/views/config.js`. Não edite `app.css`/`lib/ui.js`.
- **Não commite**, não publique, não reinicie nada.
- Termine com: o que mudou, o que foi verificado, o que falta; ou `ESCALAR: <motivo>`.

## Contexto

`web/app/views/config.js` (41 linhas) lê `settings/thresholds` e mostra um painel por sinal com `chip("neutral", "desligado")` quando `enabled === false`. A edição das faixas é feita em `/cockpit/config/` (outro front). As faixas são do usuário e alimentam as cores de Quotas e Agentes.

## Passos

1. Grade `.app-grid-cards`, um cartão por sinal: nome do sinal, "aviso a partir de X%" e "perigo a partir de Y%" em números grandes (`.app-numcard` se existir), ou o texto "desligado" (sem chip) quando `enabled === false`, ou "sem faixa configurada".
2. No topo, um link-botão "Editar faixas" → `/cockpit/config/` e uma frase: "As cores de Quotas e Agentes seguem estas faixas."
3. Idade da leitura uma vez (`status({kind:"ok", at: sampled_at, live: true})`).

## Critérios de aceite

- [ ] `grep -c "chip(" web/app/views/config.js` = 0
- [ ] `node --test test/` passa

## Testes

```sh
cd /data/git/z-one/z-cockpit/web/app && node --test test/
```
