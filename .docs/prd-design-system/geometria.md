---
id: cockpit.design.prd.geometria
title: "Design system: geometria e composição"
summary: "Elementos geométricos (arcos, anel do núcleo), regras de uso decorativo, layout por largura e a linguagem visual aplicada da tela conceitual. Leia ao desenhar layout, contornos ou o orbit."
kind: reference
tags: [design, geometria, layout]
parent: cockpit.design.prd
status: draft
updated: 2026-12-06
---

# Design system: geometria e composição

## Contexto

Seção 5 do PRD: geometria decorativa (nunca carrega informação exclusiva), pontos de quebra por largura e a linguagem visual aplicada da referência `Tela conceitual Cockpit.png` (DECIDIDO em 01/12/2026, sem imagens nesta fase). Leia ao mexer em layout responsivo, contornos orgânicos ou no painel central. Tokens em [fundamentos](fundamentos.md).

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
