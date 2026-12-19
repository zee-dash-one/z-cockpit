---
id: cockpit.web.libs
title: "App web: bibliotecas lib/* e atualização ao vivo"
summary: "Papel de cada arquivo de web/app/lib (refresh, dom, router, errors, ui, forms, crud, pulse...) e o agendador de atualização ao vivo. Leia ao mexer em lib/* ou no ritmo de refresh das telas."
kind: reference
tags: [web, app, lib, refresh]
parent: cockpit.web
status: stable
updated: 2026-12-18
---

# App web: bibliotecas lib/* e atualização ao vivo

## Contexto

Mapa de `web/app/lib/`: cada módulo e o que ele faz, mais o agendador de atualização ao vivo (`lib/refresh.js`, números em `lib/config.js`). Leia ao criar ou alterar uma biblioteca, ao mudar o intervalo de uma tela ou ao depurar requisições em segundo plano. A casca está em [casca.md](casca.md).

## Arquivos de lib/

| Arquivo | Papel |
| --- | --- |
| `lib/refs.js` | única fonte do nome e do link de tarefa (`projeto#código`), documento e PRD; `linkifyRefs(texto)` vira links as referências e os links do cockpit que o agente escreve (nós DOM, nunca innerHTML). O lado do servidor é `server/taskref.py` (mesmo hash, conferido em `refs.test.js`). Quem mostra tarefa, execução ou relatório importa daqui; não monte `projeto/código` à mão |
| `lib/refresh.js` | agendador central (puro: relógio, `document` e `navigator` entram por `env`; testado com relógio falso) |
| `lib/config.js` | único lugar com os números de atualização (piso, 5 s, 30 s, recuo, jitter) |
| `lib/net.js` | repassa o `AbortSignal` da carga às leituras (só GET) |
| `lib/focus.js` | devolve o foco ao mesmo elemento depois de redesenhar |
| `lib/dom.js` | `h(tag, attrs, ...filhos)`: texto da API entra só como nó de texto ou valor de atributo; sem `innerHTML`; remove ANSI e controles (NUL) |
| `lib/format.js` | idade, tamanho, data, RAG para chip/medidor (puro) |
| `lib/router.js` | `parseHash`, `sameRoute` (puro; a aba do Infra conta como outra página) |
| `lib/errors.js` | `errorMessage`, `loadAll` (falha de um bloco não derruba a tela), `fingerprint` |
| `lib/orbit-map.js` | API para o JSON do z-orbit (puro, nunca inventa dado) |
| `lib/ui.js` | construtores de marcação do zui (painel, alerta, medidor, tabela, diálogo); `chip` só sobrevive no selo "atualizado" do topo (`app.js`) |
| `lib/menu-dismiss.js` | fecha a árvore de menus (`details.app-menu` e painéis em outra parte do DOM) no clique fora, troca de menu em um clique, Escape no nível ativo e limpa listeners ao desmontar; testado em `test/menu-dismiss.test.js` |
| `lib/bell.js` | sininho de alertas do topo (`createBell`, `summarize`): só leitura, testado em `test/bell.test.js` |
| `lib/status-ui.js` | único construtor de estado: ícone + cor (`data-kind`) + tempo (`status`), contador de bloco (`countBadge`), estado de fluxo (`flowState`); testado em `test/status-ui.test.js` |
| `lib/smart-search.js` | busca inteligente genérica: normalização sem acento, aliases, 1 erro de digitação, realce, atalho `/`, `searchBox`, `makeViewStore` (filtros lembrados) |
| `lib/sections.js` | abas por tela (`SECTIONS`, `sectionFor`): segundo segmento do hash |
| `lib/portfolio-view.js` | ordenação, contadores e termos de busca do Portfólio (regra dos 3 ativos) |
| `lib/agents-view.js` | cartões, alertas, última execução e termos de busca da tela Agentes |
| `lib/forms.js` | validadores que espelham os modelos Pydantic (`extra="forbid"`), montagem dos corpos (só campos do modelo; PATCH só o que mudou) e mapeamento de erros 422 para campos (puro, testado) |
| `lib/crud.js` | formulário guiado por campos (na janela do editor de documento), diálogo de segredo de uso único, filtros e seletor de projeto |
| `lib/doc-shell.js`, `lib/doc-window.js`, `lib/doc-editor.js`, `lib/rich-editor.js`, `lib/rich-md.js`, `lib/md-edit-ops.js` | editor de documento: layout, janela, abas Markdown/Prévia, conversão Markdown e texto renderizado; ver [editor-documento.md](editor-documento.md) |
| `lib/kn-data.js`, `lib/kn-ui.js`, `lib/md.js` | tela Conhecimento: ajudas puras (tokens, árvore, links, carga por seção), construtores de DOM e Markdown seguro; ver [conhecimento.md](conhecimento.md) |
| `lib/tablestate.js` | preserva busca, ordenação, tamanho e página das tabelas entre atualizações |
| `lib/pulse.js` / `lib/pulse-ui.js` | InfraPulse: estado -> selo e tom (invariante: nunca verde sem `state=ok`), pior nível, links das linhas, agrupamento de quotas; o card reaproveitado por Hoje e Infra & Quotas |
| `lib/raw.js` | POST cru, só para ler o `confirm_token` do 428 do approve |
| `lib/run-report-ui.js` | relatório da execução em seções fixas, links de referência e `report.actions` renderizadas por `delivery-actions-ui.js` |
| `lib/delivery-actions-ui.js` | ações fixas do relatório (Publicar front, Instalar código e reiniciar, Reiniciar Cockpit): alvo, commit, efeito, estado do job, bloqueio de duplicata e clique único que cria, aprova com `confirm_token` e acompanha o job; testado em `test/delivery-actions.test.js` |

## Atualização ao vivo

Um agendador por tela (`lib/refresh.js`), criado depois da primeira carga e destruído ao trocar de rota.

- **Card "Sonda" no dashboard do Infra** (`#/infra`): `<details>/<summary>` nativo, fechado mostra o resumo ("6 alvos · todos ok", "2 em alerta", "Nenhuma sonda cadastrada"); aberto, uma grade de 2 colunas (1 coluna abaixo de 520 px; ordem de cadastro, a gravidade aparece na bolinha e na faixa "Em alerta") com um item por alvo de `GET /api/network` (`targets`), só nome e bolinha, com espaço entre a barra do resumo e a lista; o anel de foco fica por dentro do item (`outline-offset` negativo), sem cobrir a borda. Verde só com `state ok` e `level green`; aviso e perigo seguem o `level` do servidor (sem limiar novo); desligado, desatualizado sem nível, sem dado: cinza. A bolinha tem `role=img`, `aria-label` e `title` com o estado em palavras ("ok · 14 ms") e o formato muda por tom (● ▲ ■ ○), então não depende só da cor. Cada item leva a `#/infra/rede`. Lógica pura em `lib/infra-dash.js` (`probeTarget`, `probeCard`, testados). O aberto/fechado fica em variável de módulo e em `sessionStorage` (`cockpit.infra.sonda.open`), então o redesenho de 5 s não fecha o card. Alvos em alerta continuam aparecendo na faixa "Em alerta" pelo item `rede` (não duplicado). O dashboard já buscava `network`.
- **Intervalo por tela**, declarado na própria view: `export const refresh = { intervalMs: REFRESH.fastMs }`. Hoje, Infra e Agentes: 5 s. Portfólio, Conhecimento, Configuração e as telas de Gerir: 30 s. Os números ficam só em `lib/config.js` (`floorMs` 2 s: nada roda abaixo disso; `fastMs`, `slowMs`, `backoffMs`, `jitter`). Para mudar o ritmo de uma tela, troque a constante na view; para mudar todas, o `config.js`.
- **Só com a tela à mostra:** aba visível E rota ativa E `navigator.onLine`. Fora disso não há requisição nem timer. Ao voltar (`visibilitychange`, `online`, `pageshow`, troca de rota) busca na hora se o dado for mais velho que o intervalo; senão espera só o que falta. Nada de rajada acumulada.
- **Sem sobreposição:** `setTimeout` encadeado, uma busca por vez; o `AbortController` cancela a busca ao ocultar ou trocar de rota (as leituras recebem o sinal por `lib/net.js`) e a resposta atrasada é descartada.
- **Erro:** recuo 5, 10, 20, 40, 60 s (teto 60 s, ±10% de jitter; nunca abaixo do intervalo da tela), volta ao normal no primeiro sucesso. Tela inteira sem resposta: faixa "Sem conexão com o servidor", o último dado bom fica e a tela escurece (nunca verde). Um bloco que falha mantém o último dado bom e a faixa nomeia o bloco; os outros blocos atualizam.
- **Não destruir o que o usuário faz:** o ciclo é pulado (e tentado no próximo) com `z-dialog` aberto, campo em foco, texto selecionado ou botão ocupado. Se o usuário fica ocupado durante a busca, o resultado é descartado. Depois de uma gravação (`ctx.reload()`) busca na hora, ignorando "ocupado".
- **Atualiza no lugar:** só redesenha se os dados mudaram (compara sem `sampled_at`/idades); preserva rolagem, foco, busca/ordenação/página/tamanho das tabelas e a seleção do orbit. Selos de idade continuam contando entre buscas; os que mostram a idade da própria resposta voltam a "agora" a cada busca boa.
- **Cabeçalho:** "ao vivo · atualizado há Ns" (verde só se o último ciclo deu certo e é recente), "pausado (aba oculta | sem rede)", "sem conexão com o servidor, tentando de novo em N s". Só texto, sem animação.
- **Testes:** `web/app/test/refresh.test.js` (relógio falso: cadência, aba oculta, volta, rota, sobreposição, recuo, ocupado, piso, intervalo por tela, `destroy`).

**Limite conhecido:** o intervalo de 5 s do front só ajuda se o servidor medir na mesma frequência. O coletor `infra` roda a cada 60 s (timer de 1 min), então CPU e memória só mudam cerca de uma vez por minuto no servidor; entre as medidas o front lê o mesmo número. Mexer no coletor ou no timer é do backend e depende de decisão do Hil.
