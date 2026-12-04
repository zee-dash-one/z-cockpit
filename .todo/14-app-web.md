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

## Atualização ao vivo

- [x] Agendador central (`lib/refresh.js`, `lib/config.js`): 5 s em Hoje, Infra e Agentes; 30 s nas demais; piso de 2 s
- [x] Só com aba visível, rota ativa e online; busca imediata ao voltar se o dado estiver velho; `AbortController`; sem sobreposição
- [x] Recuo 5 a 60 s com jitter, faixa de erro, dado antigo escurecido
- [x] Pula o ciclo com diálogo, campo em foco, seleção ou botão ocupado; atualiza no lugar; orbit só com JSON mudado
- [x] Indicador no cabeçalho; 20 testes do agendador com relógio falso
- [x] Prova no Chromium: 4 ciclos em 20 s visível, 0 requisições oculto, busca imediata ao voltar
- [ ] Hil/backend: o coletor `infra` mede a cada 60 s; 5 s no front não dá número novo a cada ciclo

## Infra & Quotas e InfraPulse

- [x] Card "Infraestrutura" no Hoje (`/api/infra/summary`): estado, nível (só com estado ok), motivo, idade; links por seção
- [x] Página renomeada para "Infra & Quotas" (`#/infra`, alias `#/infra-quotas`), índice e âncoras com foco no título
- [x] Quotas completas por agente, janelas de cota x limite, faixa do usuário, filtro e ordem
- [x] Quotas: filtros consertados (redesenho local, estado em sessionStorage), busca inteligente com aliases/typo, cards com 3 meters nativos + números, página de detalhe `#/infra/quotas/<agente>` com z-meter, uma indicação de coleta por card
- [x] Rede: Tailscale, alvos de sonda e CRUD (adicionar, editar, ligar/desligar, checar agora, remover); validação espelhando o servidor
- [x] Certificados (vazio explicado), Bancos e Backup (resumo e link)
- [x] Prova na API temporária: criar tcp e dns, editar, desligar, checar, remover, 409, 422 por campo, 403, limite de 20
- [x] Infra & Quotas: dashboard simples (alertas + cartões) e abas que carregam página própria (`#/infra/<aba>`), foco no título ao trocar de aba, cada aba busca só seus dados
- [x] Dashboard do Infra: card expansível "Sonda" (um item por alvo, bolinha com texto acessível, estado aberto lembrado em sessionStorage)
- [x] Tráfego de rede: seção com gráfico SVG na aba Rede (15 min/1 h/24 h/7 d), cartão com sparkline no dashboard, degradação com 404
- [x] Tráfego v2: gráficos menores em 2 colunas, lista com ícones (atual/pico/média), escalas 30 s/5 min/15 min/1 h (24 h/7 d separadas), animação a 500 ms com atraso de 15 s por interpolação, explicação em app-web.md
- [x] Gráfico de tráfego legível: espelhado (entrada acima, saída abaixo), linhas finas e áreas translúcidas, escala 1/2/5 estável, marcador atual, pico pontilhado, cursor vertical
- [x] Tráfego: hover exato (matriz do SVG), troca de escala instantânea, cartão Rede (geral) com números dos alvos
- [x] Card Sonda em 2 colunas (1 no celular), foco por dentro
- [ ] Hil: reiniciar a API para o tráfego aparecer com dado real (rota, amostrador e coletor `trafego`)
- [ ] Hil: testar o CRUD de alvos logado na produção
- [ ] Hil/backend: rota para cadastrar links https (certificados) ainda não existe

## Turbo Watcher e padrões de gráficos

- [x] Rota `GET /api/infra/turbo` + amostrador de 1 s sob demanda (concessão de 15 s) e testes blue/red
- [x] Modal Turbo em canvas (`lib/turbo.js`, `lib/turbo-ui.js`), botão no dashboard de Infra e na aba Rede
- [x] Dois cartões de largura dupla no dashboard ("Tráfego Físico" e "Tráfego Tailscale") no padrão espelhado
- [x] Norma [padroes-graficos.md](../.docs/padroes-graficos.md): todo gráfico temporal segue o padrão espelhado até o Hil pedir outro
- [ ] Hil: reiniciar a API para a rota `/api/infra/turbo` e o amostrador de 1 s passarem a existir

## Verificação

- [x] `node --test web/app/test/` (125 testes)
- [x] Suíte Python (1246)
- [x] Chromium headless: as seis telas com dado real, sem erro de console, sem "undefined"
- [x] Dado hostil (HTML, ANSI, NUL) só vira texto, no `dom.js` e na página
- [x] Escrita sem sessão leva ao login com `?next=`
- [ ] Hil: testar escritas logado (próxima ação, ativo, aprovar/rejeitar, criar job, resolver incidente)
- [ ] Hil: decidir a troca do `/cockpit/` para este front

## UI v2

- [x] Princípios e plano: [principios-ui.md](../.docs/principios-ui.md), [plano-ui-v2.md](../.docs/plano-ui-v2.md)
- [x] `lib/status-ui.js`: estado único (ícone + cor + tempo), contador de bloco, sem chips de categoria (tarefa 17)
- [x] `lib/smart-search.js` (busca genérica) e `lib/sections.js` + roteador com abas e detalhe (tarefas 18, 19)
- [x] Telas: Hoje, Infra, Portfólio e projeto, Agentes, Conhecimento, Configuração, Tarefas/Memória/PRDs, Bancos/Acessos, Login, OpenCode no front (tarefas 20 a 28 e 36)
- [x] Fechamento (tarefa 29): CSS de `.app-numcard`, `.app-agent-card`, `.app-card`, valores da Configuração, `.qa-detail-when`; regras mortas removidas; `levelChip` e `ageBadge` saíram de `lib/ui.js` (`chip` fica: `app.js` ainda o usa no selo do topo)
- [ ] Hil: publicar com `deploy/publish-web.sh` (`cd /data/git/z-one/z-cockpit && deploy/publish-web.sh`)
- [ ] Hil: conferir as telas no navegador depois de publicar
