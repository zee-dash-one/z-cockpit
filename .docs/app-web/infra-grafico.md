---
id: cockpit.web.infra-grafico
title: "Web app: network traffic chart and chart pattern"
summary: "Traffic chart (data, network tab, gaps, layout), normative mirrored pattern and how the chart is drawn (v3 look, hover, scale switch). Read when touching a time series chart."
kind: reference
tags: [web, app, infra, graficos, rede]
parent: cockpit.web
status: stable
updated: 2026-12-28
---

# Web app: network traffic chart and chart pattern

## Context

Everything about the network traffic chart: `GET /api/infra/traffic`, the **Rede** (Network) tab, the dashboard cards, the normative mirrored pattern (inbound above zero, outbound below) and the SVG drawing (1/2/5 scale, hover, cost per frame). Read when creating or changing any time series chart. The general standard is in [../padroes-graficos.md](../padroes-graficos.md); the Turbo Watcher in [infra.md](infra.md).

## Network traffic (chart)

- **Data.** `GET /api/infra/traffic?window=15m|1h|24h|7d` (see api.md). `rx_bps`/`tx_bps` are bytes per second. The dashboard always fetches `15m`; the **Rede** tab fetches the chosen window.
- **Rede tab (`#/infra/rede`).** **Tráfego** (Traffic) section at the top: window selector (15 min, 1 h, 24 h, 7 d; `aria-pressed`; choice in `sessionStorage` `cockpit.infra.traffic.window`, reread on each load, so the 5 s redraw does not lose it), legend and one chart per interface (physical and Tailscale). Inbound (↓) is a solid line, outbound (↑) dashed, and the legend says so in words: color is not the only clue. Axis in B/s, KB/s, MB/s (base 1024, 4 divisions, "round" maximum from the window peak). Current values and peak, and the user's outbound threshold band ("sem faixa" (no band) when there is none), in text above the chart; that text is also the `aria-label` and the `<title>` of the SVG. Tooltip on mouse over or with the arrow keys (the chart receives focus).
- **Gaps.** An interval between points above 3x the response `interval_s`, or a missing or invalid value, breaks the line (never becomes zero). A window with no points shows "sem dado nesta janela" (no data in this window).
- **Dashboard (`#/infra`).** **Tráfego** card (2 columns wide on wide screens): current "↓ X · ↑ Y" of the physical interface, 15 min sparkline (decorative; the text carries the values) and a link to the **Rede** tab. Error, `unknown`/`unavailable` state or no interface: "sem dado" (no data), never zero.
- **API without the route (404).** "Tráfego ainda não disponível no servidor" (Traffic not yet available on the server) on the card and on the tab, without breaking the rest.
- **CPU and memory.** The dashboard CPU/Memory card and the **Host** tab use `GET /api/infra/live` (5 s average from the sampler) when it exists and is fresh; otherwise the collector value, with the label "média 1 min do coletor / janela curta" (collector 1 min average / short window). Pure logic in `lib/live.js` (`pickMetric`), tests in `test/live.test.js`.
- **Layout (v2).** The two interfaces sit side by side (2 columns; 1 below 700 px). In each card, the chart (420x150) and, beside it, a list with SVG icons: current, peak and average of inbound (triangle pointing down) and outbound (pointing up); peak has a bar on top, average a wave. The words ("pico de entrada", inbound peak) are in `title`/`aria-label` and in a hidden summary. Selector: 30 s, 5 min, 15 min, 1 h | 24 h, 7 d (a single one for the section, in `sessionStorage`). 30 s and 5 min use `window=15m` and are clipped on the client.
- **Code.** Pure logic in `lib/traffic.js` (`rateText`, `niceScale`, `segments`, `pathD`, `chartModel`, `trafficCard`...) and SVG in `lib/traffic-ui.js` (`createElementNS`, no `innerHTML`, no lib). Tests: `test/traffic.test.js` and `test/traffic-ui.test.js`.

## Chart patterns (normative)

See [padroes-graficos.md](../padroes-graficos.md). **Every time series chart in the cockpit follows the mirrored pattern** (inbound/positive above zero, outbound/negative below; thin line + translucent area; colors from zui tokens; readable Y axis with a 1/2/5×10^n ceiling; marker for the current value and the peak; hover with a vertical line and exact values; gap = break, never zero; accessible text with `aria-label` and summary; respects `prefers-reduced-motion`) **until Hil asks for another pattern**. New patterns enter the table in that file as Hil defines them. Implementations: the **Rede** tab (SVG), the **Tráfego Físico** (Physical Traffic) and **Tráfego Tailscale** (Tailscale Traffic) dashboard cards (double width, `trafficMini`, SVG) and Turbo Watcher (canvas).

## How the chart is drawn

**Appearance (v3, from Hil's feedback: "hard to read").** Chart mirrored around a central zero line: inbound (▼, blue `--z-chart-2`) above, outbound (▲, orange `--z-chart-5`) below, each with a translucent area (opacity 0.18) and a thin stroke (1.4 px, `vector-effect: non-scaling-stroke`, no dashes). Y axis with labels at the ceiling (+/-), at zero and a discreet grid in the middle; "round" 1/2/5 x 10^n ceiling that rises immediately and descends slowly (30 s linear decay, `heldPeak`, stored per interface and window to survive the fetch redraw). Dot and number of the current value at the right end; thin dotted line labelled "pico ..." (peak) for the window peak of each direction. Moving the mouse or using the arrows draws a vertical line and shows ↓ and ↑ interpolated at that instant.

1. **Source.** The server samples the interface counters every 5 s and keeps them in a ring buffer in memory; 24 h and 7 d come from the stored history. `GET /api/infra/traffic` returns those points (`ts`, `rx_bps`, `tx_bps`).
2. **Fetch.** The front end fetches every 5 s (scheduler from `lib/refresh.js`, unchanged). 30 s and 5 min request `15m` and clip on the client.
3. **Drawing.** Each series is a polygonal `<path>` (`M x y L x y ...`) in SVG. Missing points or points separated by more than 3 intervals break the line (new `M`): a gap is never joined and never becomes zero.
4. **Window and delay.** On the short scales (30 s, 5 min, 15 min, 1 h) the chart is redrawn every 500 ms for the instant `agora - 15 s` (now minus 15 s), interpolating linearly between the two real points around it (they always exist, because of the delay). The X axis slides continuously; left and right edges are interpolated points. "Now" comes from the server's `sampled_at` plus the time elapsed in the browser (no clock error). The X axis counts from now (e.g. 30 s: -45 s, -30 s, -15 s). 24 h and 7 d do not animate: they redraw on each fetch.
5. **Frames.** Each frame only rewrites the `d` attribute of the existing paths (`setAttribute`), without creating SVG: no flicker, no lost focus or tooltip. The "current" values in the list follow the interpolated point (so also ~15 s behind); peak and average are those of the window. The header warns "exibindo com 15 s de atraso" (showing with a 15 s delay).
6. **Pause.** A single 500 ms `setInterval` (`createLoop`) runs only with the tab visible and at least one live chart; an off-screen chart (IntersectionObserver) is skipped; a chart removed from the DOM (route/tab change or redraw) is discarded on the next frame and the interval stops when none are left.

### Hover, scale switch and cost per frame

- **Hover.** The pointer is converted with the matrix of the SVG itself (`getScreenCTM().inverse()`), so letterbox, CSS scale and padding cause no error. The cursor keeps x in viewBox units; x <-> instant uses the same scale as the paths (`xToTime`/`timeToX` over the drawn window, which already includes the 15 s delay), so line, dots and values match. Updates on `pointermove` with `requestAnimationFrame`, without creating nodes; the floating tooltip is kept inside the card (`clampTip`). The cursor survives the 5 s redraw (`hoverMemo`).
- **Scale switch.** 30 s, 5 min and 15 min neither reload nor fetch: they clip the 15 min points already in memory and redraw right away. 1 h, 24 h and 7 d redraw right away from the cache (or from the points at hand with the "carregando…" (loading) badge) and fetch in the background. Only the section content is rebuilt; the card does not empty.
- **Cost.** 500 ms frame: about 1.5 ms of script for the two charts (15 min and 1 h). Click to paint: 20-50 ms. Each chart's IntersectionObserver is disconnected when it leaves the DOM.
- **Rede (geral) card** (Network, overall). Shows "N de M alvos respondendo" (N of M targets responding), average latency, the slowest target (with name), total consecutive failures and the age of the measurement (badge). The explanatory paragraph only appears when there is a reason (no targets, old data, target not responding or out of band). Logic in `lib/network-summary.js`.
