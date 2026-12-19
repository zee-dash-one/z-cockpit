---
id: cockpit.web.fluxo-projeto
title: "App web: fluxo de projeto (criar, executar, aprovar)"
summary: "Projeto pelo Portfólio: Novo projeto, sequência 01-03, pasta preparada pelo executor, Executar com OpenCode e Aprovar. Leia ao mexer em api_projects, scaffold ou runner."
kind: reference
tags: [web, app, projetos, opencode, tarefas]
parent: cockpit.web
status: stable
updated: 2026-12-18
---

# App web: fluxo de projeto (criar, executar, aprovar)

## Contexto

Tudo pela tela `#/portfolio`, sem shell. Segurança deliberadamente simples nesta fase (decisão do Hil em
07/12/2026: primeiro confirmar conceito e uso; endurecer depois). Pendências de segurança no fim.

## Passo a passo do Hil

1. **Novo projeto** (botão no topo do Portfólio): nome (a pasta nova sai dele) ou uma pasta existente sem cadastro;
   tipo; "Já deixar ativo" e, com 3 ativos, qual sai. `POST /api/projects` (só o `hil`).
2. **Ativar** um projeto do parking lot: botão na linha. Com 3 ativos, uma escolha de qual sai (duas `PATCH`).
   Desativar sempre devolve ao parking lot.
3. **Próximo passo** (painel na página do projeto): mostra a tarefa da vez (aberta e com dependências feitas: primeiro a que está rodando ou cuja
   última execução falhou, senão a de menor código),
   o estado da pasta e o da última execução. **Executar com OpenCode** cria o job; **Aprovar execução** aparece ali
   mesmo. O executor pega em até 1 minuto.
4. Propostas de tarefa feitas por agente sem permissão de criar aparecem no mesmo painel, com **Aprovar** e **Descartar**.

## Mudar um documento

No leitor do Conhecimento (`#/conhecimento/<id>?projeto=<slug>`), dois caminhos, ambos só com a sessão do `hil`:

- **Editar**: você mesmo, pela gestão dos docs. Vale para qualquer projeto cadastrado (`COCKPIT_DOCS_WRITE_REPOS=*`,
  desde 08/12/2026).
- **Pedir a um agente**: abre o módulo abaixo, já com o documento e a seção no contexto.

## Pedir a um agente (módulo)

Janela no canto inferior direito, sem travar a tela, aberta pelo leitor do Conhecimento e pelo Próximo passo do projeto.
Leva o contexto de onde foi chamada (itens removíveis), o agente e o texto do pedido. Três modos: **aprovar e executar
agora** (padrão), **só registrar a tarefa** ou **agendar** (até 90 dias; agendar já aprova). Código: `lib/agent-ask.js`
(contexto e tarefa, puro) e `lib/ask-panel.js` (janela). Novo lugar que chama: uma função `*Context()` e `askAgent()`.

Agendamento: `jobs.not_before` (`POST /api/tasks/{id}/dispatch` com `not_before` em UTC); o executor só pega a partir
da hora, e `POST /api/jobs/{id}/reject` cancela um agendado que não começou.

## MALICE como executora

`docker exec malice-hermes ... hermes chat --oneshot`. O container não vê os arquivos: o pedido leva o texto da tarefa
e ela trabalha no servidor por SSH, faz commit e `git push`. Sucesso só com a última linha `RESULTADO: OK`.
Só roda a pedido do Hil: fora de rotinas, regras de aviso e permissão automática (`jobs_core.AGENTS`).

## Acompanhar uma execução

Todo pedido (Pedir a um agente, Próximo passo, atribuição, Aprovar na Fila) abre um card na pilha da borda direita
(`#watch`) que **não some sozinho** e se atualiza a cada 3 s por `GET /api/jobs/{id}` e, quando há tarefa,
`GET /api/tasks/{id}`: enviando → aguardando aprovação → na fila → em execução → execução encerrada com próximos
passos, tarefa concluída, ou falha. Cada card diz o que aconteceu e a ação disponível. Tem **Fechar**, **Ver tarefa**
(texto, situação e fim do erro) e, conforme o estado, **Aprovar execução**, **Verificar entrega e retomar** (o clique
já aprova) ou **Atualizar documento**. A pilha inteira recolhe no botão estreito da borda; a aba mostra a quantidade
e um clique restaura os cards. Recolher não fecha o acompanhamento nem dispara execução nova; cards ocultos saem do
teclado (`inert`) e não recebem clique. O recolhido fica em `localStorage` (`cockpit.jobs.stack`). Os cards voltam
depois de recarregar a página (`cockpit.jobs.watch`). Código: `lib/job-progress.js`, `job-watch.js`, `job-toast.js`.

Quando o relatório traz `actions` (ações fixas derivadas pelo servidor dos commits da execução), o card, o diálogo
do relatório e o diálogo da tarefa mostram cada ação com rótulo, alvo, commit e efeito; indisponível aparece com o
motivo e botão desligado. O botão único cria o job da ação (`POST /api/jobs/{id}/actions/{action_id}`), responde à
confirmação dupla (428 + `confirm_token`) e acompanha o job criado num card novo na pilha. Ação com job
`requested`/`approved`/`running`/`done` só mostra o estado e não pede de novo; falha mostra o erro e deixa tentar
novamente. Código: `lib/delivery-actions-ui.js` e `lib/run-report-ui.js`.

Em `#/agentes/fila`, a última execução falha de cada tarefa tem **Executar de novo**.

Limite: não há saída do agente ao vivo (o log só é gravado no fim e é `0600`).

## Sequência padrão

Todo projeto novo nasce com `01 Brainstorming` → `02 PRD` → `03 Plano de tarefas` (`api_projects.SEQUENCE`).
O 03 cria as tarefas de construção no cockpit (códigos a partir de `10`, com `depends_on`). Se a pasta já tem
`.todo/`, o 03 converte esses arquivos em tarefas e arquiva a pasta em `.todo/.done/`: o cockpit fica como lista única.

## O que o executor faz

- Antes da primeira execução de um projeto **cadastrado**, `scaffold.ensure_project` cria o que falta: pasta, `git init`,
  `AGENTS.md` (como trabalhar e como falar com a API), `.gitignore`, `.docs/INDEX.md` e o `zk`. Nunca sobrescreve.
  Slug não cadastrado nunca ganha pasta.
- OpenCode roda sem tela: `opencode run --standalone --auto --archived -m <modelo> "<pedido>"` na pasta do projeto, 15 minutos no máximo.
- Grok Build roda sem tela: `grok --always-approve --sandbox disabled -p "<pedido>"` (`COCKPIT_GROK`). O sandbox fica
  desligado para o `grok usage` conseguir gravar o estado em `~/.grok`. O executor continua sem `sudo`. Como a MALICE,
  só executa quando o Hil pede.
- Modelos (gratuitos do OpenCode): `opencode/deepseek-v4.1-flash-free` e, de reserva, `opencode/hy4-flash-free`
  (`COCKPIT_OPENCODE_MODELS`, separados por vírgula). A reserva só entra quando o OpenCode termina em `Error:`; os dois
  dividem os 15 minutos. O que o primeiro modelo já tiver gravado na pasta permanece.
- Ao começar, a tarefa vira `em_andamento`; ao terminar sem erro, `feita` (o agente não precisa de permissão para isso).
  Falhou ou foi interrompido: a tarefa volta para `aberta`.

## Pendências de segurança (para a fase seguinte)

- A MALICE entra no servidor por SSH como `melchior`, com `sudo` sem senha e chave sem restrição; as regras de não
  reiniciar nem apagar vão só no texto do pedido. Investigação de alertas espera decidir como limitar isso.

- `--auto` aprova toda ferramenta do OpenCode dentro da pasta, inclusive comandos de shell.
- O token do OpenCode tem permissão de criar tarefas em qualquer projeto (por isso o plano entra como `aberta`, não proposta).
- Aprovação ainda é uma a uma pelo Hil; não há permissão automática ligada.
- O executor de docs pode gravar em toda a base `/data/git/z-one` (drop-in `todos-projetos.conf`).
