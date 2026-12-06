---
id: cockpit.design.principios
title: "Princípios de interface do cockpit (v2)"
summary: "Norma do front: dez princípios de UI, regras complementares, contrato do componente de status e inventário de chips. Leia antes de criar ou revisar qualquer tela; vale sobre documento antigo."
kind: decision
tags: [design, ui, principios, status, chips]
parent: cockpit.design
status: stable
updated: 2026-12-06
---

# Princípios de interface do cockpit (v2)

## Contexto

Norma do front (`web/app`) para **toda tela nova ou revisada**, consolidada em 04/12/2026: dez princípios (dashboard simples primeiro, abas como páginas, poucos chips, `Meter` nativo, série espelhada, busca, atualização só com a tela visível, acessibilidade, grade de cartões), regras complementares, o contrato do componente de status e o inventário de chips. Se algo aqui conflitar com documento antigo, vale este. Origem e links em [Origem e estado](#origem-e-estado); plano de aplicação em [plano-ui-v2.md](plano-ui-v2.md).

## Origem e estado

Norma do front (`web/app`). Extraída do que já está construído em **Infra & Quotas** (`views/infra.js`, `lib/quota-ui.js`, `lib/quota-view.js`, `lib/quota-search.js`, `lib/infra-dash.js`, `lib/refresh.js`) e das decisões registradas em [app-web.md](app-web.md) e [padroes-graficos.md](padroes-graficos.md). Vale para **toda tela nova ou revisada**. O plano de aplicação está em [plano-ui-v2.md](plano-ui-v2.md).

Estado: **decisão** (consolidada em 04/12/2026 a partir do pedido do Hil). Se algo aqui conflitar com documento antigo, vale este.

## Os dez princípios

### 1. Dashboard simples primeiro

A página de entrada de cada área mostra **só números e o que está em alerta**.

- Faixa "Em alerta" no topo: só itens com falha, desatualizados, sem dado ou em aviso/perigo; cada item é um link para onde se resolve. Nada em alerta e dado recente: uma linha "Tudo em ordem" (verde só nessa condição).
- Cartões de número, cada um link para a página do assunto. Sem dado ou desatualizado: o cartão diz "sem dado", **nunca verde**.
- Referência: `dashboard()` em `views/infra.js`, `dashboardAlerts`/`dashboardCards` em `lib/infra-dash.js`.

### 2. Abas são páginas separadas

Cada aba é uma rota própria (`#/<tela>/<aba>`), que **busca só o que desenha**. Trocar de aba recarrega a página (o agendador reinicia) e o foco vai ao título. Aba inválida volta ao dashboard da tela. Nada de "tudo numa tela só" com rolagem infinita.

- Referência: `#/infra/<aba>`, `tabBar()` em `views/infra.js`, `route.section` em `lib/router.js`.

### 3. Hierarquia por cliques

O mais importante fica visível sem clicar; o menos importante exige mais cliques.

| Nível | Onde | O que mostra |
| --- | --- | --- |
| 0 | dashboard da tela | números e alertas |
| 1 | aba | lista em cartões ou tabela, com o essencial por item |
| 2 | detalhe (`#/<tela>/<aba>/<item>` ou `#/<tela>/<item>`) | tudo do item, medidores de barra, histórico |

O detalhe tem botão **"Voltar para ..."** no lugar da busca (link real, não `history.back()`), foco no título ao abrir, item inválido volta à lista. Referência: `quotaDetail()` em `lib/quota-ui.js`.

### 4. Poucos chips; status único com ícone + cor + tempo

- **No máximo 1 a 2 chips por bloco**, e só quando combinam **dado + ícone + cor** (ex.: contador "3" no cabeçalho de "Aprovações pendentes"). Categoria (tipo, escopo, slug, estágio) é **texto simples** ou coluna, não chip.
- **"Em dia" e "ok" são o mesmo estado**: um só elemento, ícone de check + tempo ("✓ há 2 min"), **sem chip**.
- **Falha**: ícone × + cor danger + tempo. **Desatualizado**: ícone △ + cor warn + tempo. **Sem dado**: ícone ○ neutro + "sem dado".
- **Não repetir selo de idade em cada linha**: uma indicação por bloco quando todas as linhas compartilham o horário; por linha só quando divergem (`sharedTs` em `lib/quota-view.js`).
- Invariante herdada (testada em `lib/pulse.js`): **nunca verde sem `state=ok`**. Desatualizado, falha e sem dado nunca viram check.
- Implementação única: `lib/status-ui.js` (tarefa [17](../.todo/17-status-ui-helper.md)). Nenhuma tela monta chip de estado à mão.

### 5. Medidores: Meter nativo para os ~3 mais importantes, resto em números

- No cartão: até **3** `<meter class="z-progress">` (colorido pelo navegador segundo `low`/`high`/`optimum`; sem barra segmentada), escolhidos pelo maior uso/risco. O resto vira número compacto sem barra.
- O **medidor de recurso `z-meter` (barra segmentada)** só aparece na página de detalhe.
- **Faixas de aviso/perigo vêm da configuração do usuário** (`GET /api/settings/thresholds`), **nunca fixas no código**. Sem faixa configurada: `<progress>` neutro, sem veredito de cor.
- Referência: `nativeMeter()`/`topMeters()` em `lib/quota-ui.js`/`lib/quota-view.js`.

### 6. Série temporal no padrão espelhado

Todo gráfico temporal segue [padroes-graficos.md](padroes-graficos.md) (entrada acima, saída abaixo, lacuna quebra a linha, teto 1/2/5, texto acessível). Geometria compartilhada: `lib/traffic.js` (SVG) e `lib/turbo.js` (canvas).

### 7. Busca inteligente

Listas com mais de ~8 itens têm campo de busca:

- minúsculas sem acento, substring, **aliases** (agente/provedor, estado, janela), 1 erro de digitação em termos de 4+ letras;
- atalho **`/`** foca, **Esc** limpa; contador "N de M"; estado vazio com botão "Limpar filtros"; realce com `<mark>` só em nós de texto;
- estado (busca, filtros, ordem) em **`sessionStorage`**, relido a cada desenho; filtrar **redesenha no lugar**, sem depender de busca nova à API.
- Implementação genérica: `lib/smart-search.js` (tarefa [18](../.todo/18-busca-inteligente-generica.md)), extraída de `lib/quota-search.js`.

### 8. Atualização ao vivo só com a tela visível

Agendador `lib/refresh.js`: aba visível **e** rota ativa **e** online; uma busca por vez; recuo em erro; não redesenha com diálogo aberto, campo em foco ou seleção; redesenha só se os dados mudaram. Intervalo declarado na view (`export const refresh = { intervalMs: REFRESH.fastMs | REFRESH.slowMs }`); números só em `lib/config.js`.

### 9. Acessibilidade

- Ícone nunca sozinho: `role="img"` + `aria-label`/`title` com o estado em palavras; o formato muda por tom (✓ △ × ○), então a cor não é a única pista.
- Foco visível; foco no título ao trocar de rota/aba/detalhe; foco devolvido ao botão que abriu um diálogo.
- Texto da API só como nó de texto (`h()` em `lib/dom.js`); sem `innerHTML`.

### 10. Cartões em grade responsiva

Itens comparáveis (agentes, projetos ativos, serviços) em cartões numa grade `auto-fill` (`minmax(280px, 1fr)`), 1 coluna no celular. Tabela só para listas longas e homogêneas (tarefas, execuções, bancos).

## Regras complementares (decididas neste plano)

- **Ações**: no máximo 1 ação primária visível por item (botão); as demais num menu "Mais" (`<details>` nativo). Ação que **executa** algo (job) sempre passa por confirmação e pela aprovação do Hil.
- **Escrita**: sem sessão, a escrita leva ao login (`cockpit-api.js`); 403/409/422 viram `z-alert` com a mensagem do servidor.
- **Paridade**: o que vale no desktop vale no celular (sem esconder função; só reorganizar).
- **Números de faixa**: qualquer número que decida cor é do usuário (`settings/thresholds`). Se a chave não existe, o item mostra o valor sem cor e o plano registra a chave que falta.

## Componente de status (contrato)

`lib/status-ui.js` exporta (tarefa 17):

```js
// estado normalizado: "ok" | "warn" | "fail" | "stale" | "unknown" | "na"
statusOf({ state, level })            // pura: estado de observação + nível de saúde -> um estado só
status({ kind, at, ageS, label, live, words })  // elemento: ícone + (cor via data-kind) + texto "há 2 min"
countBadge(n, tone)                   // o único "chip" permitido: contador no cabeçalho do bloco
```

Regras de `statusOf` (espelham `pulseBadges` de `lib/pulse.js`):

| `state` da observação | `level` | resultado |
| --- | --- | --- |
| `ok` | `green` ou ausente | `ok` (✓) |
| `ok` | `yellow` | `warn` (△) |
| `ok` | `red` | `fail` (×) |
| `stale` | qualquer | `stale` (△, "desatualizado") |
| `failed` | qualquer | `fail` (×, "falha") |
| `unknown` / ausente | qualquer | `unknown` (○, "sem dado") |
| `na` | qualquer | `na` (texto "não se aplica", sem ícone de cor) |

O elemento mantém os atributos `data-age-s`, `data-rendered`, `data-age-prefix`, `data-age-label` (e `data-age-live` quando é a idade da própria resposta) e termina com **um nó de texto**: o relógio de `app.js` reescreve `el.lastChild.data` entre buscas.

## Inventário de chips (04/12/2026, `grep chip(|levelChip(|ageBadge(`)

109 ocorrências em 15 arquivos. Classificação e destino:

| Categoria | Exemplos (arquivo) | Destino |
| --- | --- | --- |
| Idade / frescor (`ageBadge`) | cabeçalhos de quase todas as telas; linhas de Infra (`infra.js` 195, 216, 308, 333), `pulse-ui.js` 20 | `status()` uma vez por bloco; por linha só se divergir |
| Estado + nível (dois chips) | `stateChips` (`infra.js` 177), `pulseRow` (`pulse-ui.js` 24-25), coletores (`infra.js` 373) | `status(statusOf(...))`: um elemento |
| Saúde RAG (`levelChip`) | Portfólio (tabela, detalhe, eixos), Hoje (projetos), Bancos | `status()` com `kind` do nível; detalhe dos eixos só na aba Saúde |
| Estado de fluxo (job, run, tarefa, PRD) | `agentes.js` 113, 167; `tarefas.js` 45; `prds.js` 44 | texto + ícone pequeno de estado (`flowState()` em `status-ui.js`), sem chip; só `requested`/`failed` com cor |
| Categoria (tipo, escopo, slug, estágio, ambiente) | `agentes.js` 111, 135, 182, 191; `conhecimento.js` 61; `acessos.js` 40; `portfolio.js` 57, 215; `prds.js` 41; `memoria.js` 44 | texto simples / coluna |
| Contador no cabeçalho | "Aprovações pendentes" (`hoje.js` 113), "Incidentes" (`hoje.js` 132, `conhecimento.js` 76), "Em alerta" (`infra.js` 83), "Tarefas propostas" (`agentes.js` 151) | `countBadge()`; zero = sem badge |
| Resumo em fila de chips | `agentes.js` 48-52 (5 chips), `pulse-ui.js` 12-14, `infra.js` 354-355 (bancos) | cartões de número no dashboard (princípio 1) |
| Retorno de ação ("salvo") | `portfolio.js` 95 | texto de status (`role=status`) que some, ou toast |
| Sinalizadores de banco | `bancos.js` 43-45 | um ícone de aviso + texto na coluna "Observação" |
| Ativo / parking lot | `portfolio.js` 58, 74 | coluna/ícone; no detalhe, o interruptor já diz |

Fora do escopo do inventário: `lib/turbo*.js` (selo do modal Turbo, que é "ao vivo" e já segue o padrão) e `config.js` 35 ("desligado", vira texto).
