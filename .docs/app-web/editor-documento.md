---
id: cockpit.web.editor-documento
title: "App web: editor de documento (z-docedit)"
summary: "Padrão de toda tela que edita texto: barra com título e 3 botões, abas Markdown e Prévia editável, texto à esquerda e ajuda com campos à direita. Leia ao criar ou mudar tela de edição."
kind: reference
tags: [web, app, editor, zui, markdown, conhecimento, tarefas]
parent: cockpit.web
status: stable
updated: 2026-12-09
---

# App web: editor de documento (z-docedit)

## Contexto

Toda edição de texto do cockpit usa a mesma tela: o componente `z-docedit` do zui (CSS em `zui/src/components/docedit.css`, catálogo em Painéis) e os módulos `lib/doc-shell.js`, `lib/doc-editor.js` e `lib/rich-editor.js`. Hoje a usam o editor de tarefas (`lib/task-editor.js`), o editor da tela Conhecimento (`lib/kn-edit-ui.js`, modos criar e editar) e todo formulário genérico (`lib/crud.js`, sem abas nem coluna de ajuda). Leia ao criar uma tela que edita texto: ela deve parecer e se comportar igual.

## Estrutura

- **Barra:** título (editável ou não) e até três botões: **Pedir a um agente** (mexer neste texto, nunca executar a tarefa), **Salvar** e **Fechar**.
- **Caminho:** `Tarefas › projeto › nome` ou `Conhecimento › projeto › id`, no lugar do arquivo.
- **Abas:** **Markdown** (texto puro) e **Prévia** (renderizado e editável). Uma barra de formatação (H1, H2, H3, texto, listas, citação, negrito, itálico, código) age na aba aberta.
- **Corpo em duas colunas:** o texto grande à esquerda; à direita a ajuda de escrita e os campos de escolha (estado e prioridade da tarefa; validação, motivo, seções e criação guiada no Conhecimento). Em tela estreita a coluna da direita desce para baixo do texto.
- Fechar com mudança não salva pergunta antes (Esc também). Ctrl+S salva. O texto digitado nunca se perde numa falha.

## Regras da Prévia editável

O Markdown é a única fonte da verdade. A Prévia desenha blocos e escreve de volta o Markdown (`lib/rich-md.js`):

- Bloco que ninguém mexeu volta **byte a byte**: o editor guarda o texto de origem de cada bloco. Conferido com os 100+ docs do repositório: nenhum muda só por abrir a aba.
- Só se edita na Prévia o que sobrevive a desenhar, escrever e desenhar de novo com o mesmo resultado: títulos, parágrafos, listas e citações. **Tabelas, blocos de código, imagens e sintaxe fora do comum ficam à mostra e só se editam na aba Markdown** (borda tracejada).
- Quebras de linha dentro de um parágrafo são mantidas (tarefas escritas um item por linha). Dentro de item de lista, uma quebra vira espaço.
- O cabeçalho (front matter) do documento fica fora da Prévia e volta intacto.
- Texto colado ou arrastado entra só como texto simples. Sem `innerHTML`.
- Texto acima de 300 mil caracteres ou 6000 linhas não abre a Prévia (use Markdown).
- Não há botão de link na Prévia (links existentes são mantidos; para criar, use a aba Markdown).

## Como usar numa tela nova

```js
const ed = docEditor({ text, onText: (t) => { draft.body = t; } });
docWindow({ title, crumbs, tabs: ed.tabs, onTab: ed.onTab, toolbar: ed.toolbar, footer: ed.meta,
            aside: [/* ajuda e campos */], ask, primary, isDirty, confirmClose });
```

`docShell` monta o mesmo layout dentro de um elemento qualquer (a tela Conhecimento o usa dentro da janela fixa). Para um front matter, passe `split` ao `docEditor`. Testes: `test/rich-md.test.js`, `test/md-edit-ops.test.js`, `test/task-editor.test.js`, `test/kn-edit-ui.test.js`.
