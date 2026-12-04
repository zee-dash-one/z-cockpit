# 33 — UI: "Também pedir execução agora" no modal de atribuição

Onda 3b. **Modelo: sonnet.** Dependências: 31 e 32 (que só existe com o "sim" do Hil).

## Regras desta tarefa

- Leia antes: `/data/git/z-one/z-cockpit/AGENTS.md`, `.docs/principios-ui.md`, `.docs/plano-ui-v2.md` (seção 4), `.docs/api.md` (`POST /api/tasks/{id}/dispatch`, da tarefa 32), `web/app/lib/assign-ui.js` (tarefa 31).
- Edite **só** os arquivos listados. **Não commite**, não publique, não reinicie nada.
- Termine com: o que mudou, o que foi verificado, o que falta; ou `ESCALAR: <motivo>`.

## Arquivos

- `web/app/lib/assign-ui.js`, `web/app/test/assign-ui.test.js`
- `web/app/views/agentes.js` (só o aviso na aba `fila`, se preciso)
- `.docs/app-web.md`

## Passos

1. No `assignDialog`, caixa "Também pedir execução agora (vai para a fila de aprovação)", **desmarcada** por padrão, e seletor de tier ("leve"/"pesado") visível só com a caixa marcada. Só aparece quando o agente escolhido é executável (`claude, codex, gemini, opencode, agy`).
2. Salvar com a caixa marcada: depois de gravar a tarefa, `POST tasks/{id}/dispatch` com `{ agent, tier }` e **nada mais**. Sucesso: toast "Pedido enviado. Aprove em Agentes › Fila." com link `#/agentes/fila`. Erro: `z-alert` com a mensagem do servidor; a atribuição já gravada permanece (diga isso no alerta).
3. Nenhum botão "executar" fora do modal; nenhuma aprovação automática. A aprovação continua só na fila, com o diálogo existente.
4. Testes: corpo do dispatch exatamente `{agent, tier}`; caixa desmarcada não chama dispatch; agente não executável esconde a caixa.

## Critérios de aceite

- [ ] `node --test test/` passa
- [ ] `grep -n "approve" web/app/lib/assign-ui.js` vazio
- [ ] O job aparece em `#/agentes/fila` como "aguarda aprovação"

## Testes

```sh
cd /data/git/z-one/z-cockpit/web/app && node --test test/
```
