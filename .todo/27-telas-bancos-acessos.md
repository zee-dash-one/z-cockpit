# 27 — Gerir: Bancos e Acessos na UI v2

Onda 2. **Modelo: haiku.** Dependências: 17. Paraleliza com 20–26, 28, 36.

## Regras desta tarefa

- Leia antes: `/data/git/z-one/z-cockpit/AGENTS.md`, `.docs/principios-ui.md`, `.docs/app-web.md` (CRUD, Bancos, Acessos).
- Edite **só** os arquivos listados. Não edite `app.css`/`lib/ui.js`/`lib/crud.js`.
- **Não commite**, não publique, não reinicie nada. **Nunca** mude o fluxo do token de agente (aparece uma vez em `secretDialog`, sai do DOM ao fechar).
- Termine com: o que mudou, o que foi verificado, o que falta; ou `ESCALAR: <motivo>`.

## Contexto

- `web/app/views/bancos.js`: tabela de bancos com `levelChip` + até 3 chips de sinalização (`flags`: "vazio: candidato a limpeza", "só metadados", "não monitorado"), idade no cabeçalho; registrar, checar, remover (digitar o nome).
- `web/app/views/acessos.js`: tabela de agentes e de concessões (chips de escopo e de ações), criar/editar/revogar agente, token de uso único, CRUD de concessões.

## Arquivos

- `web/app/views/bancos.js`
- `web/app/views/acessos.js`

## Passos

1. **Bancos**: coluna "Sinal" com **um** `status(statusOfLevel(d.level))` (motivo no `title`); nova coluna "Observação" em texto juntando as sinalizações ("vazio: candidato a limpeza · só metadados"), com ícone de aviso só para "vazio"; idade uma vez no cabeçalho (`status` com `live: true`).
2. **Acessos**: escopo e ações em texto ("projetos: z-cockpit · criar, editar"); agente revogado = `status({kind:"fail", showAge:false, words:"revogado"})`, ativo = sem marca; idade uma vez.
3. Nenhum `chip(`, `levelChip(` ou `ageBadge(` sobra.

## Critérios de aceite

- [ ] `grep -c "chip(\|levelChip(\|ageBadge(" web/app/views/bancos.js web/app/views/acessos.js` = 0 em cada
- [ ] `node --test test/` passa
- [ ] Fluxo do token de agente intacto (diff não toca `secretDialog`)

## Testes

```sh
cd /data/git/z-one/z-cockpit/web/app && node --test test/
```
