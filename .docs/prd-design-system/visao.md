---
id: cockpit.design.prd.visao
title: "Design system: visão, escopo e princípios visuais"
summary: "Status e rótulos do PRD, quem usa, problema, objetivo, escopo e os nove princípios visuais. Leia primeiro, antes de qualquer decisão de cor, forma ou componente."
kind: reference
tags: [design, prd, principios, escopo]
parent: cockpit.design.prd
status: draft
updated: 2026-12-06
---

# Design system: visão, escopo e princípios visuais

## Contexto

Ponto de partida do PRD do design system: o que o documento é (rascunho para decisão do Hil, de 01/12/2026), o que significam os rótulos VERIFICADO, DECISÃO, PENDÊNCIA e PROPOSTA, para quem o cockpit é feito, o que entra e o que fica fora do escopo e os nove princípios visuais. Leia antes dos demais nós do PRD; os valores concretos estão em [fundamentos](fundamentos.md).

## Status e rótulos

Status: rascunho para decisão do Hil. Data: 01/12/2026.

Rótulos usados neste documento:

- **VERIFICADO**: está nas fontes (seção 12) ou nos arquivos do repo.
- **DECISÃO**: já tomada pelo Hil.
- **PENDÊNCIA**: não decidida. Não implementar antes da decisão.
- **PROPOSTA**: valor ou regra sugerida neste PRD, sem fonte. Precisa de validação.

Nota sobre as fontes: o texto do PDF da especificação não pôde ser extraído neste ambiente (sem leitor de PDF). A paleta do PDF foi tomada do pedido do Hil. Os componentes `ProjectPreview`, `NextActionEditor` e `FreshnessIndicator` não aparecem na lista da seção 9 do `.md`. Foram descritos a partir do comportamento da especificação (seções 4 e 6). Conferir contra o apêndice do PDF.

## 1. Visão e público

### Quem usa

- **VERIFICADO** O Hil, dono de tudo. Usa o cockpit como central de comando pessoal do homelab (spec 1; glossário).
- **VERIFICADO** Agentes cadastrados leem o cockpit pela API. Agentes leitores não aprovam nem obtêm segredos (spec 5). Agentes não usam a interface visual.

### Problema

- **VERIFICADO** Decidir o que fazer agora e qual é a próxima ação. Não ler relatórios (spec 1).
- O estado do homelab, dos projetos e dos agentes está espalhado. O cockpit reúne e mostra o que exige decisão.

### Objetivo do design system

Dar um vocabulário único de cor, tipo, forma, componente e estado. Assim, toda tela diz a mesma coisa do mesmo jeito. O design system cobre as cinco telas da especificação e deve servir à SPA, ao portal e a qualquer outra plataforma.

- **DECISÃO** (memória do Hil): o que vale no app do PC vale na web/PWA e em qualquer outra plataforma. Os tokens e componentes são definidos sem depender de stack.

### Princípios do produto

1. O Hil decide. A interface propõe, nunca executa sozinha.
2. Dado observado é diferente de decisão humana (spec 2).
3. Nunca inventar estado atual. Na falha, mostrar a última observação, a idade e o motivo (spec 8).
4. Nada de segredo na tela. O cockpit só mostra metadados autorizados do cofre (spec 8).
5. Todos os textos da interface em português (spec 1).

## 2. Escopo e não-escopo

### Dentro do escopo

- Tokens: cor, tipografia, espaçamento, raio, linha, brilho, transição, profundidade.
- Geometria decorativa e composição responsiva.
- Os 18 componentes da seção 6.
- Padrões de estado e feedback (seção 8).
- Regras de acessibilidade e responsividade.
- Comportamento visual de cada uma das cinco telas: o que aparece primeiro.

### Fora do escopo

- Motor de dados, coletores e executor (spec 5). O design system recebe modelos de visualização.
- Autenticação e concessões. **VERIFICADO** a API ainda não aplica (api.md).
- Regras de negócio de projetos e agentes. Componentes genéricos não as conhecem (spec 9).
- Cofre e senhas. O cofre de login do CUBU fica separado (spec 8).
- Escolha de framework. A spec é independente de stack (spec 1).
- Dados de exemplo da imagem conceitual (UZStore, Homelab, percentuais, "Online", "válidos"). **DECISÃO** são ilustrativos e não entram no banco nem em fixtures de produção.

## 3. Princípios visuais

Derivados da especificação (seções 3 e 7). **VERIFICADO** salvo indicação.

1. **Foco antes de relatório.** Um projeto em foco, uma próxima ação. O resto fica na periferia.
2. **Estética quase monocromática.** Fundo escuro azulado, lilás como único destaque. Cor semântica só para gravidade.
3. **Revelação progressiva.** Só a seleção principal recebe contorno luminoso, contraste maior e detalhes ampliados. Detalhe extenso vai para a superfície contextual (`ContextDetail`), não para dentro do núcleo.
4. **Cor nunca sozinha.** Toda cor semântica vem com texto ou símbolo.
5. **Sem percentual fictício.** Barra e número só com métrica real, denominador e origem. Sem isso, travessão (`—`). Números de contagem observável são permitidos (design.md).
6. **Sem imagens de anime nem texto japonês por padrão.** Imagem de fundo é escolha do usuário. Captura de projeto é estática, previamente obtida ou fornecida.
7. **Formas abertas, linhas finas.** Evitar caixas repetidas, brilho excessivo e fundo decorativo que compete com texto.
8. **Movimento curto e interrompível.** Sem animação contínua obrigatória. Respeitar redução de movimento.
9. **A geometria é decorativa.** Remover a geometria não impede o uso.
