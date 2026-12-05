# PRD — Design system do z-cockpit

Status: rascunho para decisão do Hil. Data: 01/12/2026.

Rótulos usados neste documento:

- **VERIFICADO**: está nas fontes (seção 12) ou nos arquivos do repo.
- **DECISÃO**: já tomada pelo Hil.
- **PENDÊNCIA**: não decidida. Não implementar antes da decisão.
- **PROPOSTA**: valor ou regra sugerida neste PRD, sem fonte. Precisa de validação.

Nota sobre as fontes: o texto do PDF da especificação não pôde ser extraído neste ambiente (sem leitor de PDF). A paleta do PDF foi tomada do pedido do Hil. Os componentes `ProjectPreview`, `NextActionEditor` e `FreshnessIndicator` não aparecem na lista da seção 9 do `.md`. Foram descritos a partir do comportamento da especificação (seções 4 e 6). Conferir contra o apêndice do PDF.

---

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

---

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

---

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

---

## 4. Fundamentos

Os nomes de token são PROPOSTA. Os valores de cor com fonte estão marcados.

### 4.1 Cores — paleta da especificação

Fonte: PDF da especificação, via pedido do Hil. Contraste calculado neste PRD (WCAG 2.x, razão de luminância).

| Token | Valor | Papel | Contraste sobre fundo | Sobre superfície |
| --- | --- | --- | --- | --- |
| `--color-bg` | `#101219` | fundo base | — | — |
| `--color-surface` | `#1C1F2A` | superfície elevada | — | — |
| `--color-geometry` | `#77738F` | arcos, conexões, linhas | 4,13 | 3,62 |
| `--color-focus` | `#B7AEDC` | destaque, seleção, foco | 9,00 | 7,90 |
| `--color-ok` | `#83AA95` | saudável | 7,26 | 6,37 |
| `--color-warn` | `#C0A16E` | atenção / degradado | 7,63 | 6,70 |
| `--color-fail` | `#C98285` | falha | 6,25 | 5,49 |
| `--color-unknown` | `#777B8B` | desconhecido | 4,45 | 3,90 |

Observações **VERIFICADO** (cálculo):

- `--color-geometry` não atinge 4,5 em texto. Uso só decorativo e em linhas. Texto nunca usa essa cor.
- `--color-unknown` fica abaixo de 4,5 em texto pequeno e abaixo de 3 só em casos extremos. Em texto, usar `--color-text-muted` (abaixo) com o símbolo de desconhecido. A cor fica para o ícone.

### 4.2 Cores — paleta do portal

Fonte: portal existente, via pedido do Hil.

| Papel | Valor | Contraste sobre `#10131b` |
| --- | --- | --- |
| fundo | `#10131b` | — |
| destaque | `#b8a3ff` | 8,59 |
| verde | `#77dfb0` | 11,46 |
| âmbar | `#f3ce84` | 12,35 |
| vermelho | `#ff7b8a` | 7,47 |

### 4.3 Paleta adotada

**DECIDIDO pelo Hil (01/12/2026): paleta da especificação (4.1).** O portal mantém a sua paleta (4.2), porque está fora do repo do cockpit. Trocar a paleta do cockpit só muda valores de token; nomes e componentes não mudam.

- **Verificado** (contraste calculado sobre o fundo `#101219` e a superfície `#1C1F2A`):
  - destaque `#B7AEDC`: 9,00:1 e 7,90:1;
  - saudável `#83AA95`: 7,26:1 e 6,37:1;
  - atenção `#C0A16E`: 7,63:1 e 6,70:1;
  - falha `#C98285`: 6,25:1 e 5,49:1;
  - desconhecido `#777B8B`: **4,45:1 e 3,90:1**, abaixo de 4,5:1 em texto;
  - geometria `#77738F`: **4,13:1 e 3,62:1**, só decorativa.
- **Regra decorrente:** texto de estado usa a cor *muted* (`#9A97AD`, 6,60:1 e 5,79:1). A cor de estado fica no símbolo, que precisa de 3:1.
- **Pendência restante:** o portal (`/opt/zlab`) continua com a paleta própria. Trocá-la é trabalho fora do repo do cockpit.

### 4.4 Cores — texto e estados auxiliares

| Token | Valor | Fonte |
| --- | --- | --- |
| `--color-text` | `#EDEDED` | **VERIFICADO** cor base do SVG de anatomia |
| `--color-text-muted` | `#B8B6CF` | **VERIFICADO** cor do texto mono do SVG de anatomia |
| `--color-line` | `#55556E` | **VERIFICADO** traço das regiões no SVG de anatomia |
| `--color-surface-selected` | `#333247` | **VERIFICADO** item ativo no SVG de anatomia |
| `--color-na` | `--color-text-muted`, contorno vazado | PROPOSTA |

### 4.5 Mapeamento de estado para cor e símbolo

Os estados vêm da spec 6. Cor e símbolo são PROPOSTA, exceto onde a imagem mostra o uso.

| Estado | Cor | Símbolo | Texto |
| --- | --- | --- | --- |
| saudável | `--color-ok` | círculo cheio | "saudável" ou "ok" |
| degradado | `--color-warn` | triângulo | "degradado" |
| falha | `--color-fail` | losango com marca | "falha" |
| desconhecido | `--color-unknown` | círculo com interrogação | "desconhecido" |
| não aplicável | neutra, vazada | traço | "não se aplica" |
| desatualizado | cor do último estado, atenuada | relógio | "há N min/h/d" |

Prioridade (alta, média, baixa) usa texto sempre. A imagem mostra "alta" em tom de falha e "média"/"baixa" em tom neutro. **VERIFICADO**

### 4.6 Tipografia

**DECIDIDO (01/12/2026, aplicado em `web/shell/index.html`):** tipografia **monoespaçada em toda a casca**, como na imagem de referência (títulos, menu, listas, rótulos e horário). A spec pede mono para metadados; a referência visual estende isso a todo o conteúdo, e o Hil escolheu seguir a referência.

| Token | Valor |
| --- | --- |
| `--mono` | `"JetBrains Mono", "IBM Plex Mono", ui-monospace, "SFMono-Regular", "Cascadia Mono", Menlo, Consolas, monospace` (fontes locais; nenhuma é baixada da internet) |

| Token | Tamanho | Uso |
| --- | --- | --- |
| `--fs-xs` | 11 px | metadados, contagens, estado |
| `--fs-sm` | 12,5 px | linhas secundárias, rótulos |
| `--fs-md` | 14 px | corpo, linhas de lista |
| `--fs-lg` | 17 px | nome de projeto em cartão |
| `--fs-xl` | 22 px | nome em detalhe |
| `--fs-2xl` | 36 px | título de tela |
| (núcleo) | 34 px (28 px vazio; 22 px em tela estreita) | nome do projeto em foco |

Títulos de seção: 18 px, peso 400, prefixo `//` em itálico na cor de geometria. Peso 400 em quase tudo; 500 no nome da marca. Mínimo de 11 px.

### 4.7 Espaçamento

PROPOSTA. Escala de 4 px: `--space-1` 4, `--space-2` 8, `--space-3` 12, `--space-4` 16, `--space-5` 24, `--space-6` 32, `--space-7` 48. Gutter mínimo lateral em tela estreita: 16 px.

### 4.8 Raios e chanfro

**DECIDIDO (aplicado).**

| Token | Valor | Uso |
| --- | --- | --- |
| `--r-sm` | 6 px | botões, cartões, linhas de lista |
| `--r-md` | 10 px | menus, cartão de solicitação |
| `--r-lg` | 22 px | painéis das demais telas, bloco de infraestrutura |
| `--r-xl` | 40 px | contornos orgânicos (projetos ativos, atenções, agentes pendentes, regra dos três) |
| `--chamfer` | 12 px | canto inferior direito cortado nos cartões de projeto e nas linhas do Portfólio |
| pílula | 999 px | próxima ação, chips |

### 4.9 Espessura de linha

PROPOSTA. **VERIFICADO** a spec pede linhas finas.

| Token | Valor | Uso |
| --- | --- | --- |
| `--line-hairline` | 1 px | divisores, bordas |
| `--line-geometry` | 1 px | conexões e arcos finos |
| `--line-arc` | 4 px | arco de estado do núcleo |
| `--line-focus` | 2 px | contorno de foco de teclado |

### 4.10 Brilho e transparência

PROPOSTA.

| Token | Valor | Uso |
| --- | --- | --- |
| `--glow-focus` | `0 0 12px` com `--color-focus` a 35% | só a seleção principal |
| `--alpha-geometry` | 35% a 60% | geometria decorativa |
| `--alpha-backdrop` | padrão 0%, ajustável 0 a 100% pelo usuário | imagem de fundo |
| `--alpha-scrim` | 60% de `--color-bg` | gradiente de legibilidade sobre imagem |

Regra: brilho nunca é a única marca da seleção. A seleção também aumenta contraste e mostra detalhes.

### 4.11 Duração de transição

PROPOSTA. **VERIFICADO** a spec pede transições breves e interrompíveis.

| Token | Valor | Uso |
| --- | --- | --- |
| `--motion-fast` | 120 ms | hover, foco |
| `--motion-base` | 200 ms | troca de seleção, abrir/fechar detalhe |
| `--motion-slow` | 320 ms | reflow de layout |
| `--motion-ease` | `cubic-bezier(.2,0,0,1)` | padrão |

Com redução de movimento, todas as durações viram 0 ms e arcos não animam.

### 4.12 Níveis de profundidade

PROPOSTA.

| Nível | Camada | Notas |
| --- | --- | --- |
| 0 | `EnvironmentLayer` (cor, imagem, vinheta) | nunca intercepta interação |
| 1 | `GeometryLayer` | decorativa, sem eventos |
| 2 | conteúdo (cartões, listas) | superfície `--color-surface` |
| 3 | seleção principal | contorno luminoso e contraste maior |
| 4 | `ContextDetail` | superfície de inspeção |
| 5 | `ConfirmationDialog` e feedback | acima de tudo, com foco preso |

---

## 5. Geometria e composição

### 5.1 Elementos (VERIFICADO: spec 3; imagem; SVG de anatomia)

- **Arcos.** Anel do núcleo, em traço de 4 px com segmentos de comprimento diferente. Podem expressar estado qualitativo (spec 4). Percentual só com métrica real.
- **Conexões.** Curvas finas ligam o núcleo ao item selecionado do trilho. A conexão segue a seleção.
- **Núcleo circular.** Contém nome, estágio, estado operacional, movimento, próxima ação e idade dos dados. Fundo: captura do projeto, recortada, desaturada e com gradiente. Sem captura: identidade tipográfica ou geometria neutra.
- **Trilho de projetos.** Até três cartões. Os não selecionados ficam compactos.
- **Pontos de ancoragem.** Pontos pequenos nos extremos das conexões (`GeometryAnchor`).
- **Contornos de região.** Linhas finas chanfradas em volta de infraestrutura, atenções, agentes e regra dos três.

### 5.2 Regras

1. **A geometria é decorativa.** Não contém informação exclusiva. Todo estado do arco também aparece em texto ou símbolo.
2. **Derivada do layout.** Os pontos de ancoragem vêm das posições reais das regiões (spec 3). A geometria se recalcula ao redimensionar.
3. **Sem posicionamento absoluto como base do layout.** O layout usa fluxo, grade e flex. A geometria é uma camada sobreposta, sem `pointer-events`, que lê as posições e desenha. PROPOSTA de implementação.
4. **Removível.** Com a geometria desligada, a tela segue legível e operável. É critério de aceite.
5. **Sem contraste de texto.** `--color-geometry` não serve para texto (4,13:1).
6. **Escondida do leitor de tela.** `aria-hidden="true"`.

### 5.3 Layout por largura

**VERIFICADO** (spec 7). Pontos de quebra são PROPOSTA.

| Largura | Faixa (PROPOSTA) | Composição |
| --- | --- | --- |
| Larga | 1200 px ou mais | navegação à esquerda, núcleo ao centro com seletor ao lado, informações periféricas ao redor e abaixo |
| Média | 720 a 1199 px | foco e seletor próximos, periferia abaixo |
| Estreita | menos de 720 px | navegação recolhida, foco em formato adaptado, listas empilhadas, geometria simplificada |

Em qualquer largura: sem rolagem horizontal obrigatória. Em tela estreita, o núcleo vira um bloco compacto com nome, estado e próxima ação. Os arcos podem desaparecer sem perda de informação.

---

### 5.4 Linguagem visual aplicada (referência: `Tela conceitual Cockpit.png`)

**DECIDIDO (01/12/2026, aplicado em `web/shell/index.html`).** Sem imagens nesta fase.

- **Fundo:** gradiente do `--bg` ao `--bg-deep`, com dois brilhos radiais lilás (canto superior direito e centro). Fixo.
- **Camada de geometria:** um SVG fixo atrás de tudo, com curvas finas (1,2 px, lilás a 10 %) no canto superior direito e uma no rodapé. Decorativo, `aria-hidden`, não intercepta clique.
- **Menu:** marca "Z" em quadrado com brilho interno; trilha vertical com um ponto por tela; item ativo com gradiente lilás que vai até a borda do menu, e ponto da trilha aceso. Ícones de traço (1,5 px) em todas as telas. Infraestrutura no pé do menu, em contorno com canto inferior esquerdo de 40 px.
- **Núcleo de foco:** anel com três arcos grossos (2,4 px) e brilho (`drop-shadow`), quatro marcas curtas à esquerda e um ponto de ancoragem à direita. O centro é um círculo escuro com texto alinhado à esquerda: rótulo "projeto (foco)", nome, estágio, medidores em segmentos (vazios até existir métrica), "próxima ação" em pílula.
- **Conector:** linha fina com ponto, ligando o núcleo ao projeto em foco no trilho. Some abaixo de 1100 px.
- **Cartões de projeto:** chanfrados, com ícone em coluna separada por linha, nome, indicador em quatro segmentos e "op — | mov —". O em foco tem borda lilás e fundo em gradiente.
- **Contornos orgânicos:** seções abertas com só duas bordas e um canto de 40 px (atenções: esquerda e base; agentes pendentes: topo e esquerda; regra dos três: topo).
- **Medidores:** segmentos vazios quando não há métrica. Nunca preencher sem dado real (seção 3).

## 6. Componentes

**VERIFICADO** (spec 9): componentes genéricos não conhecem regras de projetos ou agentes. Composição funcional injeta comportamento. Não criar abstração por semelhança superficial.

Convenção: entradas em `camelCase` são PROPOSTA de contrato. Eventos são intenções, não chamadas à infraestrutura (spec 2). Todo componente respeita a seção 9.

### 6.1 StatusIndicator

- **Propósito:** mostrar saúde operacional, movimento ou gravidade com cor e símbolo e texto.
- **Entradas:** `state` (saudável, degradado, falha, desconhecido, não aplicável), `label`, `size`, `showText`.
- **Eventos:** nenhum.
- **Estados:** os cinco acima mais desatualizado (via `FreshnessLabel`).
- **Acessibilidade:** texto sempre disponível (visível ou `aria-label`). Nunca só cor. Contraste do símbolo de 3:1 ou mais.

### 6.2 FreshnessLabel

- **Propósito:** mostrar a idade de um dado em texto mono ("há 4 min").
- **Entradas:** `observedAt`, `collectedAt`, `validity`, `now`, `reason` (quando em falha).
- **Eventos:** nenhum.
- **Estados:** recente, desatualizado (passou da validade), sem dado.
- **Acessibilidade:** o instante exato vai em `<time datetime>` e em dica acessível. O texto relativo não usa só cor. Atualização do tempo relativo não anuncia o leitor de tela a cada tick.

### 6.3 SectionHeading

- **Propósito:** título de seção com contagem, em mono, com marca `//` (como na imagem).
- **Entradas:** `title`, `count`, `action` (opcional), `level`.
- **Eventos:** `action` do link de expandir, quando houver.
- **Estados:** normal.
- **Acessibilidade:** é um título semântico (`h2` ou `h3`). A marca `//` é decorativa e escondida do leitor de tela. A contagem faz parte do nome.

### 6.4 EntitySelector

- **Propósito:** escolher a entidade em foco entre poucas (trilho de projetos ativos; lista no Portfólio).
- **Entradas:** `items` (id, nome e dois estados), `selectedId`, `mode` (cartões, lista, estágio), `activeIds`.
- **Eventos:** `select(id)`. Não ativa, não prioriza, não executa. **VERIFICADO** (spec 4, critério de aceite 1).
- **Estados:** selecionado, não selecionado (compacto), foco de teclado, desabilitado, vazio.
- **Acessibilidade:** padrão de lista de escolha única. Setas movem, Enter ou Espaço seleciona. `aria-selected` ou `aria-current`. A seleção e a condição de ativo são independentes e ambas têm texto. Trocar de modo preserva seleção e dados.

### 6.5 InlineEditor

- **Propósito:** editar um valor no próprio lugar com salvar e cancelar.
- **Entradas:** `value`, `validate`, `saving`, `error`, `draft`.
- **Eventos:** `save(value)`, `cancel`, `change(draft)`.
- **Estados:** leitura, edição, salvando, erro (rascunho preservado), conflito (valor mudou no servidor).
- **Acessibilidade:** o campo recebe foco ao abrir. Esc cancela, Enter salva. Erro anunciado com `role="alert"` e ligado ao campo. Ao fechar, o foco volta ao gatilho. **VERIFICADO** edição falha mantém o rascunho (spec 8).

### 6.6 AttentionRow

- **Propósito:** uma linha de alerta, bloqueio ou próxima ação com motivo e destino.
- **Entradas:** `severity` ou `priority`, `reason`, `entityLabel`, `origin`, `at`, `acknowledged`, `target`.
- **Eventos:** `open(target)`, `acknowledge`. Reconhecer não resolve a causa (spec 4).
- **Estados:** nova, reconhecida, resolvida, desatualizada.
- **Acessibilidade:** a linha inteira é um alvo único de teclado. Gravidade em texto ("alta"). Marcador colorido é complementar. Não parece tarefa concluível: sem caixa de seleção de conclusão.

### 6.7 ApprovalSummary

- **Propósito:** resumo de uma solicitação de agente aguardando decisão.
- **Entradas:** `title`, `agent`, `summary`, `expiresAt`, `state`.
- **Eventos:** `inspect`. `approve` e `reject` só ficam ativos após inspeção. **VERIFICADO** (spec 4).
- **Estados:** pendente, inspecionada, vencida (bloqueada), duplicada (bloqueada), decidida, decidida com execução pendente, execução com falha.
- **Acessibilidade:** botões Aprovar e Recusar ficam desabilitados com motivo textual antes da inspeção (`aria-describedby`). Aprovação não é execução bem-sucedida: o texto mostra os dois estados separados. Falha de aprovação não simula sucesso.

### 6.8 ContextDetail

- **Propósito:** superfície contextual de inspeção, reutilizada em todas as telas (`DetailSurface` na spec 3).
- **Entradas:** `entity`, `sections`, `origin` (de onde veio a seleção), `onCloseTarget`.
- **Eventos:** `close`, `navigate`.
- **Estados:** fechada, aberta, carregando, erro, vazia.
- **Acessibilidade:** uma seleção principal por vez. Fecha com Esc. Ao fechar, o foco volta ao elemento de origem (retorno previsível). Em tela estreita ocupa a largura toda e é anunciada como região ou diálogo não modal.

### 6.9 EmptyState

- **Propósito:** dizer que não há dados, de forma discreta.
- **Entradas:** `message`, `reason` (sem pendências, sem coleta, sem captura), `action` (opcional).
- **Eventos:** `action`.
- **Estados:** único.
- **Acessibilidade:** texto claro. Não usa ilustração obrigatória. Distingue "não há nada" de "não há dado" (ausência de coleta). **VERIFICADO** (spec 8: "se não houver dados, indicar ausência").

### 6.10 ErrorState

- **Propósito:** mostrar falha de carregamento ou de coleta, mantendo a última observação.
- **Entradas:** `message`, `reason`, `lastKnown`, `lastKnownAt`, `retry`.
- **Eventos:** `retry`.
- **Estados:** com último dado, sem último dado, serviço indisponível.
- **Acessibilidade:** `role="alert"` quando surge por ação do usuário, `role="status"` quando em atualização automática. **VERIFICADO** não confunde serviço indisponível com infraestrutura desligada (spec 3).

### 6.11 LoadingState

- **Propósito:** indicar carregamento sem deslocar o layout.
- **Entradas:** `scope` (região ou tela), `label`.
- **Eventos:** nenhum.
- **Estados:** carregando, demorado (acima de limiar, PROPOSTA 5 s).
- **Acessibilidade:** `aria-busy` na região. Esqueleto estático, sem animação obrigatória. Mantém o dado anterior visível quando for atualização, sem roubar foco (spec 4).

### 6.12 GeometryAnchor

- **Propósito:** ponto de ancoragem da geometria decorativa, ligado a uma região real.
- **Entradas:** `targetRegionId`, `kind` (ponto, ramo).
- **Eventos:** nenhum.
- **Estados:** neutro, ligado à seleção.
- **Acessibilidade:** `aria-hidden`, sem foco, sem eventos de ponteiro.

### 6.13 ImageBackdrop

- **Propósito:** camada de fundo com imagem escolhida pelo usuário, filtros e vinheta (`EnvironmentLayer`).
- **Entradas:** `src` (opcional), `opacity`, `position`, `intensity`, `reset`.
- **Eventos:** `change`, `reset` (restaurar padrão). **VERIFICADO** (spec 3).
- **Estados:** sem imagem (só cor base), com imagem, erro de carga (volta à cor base).
- **Acessibilidade:** decorativa, `aria-hidden`. Nunca intercepta interação. Trocar o fundo não muda layout nem dados e não reduz a legibilidade (critério de aceite). Sem carregamento remoto automático. Sem segredos na imagem (spec 8).

### 6.14 ConfirmationDialog

- **Propósito:** confirmar ação perigosa ou substituição explícita.
- **Entradas:** `title`, `consequence`, `scope`, `confirmLabel`, `danger`.
- **Eventos:** `confirm`, `cancel`.
- **Estados:** aberto, processando, erro.
- **Acessibilidade:** diálogo modal com foco preso. Foco inicial no botão seguro (cancelar). Esc cancela. O rótulo do botão diz a ação, não "OK". Nunca é a única barreira de aprovação: a inspeção vem antes. **VERIFICADO** (spec 4: confirmação adicional para ação perigosa).

### 6.15 FocusRing

- **Propósito:** indicador visível de foco de teclado, único e consistente.
- **Entradas:** `variant` (padrão, sobre imagem, sobre núcleo).
- **Eventos:** nenhum.
- **Estados:** visível apenas em foco por teclado (`:focus-visible`).
- **Acessibilidade:** contorno de 2 px em `--color-focus` com recuo de 2 px. Razão de contraste de 3:1 ou mais com o fundo adjacente (`--color-focus` tem 9,00:1 sobre o fundo). Não depende de brilho. Distinto da seleção principal: o foco de teclado e a seleção podem estar em itens diferentes e ambos são visíveis.

### 6.16 ProjectPreview

Derivado da spec 4 (ProjectFocus). Não consta da seção 9 do `.md`.

- **Propósito:** exibir a captura estática do projeto dentro do núcleo.
- **Entradas:** `captureSrc` (opcional), `projectName`, `capturedAt`.
- **Eventos:** nenhum. Sem controles internos.
- **Estados:** com captura (recorte, desaturação, gradiente de legibilidade), sem captura (identidade tipográfica ou geometria neutra), erro de carga.
- **Acessibilidade:** imagem decorativa, `alt=""`. O nome do projeto está em texto real. Não é página ao vivo (spec 4). Mostra a data da captura quando existir.

### 6.17 NextActionEditor

Derivado da spec 4. Composição de `InlineEditor` com regra de projeto injetada.

- **Propósito:** editar a próxima ação do projeto em foco.
- **Entradas:** `projectSlug`, `nextAction`, `nextActionAt`.
- **Eventos:** `save`, `cancel`. **VERIFICADO** com a API: `PATCH /api/projects/{slug}` aceita `next_action` e `next_action_at`.
- **Estados:** herdados do `InlineEditor`. Mais: projeto ativo sem próxima ação (neutro, nível "unknown" na API; não é falha), com texto "sem próxima ação".
- **Acessibilidade:** igual ao `InlineEditor`. Rótulo explícito "Próxima ação de {projeto}".

### 6.18 FreshnessIndicator

Derivado da spec 3 (SystemHeader) e 4. Não consta da seção 9 do `.md`.

- **Propósito:** indicador global ou de região da idade da última coleta e da disponibilidade do serviço.
- **Entradas:** `lastCollectedAt`, `serviceAvailable`, `thresholds`.
- **Eventos:** nenhum (abre `ContextDetail` se tiver destino).
- **Estados:** recente, desatualizado, serviço indisponível, sem coleta.
- **Acessibilidade:** texto com idade, não só cor. Mudança de estado anunciada por região `status`, sem repetição.
- **PENDÊNCIA:** decidir se `FreshnessIndicator` (agregado) e `FreshnessLabel` (por dado) continuam dois componentes ou se um é variante do outro. Ver decisão 8.

---

## 7. Telas

**VERIFICADO** (spec 3, 4, 5). A tela Hoje é a única com detalhe de seções na spec. As demais têm só módulo funcional. O "o que aparece primeiro" nas outras quatro é PROPOSTA a partir de `design.md` e da spec 5.

### 7.1 Hoje

**Objetivo:** dizer o que merece atenção agora.

**Aparece primeiro:** o núcleo de foco com o projeto selecionado e sua próxima ação. Em seguida, o trilho de ativos e as atenções.

Seções:

| Seção | Papel | Fonte dos dados |
| --- | --- | --- |
| **FocusController** | guarda entidade selecionada e origem. Selecionar não altera a regra dos três, não inicia agentes, não muda prioridade. Na entrada recupera o foco anterior válido; senão escolhe um ativo ou mostra vazio. Atualização não rouba foco. Crítico sinaliza, nunca seleciona sozinho. | estado de interface |
| **ProjectFocus** | núcleo com nome, estágio, saúde operacional, movimento, próxima ação, idade dos dados | `GET /api/today` (`active`), `GET /api/projects` |
| **ActiveProjectRail** | até três ativos, dois estados por item, seleção por clique ou teclado | `GET /api/today` |
| **DailyAttention** | alertas, bloqueios e próximas ações, ordenados por gravidade, prazo e prioridade humana, sem duplicar origem e entidade | alertas: **planejado** (`GET /api/alerts`). Hoje: `warnings` de `/api/today` e projetos ativos sem próxima ação |
| **AgentInbox** | solicitações aguardando decisão, com inspeção antes de aprovar | **planejado** (`GET /api/jobs`, `POST /api/jobs/{id}/approve`). Propostas de tarefa existem: `POST /api/tasks/{id}/approve` |
| **InfraPulse** | rede, backup, bancos, certificados, quotas, com estado e última observação | **planejado** (`GET /api/server/health`) |
| **FocusCapacity** | ativos contra o limite de três, geladeira, revisão mensal | `GET /api/today` (`active`, `parking_lot_count`, `warnings`) |

Notas:

- **VERIFICADO** A API devolve `rag` (red, yellow, green) por projeto. A spec pede dois eixos: saúde operacional e movimento, mais atualidade. `rag` não cobre isso. **PENDÊNCIA:** a API precisa expor saúde e movimento, ou a interface mostra só o que existe e marca o resto como "sem coleta". Não derivar saúde de `rag`.
- **VERIFICADO** `FocusCapacity` mostra "geladeira" na imagem. A API chama `parking_lot`. Ver decisão 2.
- A imagem mostra percentuais ("op 100% | prog 68%"). **DECISÃO** são ilustrativos. Sem métrica real, mostrar travessão ou estado qualitativo.
- O layout do trilho (cartões, lista, estágio) já existe: `GET/PUT /api/settings/today_layout`. **VERIFICADO**

### 7.2 Portfólio

**Objetivo:** ver todos os projetos e editá-los em linha.

**Aparece primeiro:** a lista de projetos, com nome, estágio, ativo, saúde e próxima ação. O projeto selecionado abre no detalhe.

- Edição em linha com validação e conflito (spec 5). A API aceita `next_action`, `next_action_at`, `stage`, `is_active`. **VERIFICADO**
- Selecionar só destaca a linha. Nada é executado (design.md).
- Arquivados ficam fora por padrão: `include_archived=false`. Arquivar não apaga (spec 4). **Arquivar não tem endpoint**: `stage: arquivado` é editável, mas não há rota própria. Tratar como edição de estágio.
- Dados: `GET /api/projects`, `PATCH /api/projects/{slug}`.

### 7.3 Agentes

**Objetivo:** ver o que os agentes fazem, propõem e esperam de aprovação.

**Aparece primeiro:** solicitações aguardando decisão, antes do histórico.

- Seções (spec 5): execuções, propostas, permissões, aprovações, erros, logs e histórico.
- Aprovar exige inspeção, escopo visível, e distingue decisão de execução (critério de aceite).
- **Planejado:** `GET/POST /api/agents`, `POST/DELETE /api/grants`, `GET /api/jobs`. Só o Hil cadastra agentes e concessões.
- Hoje existem apenas propostas de tarefa (`status: proposta`, `proposed_by`) e `POST /api/tasks/{id}/approve`. O restante mostra "sem coleta".
- Nada é executado nesta tela. Os menus são atalhos de leitura (design.md).

### 7.4 Infra & Quotas

**Objetivo:** saber se o homelab está saudável e com quota.

**Aparece primeiro:** estado agregado e os itens que não estão saudáveis, com idade da observação.

- Seções (spec 5): inventário, verificações, backups, certificados, bancos, quotas, evidência temporal.
- Cada coleta tem resultado e origem próprios.
- Falha de coleta preserva o snapshot anterior com idade e motivo.
- Dados: **planejado** (`GET /api/server/health`). Hoje só `GET /api/health`, que descreve o próprio serviço, não o servidor.

### 7.5 Conhecimento

**Objetivo:** consultar decisões, runbooks e incidentes ligados a projetos, serviços e execuções.

**Aparece primeiro:** campo de busca e os itens recentes.

- Consulta e busca. Edição humana quando autorizada (spec 5).
- Dados: **planejado** (`GET /api/projects/{slug}/decisions`, `GET/POST /api/projects/{slug}/docs`, `GET/POST /api/projects/{slug}/changes`). Não há rota de runbooks nem de incidentes na API atual.

---

### 7.1 Prioridade de conteúdo (decidida pelo Hil, 01/12/2026)

Ordem de importância no painel de projetos e agentes. Responde a duas perguntas: "o que faço agora?" e "algum agente precisa de mim?".

| # | Conteúdo | Por quê | Dado disponível |
| --- | --- | --- | --- |
| 1 | Próxima ação por projeto e atenções do dia | núcleo do painel | sim (API) |
| 2 | Aprovações pendentes dos agentes, com inspeção | único ponto em que o Hil age sobre um agente; se ficar escondido, o agente trava sem aviso | não (tarefa 03) |
| 3 | Cota de cada agente: usado, limite, resta, renova | sem isso, o agente para por limite sem aviso prévio | não (coleta de agentes) |
| 4 | Execuções, erros e logs dos agentes | responde o que rodou, o que falhou e por quê | não (coleta de agentes) |
| 5 | Idade dos dados em cada painel ("há 3 min" ou "sem coleta") | impede confiar em verde antigo | parcial (idade da API) |
| 6 | Limite de três ativos e geladeira, com escolha explícita | mantém o foco | sim (API); escolha na tela pendente |

**Pode esperar:** detalhe de bancos e tarefas dentro do Portfólio, bloco de Conhecimento, infraestrutura além do host, e cofre (fase 2).

**Faltam no protótipo e entram quando possível:**
- filtro ou busca no Portfólio, quando a lista crescer;
- data da próxima revisão de cada projeto (já existe na API), para não esquecer um projeto parado.

**Ordem de implementação:** 1 e 6 primeiro (dados já existem). Depois 2 e 4, quando a fila de aprovações e a coleta de agentes existirem. 3 junto com a coleta de cota. 5 em todos os painéis, desde o início.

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

---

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

---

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

---

## 11. Decisões pendentes do Hil

### 1. Paleta

- **Fatos:** spec e portal têm valores diferentes (seções 4.1 e 4.2). A casca atual usa uma terceira paleta de seis cores de seção.
- **Opções:**
  - A. Paleta da especificação (fundo `#101219`, destaque `#B7AEDC`, verde `#83AA95`, âmbar `#C0A16E`, vermelho `#C98285`).
  - B. Paleta do portal (fundo `#10131b`, destaque `#b8a3ff`, verde `#77dfb0`, âmbar `#f3ce84`, vermelho `#ff7b8a`).
  - C. Híbrida: fundo e destaque da especificação, semânticos do portal.
- **DECIDIDO (01/12/2026): A.** Ver seção 4.3. Os seis tons de seção da casca estão aposentados no protótipo `web/shell/index.html`, que usa um tom só.

### 2. Nome: "Geladeira" ou "parking lot"

- **Fatos:** a interface (imagem e spec) diz "geladeira". O glossário e a API dizem `parking_lot`. O glossário não define o termo.
- **Opções:** A. Interface "Geladeira", código `parking_lot`. B. Tudo "parking lot". C. Tudo "Geladeira", incluindo a API.
- **Recomendação:** A. Texto da interface em português, nome técnico estável na API (`parking_lot` não muda). Registrar "Geladeira" no glossário como termo de interface. Este PRD não altera o glossário. **PENDÊNCIA.**

### 3. Limite de três ativos: na API ou só na interface

- **Fatos:** a spec exige escolha explícita de qual projeto retirar, sem substituição automática. A API hoje avisa e não bloqueia (`warnings`).
- **Opções:** A. Só na interface. B. Na API: recusa a ativação do quarto sem indicar o projeto a retirar (409 ou 422). C. Interface com a escolha, API aceita uma operação única "ativar X e retirar Y".
- **Recomendação:** C. Interface sozinha deixa agentes e scripts burlarem o limite. A operação única mantém a regra num lugar. Enquanto isso, a interface bloqueia e a API continua só avisando. Esse é um comportamento diferente da API atual e precisa de tarefa própria. **PENDÊNCIA.**

### 4. Papel das solicitações de agentes

- **Fatos:** o glossário define **Proposta** como tarefa sugerida por agente sem a ação de criar. A spec define **Solicitação** (ação operacional com alvo, efeitos, escopo, validade e execução separada). A API planejada tem `jobs` com `approve`.
- **Opções:** A. `AgentInbox` mostra só propostas de tarefa. B. Mostra propostas e solicitações de execução, com tipos distintos. C. Só solicitações de execução.
- **Recomendação:** B, com selo de tipo em cada item, porque aprovar uma proposta cria tarefa e aprovar uma solicitação autoriza ação. As consequências são diferentes e o texto deve dizer qual. Na primeira versão, só propostas existem na API; o resto aparece como "sem coleta". **PENDÊNCIA.**

### 5. Preferências de fundo e tema

- **Fatos:** a spec pede cor base, imagem opcional, opacidade, posição, intensidade e restaurar padrão. Preferências ficam separadas e sem segredos (spec 5). A API só guarda `today_layout` hoje. A casca atual não tem imagem (design.md).
- **Opções:** A. Só cor base fixa nesta fase. B. Imagem de fundo com ajustes, guardada no navegador. C. Guardada no servidor, para valer em todos os dispositivos.
- **Recomendação:** A agora. Quando houver imagem, C, para valer no PC e na PWA (paridade entre plataformas). Exige rota de preferências (hoje só `today_layout`). Tema claro: não propor nesta fase, a spec só descreve o escuro. **PENDÊNCIA.**

### 6. Percentuais e barras

- **Fatos:** a imagem mostra barras "Operacional" e "Progresso". A spec só aceita com métrica real, denominador e origem. Nenhuma métrica dessas existe na API.
- **Opções:** A. Sem barras até haver métrica. B. Arco qualitativo (estado, sem número).
- **Recomendação:** B no núcleo, A para números. **PENDÊNCIA.**

### 7. Saúde operacional e movimento na API

- **Fatos:** a API devolve `rag`. A spec pede saúde operacional (cinco estados), movimento (quatro) e atualidade.
- **Recomendação:** abrir tarefa para expor os eixos. Até lá, mostrar "sem coleta". **PENDÊNCIA.**

### 8. Componentes `ProjectPreview`, `NextActionEditor` e `FreshnessIndicator`

- **Fato:** não estão na seção 9 do `.md`. Foram incluídos a partir do pedido.
- **Opções:** A. Manter os três como componentes. B. Tratar `NextActionEditor` como uso de `InlineEditor` e `FreshnessIndicator` como variante de `FreshnessLabel`.
- **Recomendação:** B para os dois últimos, porque a spec manda não criar abstração por semelhança superficial. Manter `ProjectPreview`. Conferir o apêndice do PDF. **PENDÊNCIA.**

---

## 12. Protótipo de referência (`web/shell/index.html`)

**Fato verificado.** O protótipo é a referência de estrutura, copy e estados vazios desta fase. Ele é HTML estático, sem build e sem API. O registro de decisões desta fase está em `.docs/design.md`, e este PRD o incorpora.

### 12.1 Moldura

- Duas regiões: menu à esquerda (248 px) e área principal. Altura de tela inteira (`100dvh`).
- Menu com três zonas: **topo** (marca com ponto violeta de 9 px e halo, subtítulo "central de comando"); **meio** (as cinco telas, em botões; a ativa tem fundo do painel 2, barra interna de 2 px na cor de destaque e peso 600); **pé** ("Servidor", com o chip "sem coleta" em âmbar, linhas host, cpu, memória, disco, uptime e containers, todas em travessão, e o link "ver infra & quotas →").
- Cabeçalho da área principal: à esquerda, `v0.1.0` com a palavra "casca"; à direita, data (dd/mm/aaaa), hora, menu de idioma e menu de usuário.
- Palco: padding de 22 px. Cada tela começa com título (20 px, peso 600) e uma frase de até 70 caracteres.
- Link de pular para o conteúdo, visível só com foco.

### 12.2 Menus e atalhos

- Idioma: "PT-BR ▾". Nota "Interface em português do Brasil." Opção English desabilitada, com rótulo "em breve".
- Usuário: avatar com a inicial, nome "Melchior" (escondido abaixo de 430 px). Nota: "Melchior aprova, edita e revela. MALICE e SIX só leem." Preferências desabilitada ("em breve"). Trocar usuário desabilitada ("pendente").
- Menus abrem com clique, fecham com Escape (devolvendo o foco ao botão) e com clique fora. Usam `aria-haspopup` e `aria-expanded`.
- Menus de linha (`⋯`) do Portfólio: Abrir detalhes, Ver bancos, Ver tarefas. Editar próxima ação e Arquivar projeto ficam desabilitadas com "em breve".

### 12.3 Blocos e painéis

- **Bloco** (`block`): borda esquerda de 2 px na cor de seção, fundo com 7 % da cor sobre o painel e um degradê suave no topo. Título em caixa alta, 13 px, na cor de seção. Texto em 13 px, muted. Rodapé com "· " na cor de seção e número em tabular.
- **Painel** (`panel`): mesmo tratamento, com cabeçalho (título e contagem à direita), subtítulo em 12 px e estado vazio.
- **Estado vazio:** borda tracejada, título "Sem dados" e uma frase do que vai aparecer ("Cada linha trará gravidade, motivo, projeto e hora"). É o padrão para qualquer dado que não existe ainda.
- **Chip:** pílula de 10 px em caixa alta. Variante de atenção em âmbar.

### 12.4 Hoje

- Frase da tela: "Calcular, não curar: o que merece atenção agora e qual é o próximo passo de cada projeto ativo."
- **Herói:** duas colunas (foco e menu dos ativos). Sobre ele, uma moldura tracejada reservada para o fundo de destaque, com o rótulo "fundo de destaque · sem imagem".
- **Foco:** círculo de 200 px com borda tracejada, iniciais "—" e a legenda "captura do projeto". Ao lado, eyebrow "projeto em foco", nome em 26 px, estágio, três estados (operação, movimento e dados) e a caixa tracejada "próxima ação".
- **Ativos:** título "Projetos ativos" e contagem "— de 3". Três linhas com número em círculo, nome, estágio e dois pontos de estado com rótulo "operação e movimento desconhecidos". Link "ver portfólio →".
- **Faixa de baixo:** Atenções (painel âmbar, "— itens") à esquerda; à direita, Agentes (chip "sem coleta"; execuções hoje, aprovações pendentes, falhas recentes) e Projetos (ativos, na geladeira, arquivados, total).
- Rodapé: "Casca visual. Nenhum coletor rodando; nenhum número foi inventado."

### 12.5 Portfólio

- Frase: "Todos os projetos, com o detalhe do escolhido acima e as ações de cada linha à direita."
- **Detalhe** (violeta): eyebrow "projeto selecionado", nome em 22 px com reticências, "estágio — · ativo —", e grade de seis campos (remote, caminho, tamanho, última atividade, operação, movimento). Nota: "Repositório, site e cofre aparecem quando houver dados."
- **Ao lado:** Bancos do projeto (verde, "— de —") e Tarefas (azul, "— abertas"), cada um com estado vazio.
- **Lista:** colunas de 24 px (número), nome (1,4 fr), estágio (80 px), ativo (54 px), saúde (72 px), próxima ação (1 fr) e ação (32 px). Linha selecionada: borda acentuada, barra interna e fundo tingido. Clicar seleciona a linha; nada é executado.
- Abaixo de 980 px, cada linha vira duas faixas, com rótulo em caixa alta ao lado de cada valor. O cabeçalho da lista some.

### 12.6 Agentes de IA

- Frase: "Os agentes à esquerda, com nome, apelido e uso da cota. À direita, a sessão com as urgências e as listas de todos eles."
- **Esquerda:** um cartão por agente. Avatar de 52 px com borda tracejada e título "Imagem do agente". Nome em 19 px, estado em caixa alta pequena, apelido, linha de uso (pílula `/usage` em mono, seguida de usado, limite, resta, renova e mensalidade) e metadados (modelo, janela de cota, última execução).
- **Direita:** painel "Sessão" (chip "todos os agentes"), com "3 mais urgentes" (cada item com marcador lateral colorido, rótulo 1º/2º/3º, texto com detalhe e hora). Abaixo, cinco abas: Execuções, Aprovações pendentes, Erros, Logs e Histórico. As abas usam o padrão de abas ARIA, com setas, Home e End.
- Textos vazios por aba: Execuções ("quem rodou, quando, com qual modelo, duração e resultado"); Aprovações ("pedido, alvo, efeitos, risco e validade; aprovar exige inspeção e é ato do melchior"); Erros ("falha, agente, tentativa e atalho para o log"); Logs ("trechos recentes, com hora, agente e origem"); Histórico ("conversas anteriores, por agente e por projeto").
- Nota fixa: "As listas são de leitura. Aprovar continua sendo ato do melchior, com inspeção antes."

### 12.7 Infra & Quotas e Conhecimento

- **Infra:** grade de blocos, cada um com a própria cor de seção: Host, Containers, Bancos SQLite, Backups, Certificados, Quotas de IA e Cofre. Todos com "sem coleta", exceto o Cofre, que tem "sem dados · fase 2".
- **Conhecimento:** grade com Decisões (bloco largo), Runbooks, Incidentes e Busca, todos com "sem dados".

### 12.8 Comportamento e acessibilidade

- Navegação por hash, com cinco rotas. Hoje é a padrão, e rota desconhecida cai em Hoje. O título da aba muda para "z-cockpit · <tela>".
- Foco visível em todos os controles (contorno de 2 px). Abas e menus com teclado completo.
- Movimento: `prefers-reduced-motion` desliga transições e animações.
- Pontos de quebra: 1300, 1150, 980, 860 e 430 px. Abaixo de 860 px, a moldura empilha: menu vira faixa no topo, telas viram botões que quebram em linha, o bloco do servidor fica só com o cabeçalho e não há rolagem horizontal.

### 12.9 Regras desta fase (de `.docs/design.md`)

- Sem imagens: nem captura de projeto, nem fundo, nem textura.
- Sem porcentagem. Número só quando houver métrica real, denominador e origem. Senão, travessão.
- Sem dado inventado. Blocos dizem "sem dados" ou "sem coleta".
- Número permitido quando é contagem observável (ativos contra o limite de três, pendências, horário).
- Sem animação obrigatória.

### 12.10 Divergências e pendências desta seção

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
