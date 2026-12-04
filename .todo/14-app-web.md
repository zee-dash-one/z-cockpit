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

## CRUD (Gerir)

- [x] Tarefas: criar, editar, mudar estado, aprovar; filtros projeto/estado/origem
- [x] Mudanças: registrar mudança e resumo
- [x] PRDs: listar versões, criar, tornar vigente, substituir, ler como texto
- [x] Bancos: registrar (full/metadata), pedir check, remover do registro
- [x] Acessos: agentes (criar, editar, revogar, token de uso único) e concessões (criar, editar, revogar)
- [x] Eventos: registrar e resolver (em Conhecimento)
- [x] Portfólio: próxima ação, ativo e estágio
- [x] Selos de Infra separam saúde de frescor; coluna Saúde do Portfólio quebra linha (1440 e 1024 px)
- [x] Prova do ciclo criar, editar, apagar numa API temporária (banco em /tmp, auth stub, porta alta) via Chromium/CDP
- [ ] Hil: testar as escritas logado na produção
- [ ] Hil: decidir se projetos podem ser criados/removidos pela UI (a API não tem POST/DELETE de projeto)

## Verificação

- [x] `node --test web/app/test/` (52 testes)
- [x] Suíte Python (886)
- [x] Chromium headless: as seis telas com dado real, sem erro de console, sem "undefined"
- [x] Dado hostil (HTML, ANSI, NUL) só vira texto, no `dom.js` e na página
- [x] Escrita sem sessão leva ao login com `?next=`
- [ ] Hil: testar escritas logado (próxima ação, ativo, aprovar/rejeitar, criar job, resolver incidente)
- [ ] Hil: decidir a troca do `/cockpit/` para este front
