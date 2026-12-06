---
id: cockpit.design.prd.prototipo
title: "Design system: protótipo de referência (web/shell) e fontes"
summary: "Descrição da casca estática web/shell/index.html por região e tela (moldura, menus, blocos, Hoje, Portfólio, Agentes), divergências com o PRD e a lista de fontes. Leia ao comparar tela e protótipo."
kind: reference
tags: [design, prototipo, casca, fontes]
parent: cockpit.design.prd
status: draft
updated: 2026-12-06
---

# Design system: protótipo de referência (web/shell) e fontes

## Contexto

Seções 12 e 13 do PRD: o protótipo é a referência de estrutura, copy e estados vazios desta fase (HTML estático, sem build e sem API). Traz moldura, menus e atalhos, blocos, cada tela, comportamento e acessibilidade e, em [12.10](#1210-divergências-e-pendências-desta-seção), as divergências com o PRD. A versão curta da casca está em [casca](../design/casca.md). Fontes na seção 13.

## 12. Protótipo de referência (`web/shell/index.html`)

**Fato verificado.** O protótipo é a referência de estrutura, copy e estados vazios desta fase. Ele é HTML estático, sem build e sem API. O registro de decisões desta fase está em `.docs/design.md`, e este PRD o incorpora.

## 12.1 Moldura

- Duas regiões: menu à esquerda (248 px) e área principal. Altura de tela inteira (`100dvh`).
- Menu com três zonas: **topo** (marca com ponto violeta de 9 px e halo, subtítulo "central de comando"); **meio** (as cinco telas, em botões; a ativa tem fundo do painel 2, barra interna de 2 px na cor de destaque e peso 600); **pé** ("Servidor", com o chip "sem coleta" em âmbar, linhas host, cpu, memória, disco, uptime e containers, todas em travessão, e o link "ver infra & quotas →").
- Cabeçalho da área principal: à esquerda, `v0.1.0` com a palavra "casca"; à direita, data (dd/mm/aaaa), hora, menu de idioma e menu de usuário.
- Palco: padding de 22 px. Cada tela começa com título (20 px, peso 600) e uma frase de até 70 caracteres.
- Link de pular para o conteúdo, visível só com foco.

## 12.2 Menus e atalhos

- Idioma: "PT-BR ▾". Nota "Interface em português do Brasil." Opção English desabilitada, com rótulo "em breve".
- Usuário: avatar com a inicial, nome "Melchior" (escondido abaixo de 430 px). Nota: "Melchior aprova, edita e revela. MALICE e SIX só leem." Preferências desabilitada ("em breve"). Trocar usuário desabilitada ("pendente").
- Menus abrem com clique, fecham com Escape (devolvendo o foco ao botão) e com clique fora. Usam `aria-haspopup` e `aria-expanded`.
- Menus de linha (`⋯`) do Portfólio: Abrir detalhes, Ver bancos, Ver tarefas. Editar próxima ação e Arquivar projeto ficam desabilitadas com "em breve".

## 12.3 Blocos e painéis

- **Bloco** (`block`): borda esquerda de 2 px na cor de seção, fundo com 7 % da cor sobre o painel e um degradê suave no topo. Título em caixa alta, 13 px, na cor de seção. Texto em 13 px, muted. Rodapé com "· " na cor de seção e número em tabular.
- **Painel** (`panel`): mesmo tratamento, com cabeçalho (título e contagem à direita), subtítulo em 12 px e estado vazio.
- **Estado vazio:** borda tracejada, título "Sem dados" e uma frase do que vai aparecer ("Cada linha trará gravidade, motivo, projeto e hora"). É o padrão para qualquer dado que não existe ainda.
- **Chip:** pílula de 10 px em caixa alta. Variante de atenção em âmbar.

## 12.4 Hoje

- Frase da tela: "Calcular, não curar: o que merece atenção agora e qual é o próximo passo de cada projeto ativo."
- **Herói:** duas colunas (foco e menu dos ativos). Sobre ele, uma moldura tracejada reservada para o fundo de destaque, com o rótulo "fundo de destaque · sem imagem".
- **Foco:** círculo de 200 px com borda tracejada, iniciais "—" e a legenda "captura do projeto". Ao lado, eyebrow "projeto em foco", nome em 26 px, estágio, três estados (operação, movimento e dados) e a caixa tracejada "próxima ação".
- **Ativos:** título "Projetos ativos" e contagem "— de 3". Três linhas com número em círculo, nome, estágio e dois pontos de estado com rótulo "operação e movimento desconhecidos". Link "ver portfólio →".
- **Faixa de baixo:** Atenções (painel âmbar, "— itens") à esquerda; à direita, Agentes (chip "sem coleta"; execuções hoje, aprovações pendentes, falhas recentes) e Projetos (ativos, na geladeira, arquivados, total).
- Rodapé: "Casca visual. Nenhum coletor rodando; nenhum número foi inventado."

## 12.5 Portfólio

- Frase: "Todos os projetos, com o detalhe do escolhido acima e as ações de cada linha à direita."
- **Detalhe** (violeta): eyebrow "projeto selecionado", nome em 22 px com reticências, "estágio — · ativo —", e grade de seis campos (remote, caminho, tamanho, última atividade, operação, movimento). Nota: "Repositório, site e cofre aparecem quando houver dados."
- **Ao lado:** Bancos do projeto (verde, "— de —") e Tarefas (azul, "— abertas"), cada um com estado vazio.
- **Lista:** colunas de 24 px (número), nome (1,4 fr), estágio (80 px), ativo (54 px), saúde (72 px), próxima ação (1 fr) e ação (32 px). Linha selecionada: borda acentuada, barra interna e fundo tingido. Clicar seleciona a linha; nada é executado.
- Abaixo de 980 px, cada linha vira duas faixas, com rótulo em caixa alta ao lado de cada valor. O cabeçalho da lista some.

## 12.6 Agentes de IA

- Frase: "Os agentes à esquerda, com nome, apelido e uso da cota. À direita, a sessão com as urgências e as listas de todos eles."
- **Esquerda:** um cartão por agente. Avatar de 52 px com borda tracejada e título "Imagem do agente". Nome em 19 px, estado em caixa alta pequena, apelido, linha de uso (pílula `/usage` em mono, seguida de usado, limite, resta, renova e mensalidade) e metadados (modelo, janela de cota, última execução).
- **Direita:** painel "Sessão" (chip "todos os agentes"), com "3 mais urgentes" (cada item com marcador lateral colorido, rótulo 1º/2º/3º, texto com detalhe e hora). Abaixo, cinco abas: Execuções, Aprovações pendentes, Erros, Logs e Histórico. As abas usam o padrão de abas ARIA, com setas, Home e End.
- Textos vazios por aba: Execuções ("quem rodou, quando, com qual modelo, duração e resultado"); Aprovações ("pedido, alvo, efeitos, risco e validade; aprovar exige inspeção e é ato do melchior"); Erros ("falha, agente, tentativa e atalho para o log"); Logs ("trechos recentes, com hora, agente e origem"); Histórico ("conversas anteriores, por agente e por projeto").
- Nota fixa: "As listas são de leitura. Aprovar continua sendo ato do melchior, com inspeção antes."

## 12.7 Infra & Quotas e Conhecimento

- **Infra:** grade de blocos, cada um com a própria cor de seção: Host, Containers, Bancos SQLite, Backups, Certificados, Quotas de IA e Cofre. Todos com "sem coleta", exceto o Cofre, que tem "sem dados · fase 2".
- **Conhecimento:** grade com Decisões (bloco largo), Runbooks, Incidentes e Busca, todos com "sem dados".

## 12.8 Comportamento e acessibilidade

- Navegação por hash, com cinco rotas. Hoje é a padrão, e rota desconhecida cai em Hoje. O título da aba muda para "z-cockpit · <tela>".
- Foco visível em todos os controles (contorno de 2 px). Abas e menus com teclado completo.
- Movimento: `prefers-reduced-motion` desliga transições e animações.
- Pontos de quebra: 1300, 1150, 980, 860 e 430 px. Abaixo de 860 px, a moldura empilha: menu vira faixa no topo, telas viram botões que quebram em linha, o bloco do servidor fica só com o cabeçalho e não há rolagem horizontal.

## 12.9 Regras desta fase (de `.docs/design.md`)

- Sem imagens: nem captura de projeto, nem fundo, nem textura.
- Sem porcentagem. Número só quando houver métrica real, denominador e origem. Senão, travessão.
- Sem dado inventado. Blocos dizem "sem dados" ou "sem coleta".
- Número permitido quando é contagem observável (ativos contra o limite de três, pendências, horário).
- Sem animação obrigatória.

## 12.10 Divergências e pendências desta seção

- **PENDÊNCIA — Agentes:** `design.md` descreve três números (estado, pendências e falhas), quatro menus resumidos e alternância entre lista e cartões, salva no navegador. O protótipo tem "3 mais urgentes", cinco abas e nenhuma alternância. **Qual vale?**
- **RESOLVIDO — Cor de seção:** o protótipo usa um tom só (violeta). Os seis tons anteriores foram aposentados. Ver seções 4.3 e 11.1.
- **PENDÊNCIA — Fase atual x alvo:** a especificação pede captura de projeto, fundo e textura. `design.md` proíbe tudo isso nesta fase. Este PRD trata como fase atual o que `design.md` diz, e como alvo o que a especificação pede.
- **DIVERGÊNCIA DE IMPLEMENTAÇÃO:** `web/src` (SPA, commit `373b5e1`) foi construído a partir da especificação, não do protótipo. Tem trilho lateral, anel de foco e três layouts de projetos ativos, mas não tem as abas, o menu de linha, os blocos de infraestrutura nem a sessão de agentes do protótipo. Alinhar é trabalho a fazer, depois da decisão de 12.10 sobre agentes.

## 13. Fontes

1. `/data/temp/Telas Z-cockpit/z-cockpit-especificacao.md` — especificação de arquitetura visual e funcional, 12 seções.
2. `/data/temp/Telas Z-cockpit/z-cockpit-especificacao.pdf` — mesma especificação, 7 páginas, com apêndice de componentes e paleta proposta. Texto lido integralmente; a paleta do apêndice é a usada neste PRD.
3. `/data/temp/Telas Z-cockpit/Tela conceitual Cockpit.png` — imagem de referência da tela Hoje.
4. `/data/temp/Telas Z-cockpit/Anatomia da tela Cockpit.png` — SVG em texto com as regiões da tela. Extensão enganosa.
5. `/data/git/z-one/z-cockpit/web/shell/index.html` — protótipo HTML da casca, com todas as telas. Ver seção 12.
6. `/data/git/z-one/z-cockpit/.docs/design.md` — registro das decisões da casca e das regras desta fase. Ver seção 12.9.

Apoio no repo: `.docs/glossario.md`, `.docs/api.md`.
