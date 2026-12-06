---
id: cockpit.design.casca
title: "Design da interface: casca visual construída"
summary: "Casca estática web/shell: regiões, navegação por hash, cores e telas Hoje, Portfólio e Agentes, regras desta fase e o que fica para depois. Leia ao mexer na casca ou conferir o já decidido."
kind: reference
tags: [design, casca, navegacao, telas]
parent: cockpit.design
status: stable
updated: 2026-12-06
---

# Design da interface: casca visual

## Contexto

Camada visual do cockpit. A especificação de origem está em `/data/temp/Telas Z-cockpit/` (fora do repositório); este documento registra só o que foi **decidido e construído** aqui.

Casca estática construída (`web/shell/index.html`, publicada em `/cockpit/`): regiões, navegação por hash, cores, as telas Hoje, Portfólio e Agentes de IA, regras desta fase e o que fica para depois. Leia ao mexer na casca ou ao conferir o que já foi decidido e construído. Paleta e tokens em [PRD, fundamentos](../prd-design-system/fundamentos.md); a descrição longa do protótipo em [PRD, protótipo](../prd-design-system/prototipo.md).

## Estado atual: casca

`web/shell/index.html` — uma página estática, sem build e sem API. É o que o nginx serve em `/cockpit/` (cópia em `/opt/data/z-cockpit/www/index.html`).

O objetivo desta casca é validar a moldura, a navegação e a divisão das telas antes de ligar qualquer dado.

## Regiões

Duas regiões: menu à esquerda, área principal à direita.

| Região | Papel |
| --- | --- |
| **1. Menu esquerdo** | coluna inteira, três zonas |
| 1.1 topo | título e subtítulo |
| 1.2 meio (cresce) | as cinco telas; a ativa fica marcada e é a única com contorno |
| 1.3 pé | infraestrutura: rede, backup, bancos e certificados, com estado, e link para Infra & Quotas |
| **2. Área principal** | cabeçalho e palco |
| 2.1 cabeçalho | versão à esquerda; data, hora, idioma e usuário (menu) à direita |
| Palco (`stage`) | a página escolhida, carregada no centro |
| Seções (`block`) | a divisão interna de cada tela, por enquanto só com nome e propósito |

A zona 1.3 segue a referência: mostra a infraestrutura e diz "sem coleta" enquanto não houver leitura. Host, cpu, memória, disco e containers ficam na tela Infra & Quotas.

## Navegação

Cinco rotas por hash: `#/hoje`, `#/portfolio`, `#/agentes`, `#/infra`, `#/conhecimento`. Hoje é o padrão. Sem JavaScript, só Hoje aparece — a casca não depende de script para ser lida.

## Cores e linguagem visual

Paleta da especificação (ver `.docs/prd-design-system.md`, seção 4.3). Uma cor de apoio só, o lilás de foco (`--focus`). Cor de estado (saudável, atenção, falha, desconhecido) aparece só quando há estado, sempre com texto ou símbolo. As seis cores de seção da primeira casca foram aposentadas.

A linguagem visual segue a `Tela conceitual Cockpit.png`: tipografia mono em toda a casca, curvas finas no fundo, menu com trilha e ícones, núcleo de foco com arcos luminosos, cartões chanfrados e seções com contorno orgânico. Detalhes no PRD, seção 5.4.

## Tela Hoje

Segue a `Tela conceitual Cockpit.png`, sem imagens.

**Herói, três colunas.**

- **Núcleo de foco:** anel com arcos luminosos; dentro, "projeto (foco)", nome, estágio, operação e movimento em segmentos, e a próxima ação em pílula. Sem projeto, o nome diz "sem foco".
- **Projetos ativos (—/3):** três cartões chanfrados com ícone, nome, indicador em segmentos e "op — | mov —". Uma linha com ponto liga o núcleo ao cartão em foco. Link "ver portfólio →".
- **Camada de fundo personalizável:** moldura com cantos e ícone de imagem, e o texto explicando que nesta fase não há imagem.

**Faixa de baixo.** Atenções de hoje à esquerda; à direita, agentes pendentes (com Aprovar e Recusar desabilitados) e a regra dos três ("ativos: —/3 | na geladeira: —").

Nada é preenchido enquanto não houver coleta: os nomes ficam em travessão, os segmentos vazios e os botões desabilitados.

## Tela Portfólio

**Detalhe do projeto escolhido.** À esquerda, nome, estágio, ativo, remote, caminho, tamanho, última atividade, operação, movimento e próxima ação. À direita, dois painéis: bancos do projeto (mecanismo, tamanho, integridade e idade) e tarefas (título, dono, prazo e estado).

**Lista de projetos.** Abaixo, uma linha por projeto com nome, estágio, ativo, saúde e próxima ação. O botão `⋯` à direita abre o menu da linha: abrir detalhes, ver bancos e ver tarefas; editar próxima ação e arquivar ficam desabilitados até existir escrita.

Selecionar uma linha só destaca a linha e alimenta o painel de detalhe; nada é executado. Em telas estreitas as linhas viram duas faixas, com rótulo ao lado de cada valor.

## Tela Agentes de IA

Um cartão por agente, com alternância entre **lista** e **cartões** no topo da página (a escolha fica salva no navegador).

- **Esquerda:** imagem do agente (moldura tracejada enquanto não houver), nome, apelido e a linha `/usage` com usado, limite, resta, renova e mensalidade. Abaixo, modelo, janela de cota e última execução.
- **Direita:** os três números principais — estado, pendências e falhas — e quatro menus resumidos: execuções, aprovações pendentes, erros e logs, histórico. Cada linha traz só a contagem; a lista completa abre quando houver dados.
- **Lista:** um agente por faixa, com a coluna direita separada por uma linha vertical.
- **Cartões:** grade de duas colunas em telas largas; a coluna direita desce para baixo do agente com uma linha horizontal.
- Em telas estreitas o cartão empilha e os quatro menus ficam em duas colunas.

Nada é executado a partir desta tela: os menus são atalhos de leitura. Aprovar continua sendo ato do `melchior`, com inspeção antes.

## Regras desta fase

- **Sem imagens.** Nem captura de projeto, nem fundo, nem textura.
- **Sem porcentagem.** Barra e número só quando existir métrica real, denominador e origem. Enquanto não existir, traço (`—`).
- **Sem dado inventado.** Nenhum bloco mostra valor: todos dizem "sem dados" ou "sem coleta".
- **Números são permitidos** quando são contagem observável (ativos contra o limite de três, pendências, horário).
- **Sem animação** obrigatória; `prefers-reduced-motion` desliga o que houver.
- **Tela estreita** empilha: o menu vira uma faixa no topo, a lista de telas quebra em linhas, o bloco do servidor fica só com o cabeçalho ("Servidor · sem coleta"), as seções ficam em uma coluna e não há rolagem horizontal.

## O que fica para depois

- Controlador de foco e núcleo com projeto real (Hoje).
- Superfície de inspeção (`DetailSurface`) para aprovações e detalhes.
- Lista de projetos com edição em linha e regra dos três de verdade.
- Percentual, imagem de projeto, fundo personalizável e geometria decorativa — só após decisão explícita e com dado que sustente.
