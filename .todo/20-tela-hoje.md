# 20 — Hoje na UI v2 (e `pulse-ui.js`)

Onda 2. **Modelo: sonnet.** Dependências: 17 (status-ui), 19 (rotas, para o link `#/agentes/fila`). Paraleliza com 21–28 e 36.

## Regras desta tarefa

- Leia antes: `/data/git/z-one/z-cockpit/AGENTS.md`, `.docs/principios-ui.md` (inteiro), `.docs/plano-ui-v2.md` (seção 3, linha Hoje), `.docs/app-web.md` (Hoje e InfraPulse).
- Edite **só** os arquivos listados. **Não edite `app.css` nem `lib/ui.js`**: use as classes existentes e as criadas pela tarefa 17 (`.st`, `.st-count`, `.app-grid-cards`, `.app-menu`, `.app-back`, `.app-numcard*`). Se faltar CSS, anote no relatório final em "CSS que faltou" (a tarefa 29 resolve).
- **Não commite**, não publique, não reinicie nada. Código em inglês.
- Termine com: o que mudou, o que foi verificado, o que falta (incluindo "CSS que faltou"); ou `ESCALAR: <motivo>`.

## Contexto

`web/app/views/hoje.js` desenha: avisos, orbit (z-orbit, reaproveitado entre redesenhos: não mexa em `reuseOrbit`/`drawOrbit`), e uma coluna com `pulseCard` (de `lib/pulse-ui.js`, também usado pela aba Infra), Atenções, Aprovações pendentes, Carga cognitiva e Incidentes. Usa `chip`, `levelChip`, `ageBadge` (9 ocorrências). `lib/pulse-ui.js` monta o card InfraPulse com 2 chips por linha (estado + nível) e uma fila de chips de topo.

## Arquivos

- `web/app/views/hoje.js`
- `web/app/lib/pulse-ui.js`
- criar/editar `web/app/test/pulse-ui.test.js` (se não existir, crie com `test/fake-dom.js`)

## Passos

1. `pulse-ui.js`: cada linha vira **um** `status(statusOf({ state: item.state, level: item.level }), at: item.observed_at)`; o topo vira um `status` do pior nível + `countBadge` de quantos estão com falha/desatualizados (um só número, tone `fail` se houver falha, senão `warn`). Uma idade por card quando todas as linhas têm o mesmo `observed_at`; por linha só quando divergem (mesma regra de `sharedTs` em `lib/quota-view.js`). Mantenha os links das linhas (`pulseHref`).
2. `hoje.js`:
   - cabeçalho do bloco: `status({ kind: "ok", at: sampled_at, live: true })` no lugar de `ageBadge`;
   - Atenções: até 5 itens; cada projeto com `status(statusOfLevel(p.rag))` (sem chip); "Ver todas" → `#/portfolio` quando houver mais;
   - Aprovações pendentes: `countBadge(total)` no cabeçalho, até 3 itens com texto simples ("Job `kind`: resumo", "Tarefa proposta: título"), link "Abrir a fila" → `#/agentes/fila` e "Ver propostas" → `#/agentes/propostas`;
   - Carga cognitiva: um cartão de número (`.app-numcard`) com o total e a palavra; detalhe só no `title`;
   - Incidentes: `countBadge(open.length, "fail")` (zero = sem badge e texto "Nenhum incidente aberto" com `status ok`), até 3 itens, severidade como ícone de status (`fail`/`warn`/`unknown`), "Ver todos" → `#/conhecimento/incidentes`.
   - Nenhum `chip(`, `levelChip(` ou `ageBadge(` sobra em `hoje.js` e `pulse-ui.js`.
3. Testes de `pulse-ui`: linha com `state=stale` e `level=green` **não** mostra check; topo com 1 falha mostra badge `fail`; idade única quando os horários coincidem.

## Critérios de aceite

- [ ] `grep -n "chip(\|levelChip(\|ageBadge(" web/app/views/hoje.js web/app/lib/pulse-ui.js` vazio
- [ ] `node --test test/` passa
- [ ] O orbit continua sem piscar entre atualizações (lógica de `drawOrbit` intacta)
- [ ] A aba Infra que usa `pulseCard` continua desenhando (abra `views/infra.js` só para conferir o uso; não edite)

## Testes

```sh
cd /data/git/z-one/z-cockpit/web/app && node --test test/
```
Opcional (se houver Chromium): servir `web/app` localmente não funciona sem a API; não tente publicar.
