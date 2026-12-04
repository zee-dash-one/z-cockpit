# 29 — Fechamento da onda 2: CSS que faltou, documentação e limpeza

Onda 2z (depois de **todas** as tarefas 20–28 e 36). **Modelo: haiku** (sonnet se a lista de CSS for grande). Dependências: 20–28, 36.

## Regras desta tarefa

- Leia antes: `/data/git/z-one/z-cockpit/AGENTS.md`, `.docs/principios-ui.md`, `.docs/plano-ui-v2.md`, e os relatórios finais das tarefas 20–28 e 36 (seção "CSS que faltou"; a orquestradora cola no pedido).
- Edite **só** os arquivos listados. **Não** toque `AGENTS.md`, `.docs/README.md`, `.todo/README.md`.
- **Não commite**, não publique, não reinicie nada.
- Termine com: o que mudou, o que foi verificado, o que falta; ou `ESCALAR: <motivo>`.

## Arquivos

- `web/app/app.css`
- `web/app/lib/ui.js` (remover `chip`/`levelChip`/`ageBadge` **só se** nenhum arquivo os usar mais)
- `.docs/app-web.md`
- `.todo/14-app-web.md`

## Passos

1. Rode `grep -rn "chip(\|levelChip(\|ageBadge(" web/app/views web/app/lib`. Se sobrou uso, liste no relatório (não corrija views aqui). Se não sobrou, remova as três funções de `ui.js` e qualquer import morto.
2. Implemente no `app.css` o "CSS que faltou" relatado, com tokens `--z-*`, sem cor fixa.
3. Remova do `app.css` regras que ficaram sem uso por causa das mudanças (confirme com grep da classe em `web/app`).
4. `.docs/app-web.md`: atualize a tabela de estrutura (novos `lib/status-ui.js`, `lib/smart-search.js`, `lib/sections.js`, `lib/portfolio-view.js`, `lib/agents-view.js`), a seção "Rotas" (abas novas), a tabela "Tela -> endpoints" (o que cada aba busca) e a frase "Cada bloco traz selo de idade" (agora: uma indicação por bloco, `status-ui.js`). Aponte para `principios-ui.md`.
5. `.todo/14-app-web.md`: acrescente uma seção "UI v2" com os itens entregues marcados `[x]` e o que ficou para o Hil (`publish-web.sh`).
6. Rode os testes.

## Critérios de aceite

- [ ] `node --test test/` passa
- [ ] Nenhuma cor fixa nova no `app.css`
- [ ] `app-web.md` descreve as rotas e helpers novos

## Testes

```sh
cd /data/git/z-one/z-cockpit/web/app && node --test test/
```

Ao fim da onda 2, o Hil publica: `cd /data/git/z-one/z-cockpit && deploy/publish-web.sh` (a orquestradora só lembra; não roda).
