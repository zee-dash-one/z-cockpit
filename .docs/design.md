# Design da interface

Camada visual do cockpit. A especificação de origem está em `/data/temp/Telas Z-cockpit/` (fora do repositório); este documento registra só o que foi **decidido e construído** aqui.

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
| 1.3 pé | servidor: host, cpu, memória, disco, uptime, containers e link para Infra & Quotas |
| **2. Área principal** | cabeçalho e palco |
| 2.1 cabeçalho | versão à esquerda; data, hora, idioma e usuário (menu) à direita |
| Palco (`stage`) | a página escolhida, carregada no centro |
| Seções (`block`) | a divisão interna de cada tela, por enquanto só com nome e propósito |

A zona 1.3 não repete o status da coleta de cada tela: mostra o servidor e diz "sem coleta" enquanto não houver leitura.

## Navegação

Cinco rotas por hash: `#/hoje`, `#/portfolio`, `#/agentes`, `#/infra`, `#/conhecimento`. Hoje é o padrão. Sem JavaScript, só Hoje aparece — a casca não depende de script para ser lida.

## Cores

Cada seção tem uma cor de apoio, só para distinguir a estrutura. A cor não carrega informação: todo estado precisa de texto ou símbolo junto.

| Cor | Token | Uso na casca |
| --- | --- | --- |
| violeta | `--violet` | foco, listas principais, cofre |
| ciano | `--cyan` | seleção, edição, containers, runbooks |
| âmbar | `--amber` | atenção, aprovação, backup, incidente |
| verde | `--green` | saúde, bancos, busca, histórico |
| azul | `--blue` | infra, certificados, pulso |
| rosa | `--rose` | capacidade, falhas, quotas |

## Tela Hoje

Duas faixas abaixo do título.

**Herói.** O foco do projeto à esquerda e o menu dos três ativos à direita, sobre um espaço reservado para a imagem de fundo de destaque.

- Círculo com a captura do projeto como fundo; sem captura, iniciais e "captura do projeto".
- Ao lado: projeto, estágio, operação, movimento, idade dos dados e a próxima ação.
- Menu: três linhas com posição, nome, estágio e dois pontos de estado; link para o Portfólio.
- O fundo de destaque é uma moldura vazia por enquanto; recebe a imagem quando existir, sem cobrir o texto.

**Faixa de baixo.** Atenções à esquerda; agentes e contagens à direita.

- Atenções: alertas e prioridades, com gravidade, motivo, projeto e hora em cada linha.
- Agentes: execuções de hoje, aprovações pendentes e falhas recentes.
- Projetos: ativos contra o limite de três, geladeira, arquivados e total.

Nada aqui é preenchido enquanto não houver coleta; os blocos dizem "sem dados" e os números ficam em travessão.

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
