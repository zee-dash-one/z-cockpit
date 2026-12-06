---
id: cockpit.design.prd.componentes
title: "Design system: contratos dos componentes (6.1 a 6.18)"
summary: "Contrato de cada componente: StatusIndicator, FreshnessLabel, EntitySelector, InlineEditor, ApprovalSummary, ContextDetail, estados, FocusRing e mais. Leia ao criar ou alterar um."
kind: reference
tags: [design, componentes, a11y]
parent: cockpit.design.prd
status: draft
updated: 2026-12-06
---

# Design system: contratos dos componentes (6.1 a 6.18)

## Contexto

Seção 6 do PRD: 18 componentes genéricos, cada um com propósito, entradas, eventos, estados e acessibilidade. Componentes genéricos não conhecem regras de projetos ou agentes; a composição funcional injeta isso. Os componentes 6.16 a 6.18 foram derivados da spec, não constam da lista original (ver [decisão 8](decisoes.md#8-componentes-projectpreview-nextactioneditor-e-freshnessindicator)). Use `--toc` e leia só o componente da tarefa.

## 6. Componentes

**VERIFICADO** (spec 9): componentes genéricos não conhecem regras de projetos ou agentes. Composição funcional injeta comportamento. Não criar abstração por semelhança superficial.

Convenção: entradas em `camelCase` são PROPOSTA de contrato. Eventos são intenções, não chamadas à infraestrutura (spec 2). Todo componente respeita a seção 9.

## 6.1 StatusIndicator

- **Propósito:** mostrar saúde operacional, movimento ou gravidade com cor e símbolo e texto.
- **Entradas:** `state` (saudável, degradado, falha, desconhecido, não aplicável), `label`, `size`, `showText`.
- **Eventos:** nenhum.
- **Estados:** os cinco acima mais desatualizado (via `FreshnessLabel`).
- **Acessibilidade:** texto sempre disponível (visível ou `aria-label`). Nunca só cor. Contraste do símbolo de 3:1 ou mais.

## 6.2 FreshnessLabel

- **Propósito:** mostrar a idade de um dado em texto mono ("há 4 min").
- **Entradas:** `observedAt`, `collectedAt`, `validity`, `now`, `reason` (quando em falha).
- **Eventos:** nenhum.
- **Estados:** recente, desatualizado (passou da validade), sem dado.
- **Acessibilidade:** o instante exato vai em `<time datetime>` e em dica acessível. O texto relativo não usa só cor. Atualização do tempo relativo não anuncia o leitor de tela a cada tick.

## 6.3 SectionHeading

- **Propósito:** título de seção com contagem, em mono, com marca `//` (como na imagem).
- **Entradas:** `title`, `count`, `action` (opcional), `level`.
- **Eventos:** `action` do link de expandir, quando houver.
- **Estados:** normal.
- **Acessibilidade:** é um título semântico (`h2` ou `h3`). A marca `//` é decorativa e escondida do leitor de tela. A contagem faz parte do nome.

## 6.4 EntitySelector

- **Propósito:** escolher a entidade em foco entre poucas (trilho de projetos ativos; lista no Portfólio).
- **Entradas:** `items` (id, nome e dois estados), `selectedId`, `mode` (cartões, lista, estágio), `activeIds`.
- **Eventos:** `select(id)`. Não ativa, não prioriza, não executa. **VERIFICADO** (spec 4, critério de aceite 1).
- **Estados:** selecionado, não selecionado (compacto), foco de teclado, desabilitado, vazio.
- **Acessibilidade:** padrão de lista de escolha única. Setas movem, Enter ou Espaço seleciona. `aria-selected` ou `aria-current`. A seleção e a condição de ativo são independentes e ambas têm texto. Trocar de modo preserva seleção e dados.

## 6.5 InlineEditor

- **Propósito:** editar um valor no próprio lugar com salvar e cancelar.
- **Entradas:** `value`, `validate`, `saving`, `error`, `draft`.
- **Eventos:** `save(value)`, `cancel`, `change(draft)`.
- **Estados:** leitura, edição, salvando, erro (rascunho preservado), conflito (valor mudou no servidor).
- **Acessibilidade:** o campo recebe foco ao abrir. Esc cancela, Enter salva. Erro anunciado com `role="alert"` e ligado ao campo. Ao fechar, o foco volta ao gatilho. **VERIFICADO** edição falha mantém o rascunho (spec 8).

## 6.6 AttentionRow

- **Propósito:** uma linha de alerta, bloqueio ou próxima ação com motivo e destino.
- **Entradas:** `severity` ou `priority`, `reason`, `entityLabel`, `origin`, `at`, `acknowledged`, `target`.
- **Eventos:** `open(target)`, `acknowledge`. Reconhecer não resolve a causa (spec 4).
- **Estados:** nova, reconhecida, resolvida, desatualizada.
- **Acessibilidade:** a linha inteira é um alvo único de teclado. Gravidade em texto ("alta"). Marcador colorido é complementar. Não parece tarefa concluível: sem caixa de seleção de conclusão.

## 6.7 ApprovalSummary

- **Propósito:** resumo de uma solicitação de agente aguardando decisão.
- **Entradas:** `title`, `agent`, `summary`, `expiresAt`, `state`.
- **Eventos:** `inspect`. `approve` e `reject` só ficam ativos após inspeção. **VERIFICADO** (spec 4).
- **Estados:** pendente, inspecionada, vencida (bloqueada), duplicada (bloqueada), decidida, decidida com execução pendente, execução com falha.
- **Acessibilidade:** botões Aprovar e Recusar ficam desabilitados com motivo textual antes da inspeção (`aria-describedby`). Aprovação não é execução bem-sucedida: o texto mostra os dois estados separados. Falha de aprovação não simula sucesso.

## 6.8 ContextDetail

- **Propósito:** superfície contextual de inspeção, reutilizada em todas as telas (`DetailSurface` na spec 3).
- **Entradas:** `entity`, `sections`, `origin` (de onde veio a seleção), `onCloseTarget`.
- **Eventos:** `close`, `navigate`.
- **Estados:** fechada, aberta, carregando, erro, vazia.
- **Acessibilidade:** uma seleção principal por vez. Fecha com Esc. Ao fechar, o foco volta ao elemento de origem (retorno previsível). Em tela estreita ocupa a largura toda e é anunciada como região ou diálogo não modal.

## 6.9 EmptyState

- **Propósito:** dizer que não há dados, de forma discreta.
- **Entradas:** `message`, `reason` (sem pendências, sem coleta, sem captura), `action` (opcional).
- **Eventos:** `action`.
- **Estados:** único.
- **Acessibilidade:** texto claro. Não usa ilustração obrigatória. Distingue "não há nada" de "não há dado" (ausência de coleta). **VERIFICADO** (spec 8: "se não houver dados, indicar ausência").

## 6.10 ErrorState

- **Propósito:** mostrar falha de carregamento ou de coleta, mantendo a última observação.
- **Entradas:** `message`, `reason`, `lastKnown`, `lastKnownAt`, `retry`.
- **Eventos:** `retry`.
- **Estados:** com último dado, sem último dado, serviço indisponível.
- **Acessibilidade:** `role="alert"` quando surge por ação do usuário, `role="status"` quando em atualização automática. **VERIFICADO** não confunde serviço indisponível com infraestrutura desligada (spec 3).

## 6.11 LoadingState

- **Propósito:** indicar carregamento sem deslocar o layout.
- **Entradas:** `scope` (região ou tela), `label`.
- **Eventos:** nenhum.
- **Estados:** carregando, demorado (acima de limiar, PROPOSTA 5 s).
- **Acessibilidade:** `aria-busy` na região. Esqueleto estático, sem animação obrigatória. Mantém o dado anterior visível quando for atualização, sem roubar foco (spec 4).

## 6.12 GeometryAnchor

- **Propósito:** ponto de ancoragem da geometria decorativa, ligado a uma região real.
- **Entradas:** `targetRegionId`, `kind` (ponto, ramo).
- **Eventos:** nenhum.
- **Estados:** neutro, ligado à seleção.
- **Acessibilidade:** `aria-hidden`, sem foco, sem eventos de ponteiro.

## 6.13 ImageBackdrop

- **Propósito:** camada de fundo com imagem escolhida pelo usuário, filtros e vinheta (`EnvironmentLayer`).
- **Entradas:** `src` (opcional), `opacity`, `position`, `intensity`, `reset`.
- **Eventos:** `change`, `reset` (restaurar padrão). **VERIFICADO** (spec 3).
- **Estados:** sem imagem (só cor base), com imagem, erro de carga (volta à cor base).
- **Acessibilidade:** decorativa, `aria-hidden`. Nunca intercepta interação. Trocar o fundo não muda layout nem dados e não reduz a legibilidade (critério de aceite). Sem carregamento remoto automático. Sem segredos na imagem (spec 8).

## 6.14 ConfirmationDialog

- **Propósito:** confirmar ação perigosa ou substituição explícita.
- **Entradas:** `title`, `consequence`, `scope`, `confirmLabel`, `danger`.
- **Eventos:** `confirm`, `cancel`.
- **Estados:** aberto, processando, erro.
- **Acessibilidade:** diálogo modal com foco preso. Foco inicial no botão seguro (cancelar). Esc cancela. O rótulo do botão diz a ação, não "OK". Nunca é a única barreira de aprovação: a inspeção vem antes. **VERIFICADO** (spec 4: confirmação adicional para ação perigosa).

## 6.15 FocusRing

- **Propósito:** indicador visível de foco de teclado, único e consistente.
- **Entradas:** `variant` (padrão, sobre imagem, sobre núcleo).
- **Eventos:** nenhum.
- **Estados:** visível apenas em foco por teclado (`:focus-visible`).
- **Acessibilidade:** contorno de 2 px em `--color-focus` com recuo de 2 px. Razão de contraste de 3:1 ou mais com o fundo adjacente (`--color-focus` tem 9,00:1 sobre o fundo). Não depende de brilho. Distinto da seleção principal: o foco de teclado e a seleção podem estar em itens diferentes e ambos são visíveis.

## 6.16 ProjectPreview

Derivado da spec 4 (ProjectFocus). Não consta da seção 9 do `.md`.

- **Propósito:** exibir a captura estática do projeto dentro do núcleo.
- **Entradas:** `captureSrc` (opcional), `projectName`, `capturedAt`.
- **Eventos:** nenhum. Sem controles internos.
- **Estados:** com captura (recorte, desaturação, gradiente de legibilidade), sem captura (identidade tipográfica ou geometria neutra), erro de carga.
- **Acessibilidade:** imagem decorativa, `alt=""`. O nome do projeto está em texto real. Não é página ao vivo (spec 4). Mostra a data da captura quando existir.

## 6.17 NextActionEditor

Derivado da spec 4. Composição de `InlineEditor` com regra de projeto injetada.

- **Propósito:** editar a próxima ação do projeto em foco.
- **Entradas:** `projectSlug`, `nextAction`, `nextActionAt`.
- **Eventos:** `save`, `cancel`. **VERIFICADO** com a API: `PATCH /api/projects/{slug}` aceita `next_action` e `next_action_at`.
- **Estados:** herdados do `InlineEditor`. Mais: projeto ativo sem próxima ação (neutro, nível "unknown" na API; não é falha), com texto "sem próxima ação".
- **Acessibilidade:** igual ao `InlineEditor`. Rótulo explícito "Próxima ação de {projeto}".

## 6.18 FreshnessIndicator

Derivado da spec 3 (SystemHeader) e 4. Não consta da seção 9 do `.md`.

- **Propósito:** indicador global ou de região da idade da última coleta e da disponibilidade do serviço.
- **Entradas:** `lastCollectedAt`, `serviceAvailable`, `thresholds`.
- **Eventos:** nenhum (abre `ContextDetail` se tiver destino).
- **Estados:** recente, desatualizado, serviço indisponível, sem coleta.
- **Acessibilidade:** texto com idade, não só cor. Mudança de estado anunciada por região `status`, sem repetição.
- **PENDÊNCIA:** decidir se `FreshnessIndicator` (agregado) e `FreshnessLabel` (por dado) continuam dois componentes ou se um é variante do outro. Ver decisão 8.
