# 17 — Helper único de status (`lib/status-ui.js`) e CSS de base da UI v2

Onda 1. **Modelo: sonnet.** Dependências: nenhuma. Paraleliza com 18, 19, 30, 34, 37 (arquivos diferentes).

## Regras desta tarefa

- Leia antes: `/data/git/z-one/z-cockpit/AGENTS.md`, `.docs/principios-ui.md` (inteiro, em especial "Componente de status") e `.docs/app-web.md` (seções "Infra & Quotas e o InfraPulse" e "Atualização ao vivo").
- Edite **só** os arquivos listados abaixo. Outros agentes estão mexendo nas views.
- **Não commite**, não publique, não reinicie nada. Nunca imprima segredo. Código e comentários em inglês.
- Termine com: o que mudou, o que foi verificado (comandos e saída resumida), o que falta; ou `ESCALAR: <motivo>`.

## Contexto

O front (`/data/git/z-one/z-cockpit/web/app`, ES modules sem build, zui publicado em `/cockpit/zui/`) mostra estado com chips (`chip`, `levelChip`, `ageBadge` em `lib/ui.js`) espalhados por 15 arquivos. A tela de Quotas já tem o padrão desejado em `lib/quota-ui.js`: `whenBadge(ts, stale)` (ícone de check ou alerta + "há 2 min", `role="img"`, `aria-label`) e `GLYPH = { ok: "✓", warn: "△", fail: "×" }`. A regra do Hil: **"em dia" e "ok" são o mesmo estado** (check + tempo, sem chip); falha = ícone + cor danger + tempo; nunca repetir selo de idade em cada linha.

Invariante testada em `lib/pulse.js` (`pulseBadges`, `test/pulse.test.js`): **nunca verde sem `state=ok`**.

`app.js` (linhas ~88-103) mantém as idades contando entre buscas: para cada elemento com `data-age-s` reescreve `el.lastChild.data = prefix + label + ageText(...)`; elementos com `data-age-live` voltam a "agora" a cada busca boa. **O novo elemento precisa terminar num nó de texto e usar os mesmos atributos.**

## Arquivos

- criar `web/app/lib/status-ui.js`
- criar `web/app/test/status-ui.test.js`
- editar `web/app/lib/quota-ui.js` (só trocar a implementação local de `whenBadge`/`GLYPH` por import de `status-ui.js`, mantendo `export { whenBadge }` para quem já importa)
- editar `web/app/lib/ui.js` (marcar `chip`, `levelChip`, `ageBadge` como legado em comentário JSDoc `@deprecated use status-ui.js`; **não** remover: as views migram na onda 2)
- editar `web/app/app.css` (classes novas listadas abaixo)

## Passos

1. Em `status-ui.js`, exporte funções puras e construtores de DOM (use `h` e `icon` de `./dom.js`, `ageSince`/`ageText` de `./format.js`):
   - `statusOf({ state, level })` → `"ok" | "warn" | "fail" | "stale" | "unknown" | "na"` seguindo a tabela de `.docs/principios-ui.md` (estado ok + nível green/ausente = ok; ok + yellow = warn; ok + red = fail; stale = stale; failed = fail; unknown/ausente = unknown; na = na). Aceite também os níveis da API RAG (`green|yellow|red|unknown`) passados só como `level` com `state` ausente **apenas** quando chamado como `statusOfLevel(level)` (função separada: `green`→ok, `yellow`→warn, `red`→fail, outro→unknown).
   - `STATUS_WORD` (`ok: "em dia"`, `warn: "atenção"`, `fail: "falha"`, `stale: "desatualizado"`, `unknown: "sem dado"`, `na: "não se aplica"`) e `STATUS_GLYPH` (`ok "✓"`, `warn "△"`, `fail "×"`, `stale "△"`, `unknown "○"`, `na "–"`). Permita sobrescrever a palavra (`words`), ex.: nível vermelho de saúde = "crítico".
   - `status({ kind, at, ageS, label = "", live = false, words, showAge = true })` → `<span class="st" data-kind="<kind>" role="img" aria-label="<palavra>; última leitura há X" title="...">` com o ícone SVG (check para ok; triângulo para warn/stale; × para fail; círculo vazado para unknown; nada para na) + `<span class="st__word">` (só para kind ≠ ok; ok não escreve palavra) + **último filho = nó de texto** "há 2 min" (ou "sem horário"). Quando houver idade, setar `data-age-s`, `data-rendered`, `data-age-prefix` (`"há "`), `data-age-label` (label) e `data-age-live` se `live`. `showAge=false` omite a idade (mas o último filho continua texto: a palavra).
   - `whenBadge(ts, stale)`: atalho compatível com o atual (`status({ kind: stale ? "stale" : "ok", at: ts })`), mantendo a classe `qa-when` também no elemento para não quebrar o CSS da Quotas.
   - `countBadge(n, tone = "warn")` → `null` quando `n` é 0/ausente; senão `<span class="st-count" data-tone="<tone>" aria-label="<n> itens">n</span>`. É o **único** "chip" permitido.
   - `flowState(word, tone)` para estados de fluxo (job, execução, tarefa, PRD): ícone pequeno só para `warn|fail|active`, texto sempre; sem fundo de chip.
2. `quota-ui.js`: apague a definição local de `whenBadge` e `GLYPH`, importe de `status-ui.js` e reexporte `whenBadge`. A aparência da aba Quotas não pode mudar além do necessário.
3. `app.css`: acrescente, com tokens `--z-*` (veja os existentes no arquivo e em `/data/git/z-one/zui/src/tokens/color.css`):
   - `.st` (inline-flex, gap pequeno, `font-size` de legenda, ícone 1em), `.st[data-kind=ok] svg` cor de ok, `warn`/`stale` cor de aviso, `fail` cor de perigo, `unknown`/`na` cor neutra/muted; `.st__word` com a cor do tipo.
   - `.st-count` (pílula pequena com número, `data-tone` warn/fail/info).
   - `.app-grid-cards` (`display:grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: var(--z-space-4, 1rem)`), 1 coluna abaixo de 520 px.
   - `.app-back` (link-botão "Voltar para ..." com ícone), `.app-menu` (menu em `<details>`: `summary` como botão, lista de botões em coluna, posicionada abaixo; foco visível).
   - `.app-numcards` / `.app-numcard` (cartões de número do dashboard) **se** ainda não existirem equivalentes no `app.css` (procure o que o dashboard do Infra usa e reaproveite o nome, sem duplicar).
4. Testes em `test/status-ui.test.js` (`node:test` + `test/fake-dom.js`, veja como `test/pulse.test.js` e `test/dom.test.js` montam o DOM falso):
   - tabela completa de `statusOf` (todas as combinações de `state` × `level` usadas em `test/pulse.test.js`), afirmando que **só** `state=ok` com nível verde/ausente dá `ok`;
   - `statusOfLevel`;
   - `status()` tem `role=img`, `aria-label` com a palavra, último filho é nó de texto, atributos `data-age-*` corretos, `data-age-live` só quando pedido, sem idade → "sem horário";
   - `kind=ok` não escreve palavra; `fail` escreve "falha";
   - `countBadge(0)` é `null`;
   - texto hostil (`<b>x</b>`) em `label`/`words` vira texto (não marcação).

## Critérios de aceite

- [ ] `node --test test/` passa inteiro (os 125+ testes antigos e os novos)
- [ ] A aba Quotas continua igual (o `whenBadge` vem de `status-ui.js`)
- [ ] Nenhuma view foi editada
- [ ] O envelhecimento das idades em `app.js` funciona com `status()` (teste que simula a reescrita de `lastChild.data`)

## Testes

```sh
cd /data/git/z-one/z-cockpit/web/app && node --test test/
```
