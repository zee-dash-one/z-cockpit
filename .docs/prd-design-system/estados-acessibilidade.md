---
id: cockpit.design.prd.estados-acessibilidade
title: "Design system: estados, acessibilidade e critérios de aceite"
summary: "Regras de estado e feedback (dado antigo nunca verde), teclado, foco, contraste, movimento, largura e zoom, e os critérios de aceite da spec e do design system. Leia ao validar ou revisar uma tela."
kind: reference
tags: [design, estados, a11y, aceite]
parent: cockpit.design.prd
status: draft
updated: 2026-12-06
---

# Design system: estados, acessibilidade e critérios de aceite

## Contexto

Seções 8 a 10 do PRD. Regra central: dado antigo nunca aparece como verde e falha de coleta preserva a última observação com a idade. Acessibilidade (teclado, foco visível, contraste 4,5:1, nomes, movimento reduzido, 320 px, zoom 200%) e os critérios de aceite: 10.1 copiados da spec, 10.2 derivados (PROPOSTA). Use como checklist de revisão.

## 8. Estados e feedback

**VERIFICADO** (spec 6 e 8). Os estados de saúde da spec: saudável, degradado, falha, desconhecido, não aplicável. Atualidade é um eixo transversal.

| Estado | Quando | Mostra | Não faz |
| --- | --- | --- | --- |
| **Carregamento** | busca em andamento | `LoadingState` na região. Dado anterior continua visível se houver | não desloca o layout nem rouba foco |
| **Vazio** | sem itens ou sem dado | `EmptyState` com o motivo (sem pendências, sem coleta) | não finge zero. "Sem dado" é diferente de "zero" |
| **Erro** | falha de leitura ou escrita | `ErrorState` com motivo e nova tentativa | não apaga o último dado. Edição falha mantém o rascunho |
| **Conflito** | o valor mudou no servidor durante a edição | mostra o valor atual e o rascunho. O Hil escolhe | não sobrescreve em silêncio |
| **Desatualizado** | observação passou da validade | último estado atenuado, símbolo de relógio e idade | nunca verde |
| **Desconhecido** | nunca houve coleta, ou não dá para determinar | símbolo de interrogação, texto "desconhecido" | nunca verde, nunca falha inventada |
| **Falha** | a coleta ou a verificação reporta problema | cor de falha, símbolo, texto e motivo | não é o mesmo que serviço indisponível |
| **Não aplicável** | o item não se aplica à entidade | traço vazado, "não se aplica" | não conta como saudável nem como falha |

### Regra central

**Dado antigo nunca aparece como verde.** **VERIFICADO** (spec 4, InfraPulse). Um dado desatualizado mantém o último estado em tom atenuado, com o símbolo de relógio e a idade. O verde só vale para observação dentro da validade.

### Outras regras

- **VERIFICADO** Falha de coleta preserva a última observação bem-sucedida e informa a idade. Uma falha nunca a substitui (spec 6).
- **VERIFICADO** O serviço indisponível (a API não responde) é diferente de infraestrutura desligada. O `SystemHeader` mostra os dois separados.
- **VERIFICADO** Aprovação falha não simula sucesso. Decisão e execução têm estados separados.
- **VERIFICADO** Alerta reconhecido não está resolvido.
- **VERIFICADO** Itens críticos podem ser sinalizados. Nunca são selecionados automaticamente durante a interação.
- **VERIFICADO** O `FeedbackSurface` não duplica alertas persistentes (spec 3).
- **PROPOSTA** Toasts duram 6 s e ficam abertos enquanto houver foco. Erro com ação não some sozinho.
- **PROPOSTA** Limiares de validade são configuráveis (spec 6), com padrão por tipo de coleta a definir pelo Hil.

## 9. Acessibilidade e responsividade

**VERIFICADO** (spec 7, critério de aceite 10). Os números são PROPOSTA.

### Teclado

- Toda ação é alcançável por teclado, na ordem visual.
- `EntitySelector`: setas movem, Enter ou Espaço seleciona.
- `ContextDetail`: Esc fecha e devolve o foco à origem.
- `ConfirmationDialog`: foco preso, Esc cancela.
- Atalhos globais (se houver): sem conflito com leitor de tela. PENDÊNCIA: lista de atalhos não existe.
- Link de pular para o conteúdo principal no topo.

### Foco visível

- `FocusRing` em todo elemento interativo. Nunca remover `outline` sem substituto.
- Foco de teclado e seleção principal são marcas diferentes.

### Contraste

- Texto normal: 4,5:1 ou mais. Texto grande e ícones de estado: 3:1 ou mais.
- **VERIFICADO** (cálculo na seção 4.1) `--color-geometry` e `--color-unknown` não servem para texto pequeno.
- Sobre imagem de fundo, o texto usa superfície ou gradiente de legibilidade. Alterar o fundo não reduz a legibilidade (critério de aceite).
- Validar o contraste de cada par de token quando a paleta for decidida.

### Nomes acessíveis

- Todo controle tem nome. Ícone sem texto tem `aria-label`.
- Cor semântica sempre com texto ou símbolo.
- Barras de progresso só existem com métrica real. Têm `role="progressbar"` com valor e máximo, ou texto equivalente.
- Marcas decorativas (`//`, geometria, imagem) são escondidas do leitor de tela.
- Idioma da página: `pt-BR`.

### Redução de movimento

- Com `prefers-reduced-motion: reduce`, transições vão a 0 ms e nenhum arco anima.
- Sem animação contínua obrigatória. **VERIFICADO**

### Largura estreita

- Sem rolagem horizontal. Testar em 320 px. **PROPOSTA** do número.
- Navegação recolhida em ícones, com nome acessível e rótulo ao toque longo ou menu.
- Listas empilhadas. Cada linha vira duas faixas, com rótulo ao lado do valor (design.md).
- Alvos de toque de 44 px ou mais em tela estreita. PROPOSTA.
- Geometria simplificada ou ausente. O uso não depende dela.

### Zoom

- Funciona com zoom de 200% sem perda de conteúdo. PROPOSTA.

## 10. Critérios de aceite

### 10.1 Da especificação (seção 11, copiados)

**VERIFICADO**

- Trocar foco não provoca execução, alterações de prioridade ou ativação.
- Apenas a entidade selecionada recebe detalhes ampliados.
- Alterar fundo não reduz a legibilidade nem muda layout ou dados.
- Remover geometria decorativa não impede uso.
- Falha de coleta preserva snapshot anterior e informa sua idade.
- Quarto projeto não é ativado silenciosamente.
- Aprovação exige inspeção, identifica escopo e distingue execução de decisão.
- Modos de visualização compartilham dados e preservam seleção.
- Nenhuma senha é apresentada ou armazenada pelo cockpit.
- Interface funciona por teclado e em largura reduzida.
- Não há percentuais fictícios, textos japoneses ou imagens de anime padrão.

### 10.2 Do design system (derivados, PROPOSTA)

1. Todo componente da seção 6 tem entradas, eventos, estados e acessibilidade documentados e um exemplo por estado.
2. Nenhum valor de cor, tamanho, espaço, raio ou duração aparece fora de um token.
3. Trocar a paleta altera só os valores dos tokens. Nenhum componente muda.
4. Todo estado semântico tem cor e símbolo e texto. Um teste desliga a cor e a informação continua legível.
5. Dado desatualizado, ausente ou desconhecido nunca renderiza com `--color-ok`.
6. Todo par texto/fundo atinge 4,5:1 (texto normal) ou 3:1 (texto grande e ícone de estado), com a paleta escolhida.
7. Todo elemento interativo tem foco visível por teclado.
8. Com redução de movimento, nenhuma animação ou transição visível ocorre.
9. Em 320 px de largura não há rolagem horizontal.
10. O `ImageBackdrop` e a geometria têm `aria-hidden` e não recebem eventos.
11. Edição que falha preserva o rascunho. Conflito nunca sobrescreve em silêncio.
12. A tela Hoje, sem nenhum dado, mostra só estados vazios e travessões. Nenhum número, percentual ou nome de exemplo.
13. Componentes genéricos não importam regra de projeto ou agente.
14. Todos os textos visíveis estão em português.
