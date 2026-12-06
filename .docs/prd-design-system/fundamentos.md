---
id: cockpit.design.prd.fundamentos
title: "Design system: fundamentos (cores, tipografia, espaço, raio, brilho)"
summary: "Tokens do design system: paletas (spec e portal), paleta adotada, estados e símbolos, tipografia mono, espaçamento, raios, linhas, brilho, transição e profundidade. Leia ao definir CSS ou tokens."
kind: reference
tags: [design, tokens, cores, tipografia]
parent: cockpit.design.prd
status: draft
updated: 2026-12-06
---

# Design system: fundamentos (cores, tipografia, espaço, raio, brilho)

## Contexto

Fundamentos visuais do design system: seções 4.1 a 4.12 do PRD. Os nomes de token são PROPOSTA; cores e tipografia adotadas estão marcadas como DECIDIDO (01/12/2026, aplicado em `web/shell/index.html`). Leia ao escrever CSS, tokens ou ao conferir contraste. Mapeamento de estado em [4.5](#45-mapeamento-de-estado-para-cor-e-símbolo); tipografia em [4.6](#46-tipografia); a decisão da paleta ainda aparece em [decisões pendentes](decisoes.md#1-paleta).

## 4. Fundamentos

Os nomes de token são PROPOSTA. Os valores de cor com fonte estão marcados.

## 4.1 Cores — paleta da especificação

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

## 4.2 Cores — paleta do portal

Fonte: portal existente, via pedido do Hil.

| Papel | Valor | Contraste sobre `#10131b` |
| --- | --- | --- |
| fundo | `#10131b` | — |
| destaque | `#b8a3ff` | 8,59 |
| verde | `#77dfb0` | 11,46 |
| âmbar | `#f3ce84` | 12,35 |
| vermelho | `#ff7b8a` | 7,47 |

## 4.3 Paleta adotada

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

## 4.4 Cores — texto e estados auxiliares

| Token | Valor | Fonte |
| --- | --- | --- |
| `--color-text` | `#EDEDED` | **VERIFICADO** cor base do SVG de anatomia |
| `--color-text-muted` | `#B8B6CF` | **VERIFICADO** cor do texto mono do SVG de anatomia |
| `--color-line` | `#55556E` | **VERIFICADO** traço das regiões no SVG de anatomia |
| `--color-surface-selected` | `#333247` | **VERIFICADO** item ativo no SVG de anatomia |
| `--color-na` | `--color-text-muted`, contorno vazado | PROPOSTA |

## 4.5 Mapeamento de estado para cor e símbolo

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

## 4.6 Tipografia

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

## 4.7 Espaçamento

PROPOSTA. Escala de 4 px: `--space-1` 4, `--space-2` 8, `--space-3` 12, `--space-4` 16, `--space-5` 24, `--space-6` 32, `--space-7` 48. Gutter mínimo lateral em tela estreita: 16 px.

## 4.8 Raios e chanfro

**DECIDIDO (aplicado).**

| Token | Valor | Uso |
| --- | --- | --- |
| `--r-sm` | 6 px | botões, cartões, linhas de lista |
| `--r-md` | 10 px | menus, cartão de solicitação |
| `--r-lg` | 22 px | painéis das demais telas, bloco de infraestrutura |
| `--r-xl` | 40 px | contornos orgânicos (projetos ativos, atenções, agentes pendentes, regra dos três) |
| `--chamfer` | 12 px | canto inferior direito cortado nos cartões de projeto e nas linhas do Portfólio |
| pílula | 999 px | próxima ação, chips |

## 4.9 Espessura de linha

PROPOSTA. **VERIFICADO** a spec pede linhas finas.

| Token | Valor | Uso |
| --- | --- | --- |
| `--line-hairline` | 1 px | divisores, bordas |
| `--line-geometry` | 1 px | conexões e arcos finos |
| `--line-arc` | 4 px | arco de estado do núcleo |
| `--line-focus` | 2 px | contorno de foco de teclado |

## 4.10 Brilho e transparência

PROPOSTA.

| Token | Valor | Uso |
| --- | --- | --- |
| `--glow-focus` | `0 0 12px` com `--color-focus` a 35% | só a seleção principal |
| `--alpha-geometry` | 35% a 60% | geometria decorativa |
| `--alpha-backdrop` | padrão 0%, ajustável 0 a 100% pelo usuário | imagem de fundo |
| `--alpha-scrim` | 60% de `--color-bg` | gradiente de legibilidade sobre imagem |

Regra: brilho nunca é a única marca da seleção. A seleção também aumenta contraste e mostra detalhes.

## 4.11 Duração de transição

PROPOSTA. **VERIFICADO** a spec pede transições breves e interrompíveis.

| Token | Valor | Uso |
| --- | --- | --- |
| `--motion-fast` | 120 ms | hover, foco |
| `--motion-base` | 200 ms | troca de seleção, abrir/fechar detalhe |
| `--motion-slow` | 320 ms | reflow de layout |
| `--motion-ease` | `cubic-bezier(.2,0,0,1)` | padrão |

Com redução de movimento, todas as durações viram 0 ms e arcos não animam.

## 4.12 Níveis de profundidade

PROPOSTA.

| Nível | Camada | Notas |
| --- | --- | --- |
| 0 | `EnvironmentLayer` (cor, imagem, vinheta) | nunca intercepta interação |
| 1 | `GeometryLayer` | decorativa, sem eventos |
| 2 | conteúdo (cartões, listas) | superfície `--color-surface` |
| 3 | seleção principal | contorno luminoso e contraste maior |
| 4 | `ContextDetail` | superfície de inspeção |
| 5 | `ConfirmationDialog` e feedback | acima de tudo, com foco preso |
