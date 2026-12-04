# 22 — Portfólio (lista em cartões + tabela) e projeto com abas

Onda 2. **Modelo: sonnet.** Dependências: 17, 18, 19. Paraleliza com 20, 21, 23–28, 36.

## Regras desta tarefa

- Leia antes: `/data/git/z-one/z-cockpit/AGENTS.md`, `.docs/principios-ui.md`, `.docs/plano-ui-v2.md` (seção 3, linhas Portfólio e Projeto), `.docs/app-web.md` (Portfólio, CRUD).
- Edite **só** os arquivos listados. **Não edite** `app.css`/`lib/ui.js` (anote "CSS que faltou").
- **Não commite**, não publique, não reinicie nada.
- Termine com: o que mudou, o que foi verificado, o que falta; ou `ESCALAR: <motivo>`.

## Contexto

`web/app/views/portfolio.js` tem a tabela de projetos (estágio, situação, saúde com `levelChip`) e o detalhe `#/portfolio/<slug>` com: cabeçalho de 3 chips, painel "Próxima ação" (edita `next_action` ao sair do campo, interruptor ativo, estágio), Saúde (RAG por eixo), Bancos, Tarefas, Memória, PRDs, tudo numa página. A tarefa 19 criou `route.section` para `#/portfolio/<slug>/<aba>` com abas `tarefas, saude, bancos, memoria, prds`. Leituras de cada parte: `projects`, `databases`, `tasks?project=`, `projects/{slug}/changes`, `projects/{slug}/docs?status=vigente`, `agent/context?project=`. Escrita: `PATCH projects/{slug}` (`next_action`, `is_active`, `stage`).

## Arquivos

- `web/app/views/portfolio.js`
- criar `web/app/lib/portfolio-view.js` (lógica pura: ordenação, termos de busca, contadores do resumo) e `web/app/test/portfolio-view.test.js`

## Passos

1. **Lista** (`#/portfolio`):
   - topo: cartões de número (ativos com aviso se > 3 — a regra dos 3 —, parking lot, projetos com saúde amarela/vermelha, sem dado);
   - "Ativos": grade `.app-grid-cards`, um cartão por projeto ativo: nome (link), `status(statusOfLevel(p.rag))` com o motivo em `title`, próxima ação (texto), idade do último commit em texto. Deixe um espaço de ação vazio com `data-slot="assign"` (a tarefa 31 põe o botão "Atribuir tarefa");
   - "Parking lot": tabela (`dataTable`) com busca inteligente (`smart-search.js`: termos = nome, slug, estágio, palavra da saúde e aliases de `STATE_TERMS`), estado da busca em `sessionStorage` (`makeViewStore("cockpit.portfolio.view", ...)`), `/` foca;
   - cortar: chips de estágio e situação (viram texto/coluna), `levelChip` → `status`.
2. **Detalhe** (`#/portfolio/<slug>`, `section=null`): resumo com "Próxima ação" (mesma edição, mesmo comportamento de salvar ao sair; o "salvo" vira texto `role=status` que some em 3 s), ativo, estágio, **um** status de saúde, contadores-link (tarefas abertas → aba `tarefas`, propostas, bancos com problema → aba `bancos`, PRDs vigentes → aba `prds`, mudanças recentes → aba `memoria`) e `data-slot="assign"` para a tarefa 31. Busque só o que o resumo usa (`projects`, `tasks?project=`, `databases`).
3. **Abas** (`#/portfolio/<slug>/<aba>`): barra de abas (links), botão "Voltar para o projeto" (`.app-back`), e só o bloco da aba, buscando só os seus dados: `tarefas` (lista aberta, estado com `flowState`), `saude` (eixos RAG com `status(statusOfLevel())`, motivo em texto), `bancos`, `memoria` (últimas mudanças + link para `#/memoria/<slug>`), `prds` (vigentes + link para `#/prds/<slug>`). `load(route)` decide o que buscar pela `route.section`.
4. Nenhum `chip(`, `levelChip(` ou `ageBadge(` sobra no arquivo.
5. Testes puros: contadores do resumo, termos da busca, ordenação dos ativos (pior saúde primeiro, depois nome).

## Critérios de aceite

- [ ] `grep -c "chip(\|levelChip(\|ageBadge(" web/app/views/portfolio.js` = 0
- [ ] `node --test test/` passa
- [ ] Editar a próxima ação continua salvando ao sair do campo (código do `nextActionPanel` preservado)
- [ ] Aba inválida mostra o resumo; slug desconhecido mostra "Projeto não encontrado" com link para a lista

## Testes

```sh
cd /data/git/z-one/z-cockpit/web/app && node --test test/
```
