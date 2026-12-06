---
id: cockpit.web.infra-grafico
title: "App web: gráfico de tráfego de rede e padrão de gráficos"
summary: "Gráfico de tráfego (dados, aba Rede, lacunas, layout), padrão espelhado normativo e como o gráfico é desenhado (aparência v3, hover, troca de escala). Leia ao mexer em gráfico de série temporal."
kind: reference
tags: [web, app, infra, graficos, rede]
parent: cockpit.web
status: stable
updated: 2026-12-06
---

# App web: gráfico de tráfego de rede e padrão de gráficos

## Contexto

Tudo do gráfico de tráfego de rede: `GET /api/infra/traffic`, aba Rede, cartões do dashboard, o padrão espelhado normativo (entrada acima do zero, saída abaixo) e o desenho em SVG (escala 1/2/5, hover, custo por quadro). Leia ao criar ou alterar qualquer gráfico de série temporal. A norma geral está em [../padroes-graficos.md](../padroes-graficos.md); o Turbo Watcher em [infra.md](infra.md).

## Tráfego de rede (gráfico)

- **Dados.** `GET /api/infra/traffic?window=15m|1h|24h|7d` (ver api.md). `rx_bps`/`tx_bps` são bytes por segundo. O dashboard busca sempre `15m`; a aba Rede busca a janela escolhida.
- **Aba Rede (`#/infra/rede`).** Seção "Tráfego" no topo: seletor de janela (15 min, 1 h, 24 h, 7 d; `aria-pressed`; escolha em `sessionStorage` `cockpit.infra.traffic.window`, relida a cada carga, então o redesenho de 5 s não a perde), legenda e um gráfico por interface (física e Tailscale). Entrada (↓) é linha contínua, saída (↑) tracejada, e a legenda diz isso em palavras: a cor não é a única pista. Eixo em B/s, KB/s, MB/s (base 1024, 4 divisões, máximo "redondo" pelo pico da janela). Valores atuais e pico, e a faixa de saída do usuário ("sem faixa" quando não há), em texto acima do gráfico; esse texto também é o `aria-label` e o `<title>` do SVG. Dica ao passar o mouse ou com as setas (o gráfico recebe foco).
- **Lacunas.** Intervalo entre pontos acima de 3x o `interval_s` da resposta, valor ausente ou inválido quebra a linha (nunca vira zero). Janela sem pontos mostra "sem dado nesta janela".
- **Dashboard (`#/infra`).** Cartão "Tráfego" (2 colunas de largura em telas largas): "↓ X · ↑ Y" atuais da interface física, sparkline de 15 min (decorativa; o texto leva os valores) e link para a aba Rede. Erro, estado `unknown`/`unavailable` ou sem interface: "sem dado", nunca zero.
- **API sem a rota (404).** "Tráfego ainda não disponível no servidor" no cartão e na aba, sem quebrar o resto.
- **CPU e memória.** O cartão CPU/Memória do dashboard e a aba Host usam `GET /api/infra/live` (média de 5 s do amostrador) quando existe e está fresco; senão o valor do coletor, com o rótulo "média 1 min do coletor / janela curta". Lógica pura em `lib/live.js` (`pickMetric`), testes em `test/live.test.js`.
- **Layout (v2).** As duas interfaces ficam lado a lado (2 colunas; 1 abaixo de 700 px). Em cada cartão, o gráfico (420x150) e, ao lado, uma lista com ícones SVG: atual, pico e média de entrada (triângulo para baixo) e saída (para cima); pico tem uma barra no topo, média uma onda. As palavras ("pico de entrada") ficam em `title`/`aria-label` e num resumo oculto. Seletor: 30 s, 5 min, 15 min, 1 h | 24 h, 7 d (um só para a seção, em `sessionStorage`). 30 s e 5 min usam `window=15m` e são recortados no cliente.
- **Código.** Lógica pura em `lib/traffic.js` (`rateText`, `niceScale`, `segments`, `pathD`, `chartModel`, `trafficCard`...) e SVG em `lib/traffic-ui.js` (`createElementNS`, sem `innerHTML`, sem lib). Testes: `test/traffic.test.js` e `test/traffic-ui.test.js`.

## Padrões de gráficos (normativo)

Ver [padroes-graficos.md](../padroes-graficos.md). **Todo gráfico de série temporal do cockpit segue o padrão espelhado** (entrada/positivo acima do zero, saída/negativo abaixo; linha fina + área translúcida; cores dos tokens do zui; eixo Y legível com teto 1/2/5×10^n; marcador do valor atual e do pico; hover com linha vertical e valores exatos; lacuna = quebra, nunca zero; texto acessível com `aria-label` e resumo; respeita `prefers-reduced-motion`) **até o Hil pedir outro padrão**. Novos padrões entram na tabela daquele arquivo conforme ele os definir. Implementações: aba Rede (SVG), cartões "Tráfego Físico" e "Tráfego Tailscale" do dashboard (largura dupla, `trafficMini`, SVG) e Turbo Watcher (canvas).

## Como o gráfico é desenhado

**Aparência (v3, por feedback do Hil: "difícil de ler").** Gráfico espelhado em torno de uma linha zero central: entrada (▼, azul `--z-chart-2`) acima, saída (▲, laranja `--z-chart-5`) abaixo, cada uma com área translúcida (opacidade 0,18) e traço fino (1,4 px, `vector-effect: non-scaling-stroke`, sem tracejado). Eixo Y com rótulos no teto (+/-), no zero e grade discreta no meio; teto "redondo" 1/2/5 x 10^n que sobe na hora e desce devagar (decaimento linear de 30 s, `heldPeak`, guardado por interface e janela para sobreviver ao redesenho do fetch). Ponto e número do valor atual na ponta direita; linha pontilhada fina com rótulo "pico ..." para o pico da janela de cada direção. Passar o mouse ou usar as setas desenha uma linha vertical e mostra ↓ e ↑ interpolados no instante.

1. **Fonte.** O servidor amostra os contadores das interfaces a cada 5 s e guarda num buffer circular (ring buffer) em memória; 24 h e 7 d vêm do histórico gravado. `GET /api/infra/traffic` devolve esses pontos (`ts`, `rx_bps`, `tx_bps`).
2. **Busca.** O front busca a cada 5 s (agendador de `lib/refresh.js`, inalterado). 30 s e 5 min pedem `15m` e cortam no cliente.
3. **Desenho.** Cada série é um `<path>` poligonal (`M x y L x y ...`) em SVG. Pontos ausentes ou separados por mais de 3 intervalos quebram a linha (novo `M`): lacuna nunca é ligada nem vira zero.
4. **Janela e atraso.** Nas escalas curtas (30 s, 5 min, 15 min, 1 h) o gráfico é redesenhado a cada 500 ms para o instante `agora - 15 s`, interpolando linearmente entre os dois pontos reais ao redor (sempre existem, por causa do atraso). O eixo X desliza continuamente; borda esquerda e direita são pontos interpolados. O "agora" vem do `sampled_at` do servidor mais o tempo decorrido no navegador (sem erro de relógio). Eixo X conta a partir de agora (ex. 30 s: -45 s, -30 s, -15 s). 24 h e 7 d não animam: redesenham a cada busca.
5. **Quadros.** Cada quadro só reescreve o atributo `d` dos paths existentes (`setAttribute`), sem criar SVG: não pisca, não perde foco nem dica. Os valores "atuais" da lista acompanham o ponto interpolado (por isso também ~15 s atrasados); pico e média são da janela. O cabeçalho avisa "exibindo com 15 s de atraso".
6. **Pausa.** Um único `setInterval` de 500 ms (`createLoop`) roda só com aba visível e ao menos um gráfico vivo; gráfico fora da tela (IntersectionObserver) é pulado; gráfico removido do DOM (troca de rota/aba ou redesenho) é descartado no próximo quadro e o intervalo para quando não sobra nenhum.

### Hover, troca de escala e custo por quadro

- **Hover.** O ponteiro é convertido com a matriz do próprio SVG (`getScreenCTM().inverse()`), então letterbox, escala CSS e padding não causam erro. O cursor guarda o x em unidades do viewBox; x <-> instante usa a mesma escala dos paths (`xToTime`/`timeToX` sobre a janela desenhada, que já inclui os 15 s de atraso), então linha, pontos e valores coincidem. Atualiza em `pointermove` com `requestAnimationFrame`, sem criar nós; a dica flutuante fica presa dentro do cartão (`clampTip`). O cursor sobrevive ao redesenho de 5 s (`hoverMemo`).
- **Troca de escala.** 30 s, 5 min e 15 min não recarregam nem buscam: recortam os pontos de 15 min já em memória e redesenham na hora. 1 h, 24 h e 7 d redesenham na hora com o cache (ou com os pontos à mão e o selo "carregando…") e buscam em segundo plano. Só o conteúdo da seção é refeito; o cartão não esvazia.
- **Custo.** Quadro de 500 ms: cerca de 1,5 ms de script para os dois gráficos (15 min e 1 h). Clique até a pintura: 20-50 ms. O IntersectionObserver de cada gráfico é desconectado quando ele sai do DOM.
- **Cartão "Rede (geral)".** Mostra "N de M alvos respondendo", latência média, o alvo mais lento (com nome), total de falhas seguidas e a idade da medição (selo). O parágrafo explicativo só aparece quando há motivo (sem alvos, dado antigo, alvo sem resposta ou fora da faixa). Lógica em `lib/network-summary.js`.
