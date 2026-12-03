# 14 - App web conectado à API (`web/app/`)

Estado: construído; falta o Hil testar as escritas logado e decidir a troca do `/cockpit/`. Documentação: [`.docs/app-web.md`](../.docs/app-web.md).

## Telas

- [x] Casca: sidebar, topo, sessão (`mountSession`), roteador por hash, carregando/erro/vazio, atualização a cada 60 s
- [x] Hoje: orbit com dados reais, avisos, atenções, aprovações, carga cognitiva, incidentes
- [x] Portfólio: tabela (ordenar, filtrar, paginar) e detalhe (próxima ação inline, ativo, RAG por eixo, bancos, tarefas, memória, PRDs)
- [x] Agentes: execuções, falhas 24h, cota por agente (faixas do servidor), fila de jobs, modelos, agentes e concessões
- [x] Agentes: aprovar/rejeitar job com 428 e diálogo de confirmação dupla; tarefa proposta
- [x] Infra: host, serviços, backups, certificados, cotas, docker, bancos, coletores, "não monitorado"
- [x] Conhecimento: índice com filtros, incidentes e eventos, resolver incidente
- [x] Configuração: links e faixas efetivas
- [x] `deploy/publish-web.sh` (zui via `ZUI_DIST` ou locais conhecidos)

## Verificação

- [x] `node --test web/app/test/` (40 testes)
- [x] Suíte Python (886)
- [x] Chromium headless: as seis telas com dado real, sem erro de console, sem "undefined"
- [x] Dado hostil (HTML, ANSI, NUL) só vira texto, no `dom.js` e na página
- [x] Escrita sem sessão leva ao login com `?next=`
- [ ] Hil: testar escritas logado (próxima ação, ativo, aprovar/rejeitar, criar job, resolver incidente)
- [ ] Hil: decidir a troca do `/cockpit/` para este front
