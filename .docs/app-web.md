# App web (front conectado à API)

Front novo do cockpit, ao lado do protótipo `web/shell/`. Lê a API real e usa o zui para todos os componentes. Publicado em **`/cockpit/app/`**; trocar o `/cockpit/` para este front fica para depois da aprovação do Hil.

O zui é publicado em `/cockpit/zui/` a partir do `dist/` do projeto zui; o app só usa esse caminho publicado.

## Estrutura (`web/app/`)

| Arquivo | Papel |
| --- | --- |
| `index.html` | casca: sidebar com as telas (links funcionam sem JS), topo com sessão, `<main>` |
| `app.css` | só o que é do app (layout, composição), com tokens `--z-*` |
| `app.js` | roteador por hash, carga de views sob demanda, erros, liga o agendador de atualização |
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
| `lib/bell.js` | sininho de alertas do topo (`createBell`, `summarize`): só leitura, testado em `test/bell.test.js` |
| `lib/status-ui.js` | único construtor de estado: ícone + cor (`data-kind`) + tempo (`status`), contador de bloco (`countBadge`), estado de fluxo (`flowState`); testado em `test/status-ui.test.js` |
| `lib/smart-search.js` | busca inteligente genérica: normalização sem acento, aliases, 1 erro de digitação, realce, atalho `/`, `searchBox`, `makeViewStore` (filtros lembrados) |
| `lib/sections.js` | abas por tela (`SECTIONS`, `sectionFor`): segundo segmento do hash |
| `lib/portfolio-view.js` | ordenação, contadores e termos de busca do Portfólio (regra dos 3 ativos) |
| `lib/agents-view.js` | cartões, alertas, última execução e termos de busca da tela Agentes |
| `lib/forms.js` | validadores que espelham os modelos Pydantic (`extra="forbid"`), montagem dos corpos (só campos do modelo; PATCH só o que mudou) e mapeamento de erros 422 para campos (puro, testado) |
| `lib/crud.js` | formulário em `z-dialog` guiado por campos, diálogo de segredo de uso único, filtros e seletor de projeto |
| `lib/tablestate.js` | preserva busca, ordenação, tamanho e página das tabelas entre atualizações |
| `lib/pulse.js` / `lib/pulse-ui.js` | InfraPulse: estado -> selo e tom (invariante: nunca verde sem `state=ok`), pior nível, links das linhas, agrupamento de quotas; o card reaproveitado por Hoje e Infra & Quotas |
| `lib/raw.js` | POST cru, só para ler o `confirm_token` do 428 do approve |
| `views/*.js` | uma view por tela: `{ title, load(route), render(data, route, ctx) }` |
| `test/` | `node --test` (sem dependência) |

## Rotas

`#/hoje` (padrão), `#/portfolio`, `#/portfolio/<slug>[/<aba>]` (abas `tarefas`, `saude`, `bancos`, `memoria`, `prds`), `#/agentes[/<aba>]` (`fila`, `execucoes`, `propostas`, `acessos`; `#/agentes/agente/<agente>` é o detalhe), `#/infra[/<aba>]`, `#/conhecimento[/<aba>]` (`incidentes`, `eventos`), `#/config` e, no grupo "Gerir", `#/tarefas`, `#/memoria[/<slug>]`, `#/prds[/<slug>]`, `#/bancos`, `#/acessos`, `#/rotinas` (lista), `#/rotinas/pipe` (visão geral da pipe) e `#/rotinas/<id>` (a rotina) e `#/notificacoes[/<aba>]` (abas `canais`, `regras`, `catalogo`; `?alerta=<id>` do link das mensagens abre o alerta). Cada aba é uma página própria que busca só o que desenha; aba inválida volta ao dashboard da tela; slug inválido é descartado; tela desconhecida volta para Hoje. A norma de interface está em [principios-ui.md](principios-ui.md) (plano em [plano-ui-v2.md](plano-ui-v2.md)).

## Tela -> endpoints

| Tela | Leitura | Escrita (exige sessão) |
| --- | --- | --- |
| Hoje | `today`, `projects`, `infra`, `infra/summary` (card Infraestrutura), `jobs?state=requested`, `tasks?status=proposta`, `events?open=1` | nenhuma |
| Portfólio | lista: `projects`; abas do projeto (cada uma busca só o seu): `tarefas` -> `tasks?project=`; `bancos` -> `databases`; `memoria` -> `projects/{slug}/changes?limit=30`; `prds` -> `projects/{slug}/docs?status=vigente`; `saude` (padrão do detalhe) -> `databases` e `tasks?project=` | `PATCH projects/{slug}` (`next_action` ao sair do campo; `is_active`); `PATCH tasks/{id}` / `POST tasks` só com `assigned_to` (atribuir tarefa, lê também `agents`) |
| Agentes | dashboard: `agents/overview`, `agents/runs?limit=50`, `settings/thresholds`, `jobs?state=requested`; `fila`: `jobs?limit=100`, `job-templates`; `execucoes`: `agents/runs?limit=50`; `propostas`: `tasks?status=proposta`; `acessos`: `agents`, `grants`; detalhe do agente: `agents/runs?agent=`, `jobs?limit=100` | `POST jobs/{id}/approve` (428 com `confirm_token` -> diálogo de confirmação dupla -> reenvio) e `reject`; `POST jobs/from-template` (só `template_id`); `POST tasks/{id}/approve`; `PATCH tasks/{id}` com `descartada` (rejeitar); `PATCH tasks/{id}` com `assigned_to` (atribuir; detalhe do agente lê `tasks?assigned_to=`) |
| Infra & Quotas (`#/infra[/<aba>]`, alias `#/infra-quotas`) | dashboard: `infra/summary`, `infra`, `network`, `settings/thresholds`; rede: `network`; quotas: `infra`, `collect/status`, `settings/thresholds`; backup e bancos: `infra`, `infra/summary`; certificados e host: `infra`; coletores: `infra`, `collect/status` | alvos de sonda: `POST network/targets`, `PATCH`/`DELETE network/targets/{id}`, `POST network/targets/{id}/check` (só o dono) |
| Conhecimento | índice: `knowledge?project=&kind=&q=&limit=500`, `projects`, `events?limit=60`; abas `incidentes` e `eventos`: `projects`, `events?limit=60` | `POST events/{id}/resolve` |
| Configuração | `settings/thresholds` | nenhuma (edição em `/cockpit/config/`) |
| Tarefas (`#/tarefas`) | `tasks`, `projects` | `POST tasks` (criar/propor), `PATCH tasks/{id}` (título, texto, estado, prioridade, dependências; só o que mudou), `POST tasks/{id}/approve`; `PATCH tasks/{id}` com `assigned_to` (menu "Mais" > Atribuir; lê também `agents`). "Apagar" é estado `descartada` |
| Mudanças (`#/memoria/<slug>`) | `projects`, `projects/{slug}/changes` | `POST projects/{slug}/changes`, `POST projects/{slug}/changes/summaries` |
| PRDs (`#/prds/<slug>`) | `projects`, `projects/{slug}/docs`, `.../docs/{id}` (ler como texto) | `POST projects/{slug}/docs`, `PATCH .../docs/{id}` (vigente, substituído; este com confirmação) |
| Bancos (`#/bancos`) | `databases`, `projects` | `POST databases` (com `monitor` full/metadata), `POST databases/{id}/check`, `DELETE databases/{id}` (digitar o nome; não toca no arquivo) |
| Acessos (`#/acessos`) | `agents`, `grants`, `projects` | `POST agents`, `PATCH agents/{slug}`, `DELETE agents/{slug}` (digitar o slug), `POST agents/{slug}/token`, `POST/PATCH/DELETE grants` |
| Rotinas (`#/rotinas`) | lista: `routines`, `routines/runs?limit=500`, `gate-rules?scope=global`, `routines/catalog`, `routines/settings`, `auth/me`; pipe: `pipeline-events?limit=500`, `routines`, `routines/catalog`; rotina: `routines/{id}`, `routines/{id}/runs`, `pipeline-events?routine_id=`, `routines/runs?limit=200`, mais catálogo, padrões, regras globais e `auth/me` | `POST routines`, `PATCH routines/{id}`, `POST routines/{id}/pause` e `resume`, `DELETE routines/{id}`, `PUT gate-rules`, `DELETE gate-rules/{id}` (só o hil com sessão local) |
| Notificações (`#/notificacoes`) | alertas: `alerts?include_dismissed=true&limit=500`, `alert-deliveries?limit=500`, `alert-channels`, `routines`, `auth/me`; canais: `alert-channels`, `alert-deliveries?limit=200`, `auth/me`; regras: `alerts/settings`, `notify-rules`, `alert-channels`, `alerts/catalog`, `routines`, `auth/me`; catálogo: `alerts/catalog` | `POST alerts/{id}/ack` e `dismiss`, `POST/PATCH alert-channels`, `POST alert-channels/{id}/test`, `POST/PATCH/DELETE notify-rules`, `PUT alerts/settings` (só o hil com sessão local) |
| Eventos (em Conhecimento) | `events` | `POST events`, `POST events/{id}/resolve` |
| Portfólio (detalhe) | (já listado) | `PATCH projects/{slug}`: `next_action` (ao sair do campo), `is_active`, `stage` |

Mapa do orbit: projetos ativos (`today.active`) na lista e no círculo, com os grupos "Operação" e "Momentum" como `x/y` de sinais conhecidos que estão verdes; **sem `progress`** (a API não tem fonte). Inativos usam o último commit (ou `updated_at`). Anéis de infra: CPU, memória e cada disco do host; some se a amostra estiver `stale` ou fora do ar. Rede e internet não têm coletor e ficam de fora.

## Comportamento

- Leituras abertas; escrita usa `cockpit-api.js` (401 leva ao login com `?next=`; 403/409/422 viram `z-alert` ou aviso com a mensagem do servidor).
- Atualização ao vivo: ver a seção abaixo. O orbit é reaproveitado e só recebe `update()` quando o JSON mudou de fato; a seleção do foco é mantida.
- Cada bloco traz uma indicação de estado (ícone + cor + tempo, `lib/status-ui.js`); por linha só quando os horários divergem. Blocos `stale` aparecem como "desatualizado". Sem chips de categoria; ver [principios-ui.md](principios-ui.md).
- Faixas de cota vêm de `settings/thresholds`.

## Infra & Quotas e o InfraPulse

- **Estado e nível são coisas diferentes.** Cada linha do InfraPulse mostra o estado da observação em selo próprio (`ok` = "em dia", `unknown` = "sem dado", `stale` = "desatualizado", `failed` = "falha", `na` = "não se aplica"), o nível de saúde **só** quando o estado é `ok` (`lib/pulse.js`, testado em todas as combinações) e a idade da última observação (conta entre as buscas). O selo de topo é o pior nível entre os itens com estado `ok` e, ao lado, quantos estão desatualizados ou com falha.
- **Dashboard e abas:** `#/infra` é um painel simples: faixa "Em alerta" (só itens falhos, desatualizados, sem dado ou em amarelo/vermelho; cada um leva à sua aba; a linha verde "Tudo em ordem" só aparece com dado recente e nada em alerta) e cartões de número (CPU, memória, disco mais cheio, serviços, containers, nós Tailscale, último backup, bancos com problema, quota mais alta, certificado que vence primeiro), cada um link para a aba. Sem dado ou desatualizado o cartão mostra "sem dado", nunca verde. Cores: quota usa a faixa do usuário (`stateFromThresholds`); as demais áreas usam o nível do servidor (`lib/infra-dash.js`, testado). Abas que carregam página própria (`#/infra/<aba>`): `rede`, `quotas`, `backup`, `bancos`, `certificados`, `host` (host, serviços, docker, deploys), `coletores`; `servicos` e `docker` são alias de `host`; aba inválida volta ao dashboard. A aba é `route.section`; trocar de aba recarrega a página (o agendador reinicia) e o foco vai ao título. Cada aba busca só o que desenha. A aba Bancos tem o link para `#/bancos`.
- **Quotas (`#/infra/quotas`):** um card por agente (`lib/quota-ui.js`), em grade responsiva, ordem padrão por gravidade (pior faixa, depois maior uso) ou por nome. No card: até 3 meters nativos (`<meter class="z-progress">`, `low`/`high` vindos de `settings/thresholds` chave `quota`, nunca fixos; sem faixa, `<progress>` neutro) com os de maior uso (empate: diária > semanal > mensal; janelas de 1 e 30 min só entram se estiverem em alerta ou perigo), o resto como números compactos sem barra, "sem limite" quando não há teto (`lib/quota-view.js`: `noCeiling`, `topMeters`, `classify`). Uma indicação de coleta por card (ícone de check ou alerta + "há 2 min", com texto acessível) quando todas as linhas compartilham o horário; por item só quando divergem. Clicar no nome do agente abre `#/infra/quotas/<agente>` (agente em `route.slug`; inválido ou desconhecido volta à lista; foco no título), página com todos os itens no medidor de recurso `z-meter` (barra), faixas do usuário; o topo mostra "Voltar para todos os agentes" no lugar da busca. A API não informa a renovação das janelas. Obs.: as marcas fixas de 60% e 85% desenhadas pelo `z-meter` são do zui; a cor e o estado seguem as faixas do usuário.
- **Busca e filtros da lista:** campo de busca inteligente (`lib/quota-search.js`): minúsculas sem acento, substring, aliases de agente/provedor (`AGENT_ALIASES`: agy = antigravity = google antigravity; claude = anthropic; codex = openai/chatgpt/gpt; gemini = google), janela (diária, semanal, mensal, minuto, day, week), métrica, estado (ok, alerta, perigo, segundo as faixas do usuário) e 1 erro de digitação em termos de 4+ letras (inclui troca de letras vizinhas). Filtra cards e itens; realce com `<mark>` (nós de texto); `/` foca, Esc limpa; contador "N de M"; estado vazio com botão de limpar. Estado (busca, agente, ordem) em `sessionStorage` e relido a cada desenho. **Causa do filtro quebrado:** o filtro só mudava uma variável e pedia `ctx.reload()`, mas o refresh só redesenha quando a impressão digital dos dados muda (não mudava) e ainda descarta o resultado com um `<select>` focado; agora o filtro redesenha a lista no lugar, sem depender de busca nova.
- **Rede:** cartão do Tailscale (sem IP nem nomes de outros nós: o servidor não os dá) e tabela de alvos com CRUD. A validação do cliente espelha `server/netreg.py` (host só nome ou IP, sem espaço, controle, esquema, credenciais, caminho ou escopo; `localhost`, loopback, link-local e reservados recusados; porta 1 a 65535 só em tcp; máximo de 20 alvos). A API responde 422 com texto simples; `mapNetworkError` marca o campo pelo assunto da mensagem. "Checar agora" só pede a medição; enquanto `check_pending`, aparece "aguardando o coletor" e o ciclo de 5 s traz o resultado.
- **Certificados:** o monitoramento nasce dos links https de produção dos projetos; não há rota HTTP para cadastrá-los (só `python -m server.linkreg add <projeto> <url>` no servidor). Lacuna registrada, sem rota inventada.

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

Ver [padroes-graficos.md](padroes-graficos.md). **Todo gráfico de série temporal do cockpit segue o padrão espelhado** (entrada/positivo acima do zero, saída/negativo abaixo; linha fina + área translúcida; cores dos tokens do zui; eixo Y legível com teto 1/2/5×10^n; marcador do valor atual e do pico; hover com linha vertical e valores exatos; lacuna = quebra, nunca zero; texto acessível com `aria-label` e resumo; respeita `prefers-reduced-motion`) **até o Hil pedir outro padrão**. Novos padrões entram na tabela daquele arquivo conforme ele os definir. Implementações: aba Rede (SVG), cartões "Tráfego Físico" e "Tráfego Tailscale" do dashboard (largura dupla, `trafficMini`, SVG) e Turbo Watcher (canvas).

## Turbo Watcher

Botão **Turbo** no dashboard de Infra e na aba Rede abre um `<dialog>` nativo (`showModal`, Esc e Fechar; o foco volta ao botão). Arquivos: `lib/turbo.js` (funções puras, testadas em `test/turbo.test.js`), `lib/turbo-ui.js` (DOM e canvas), classes `tm-*` em `app.css`.

- **Dados**: `GET /api/infra/turbo?since=` a cada 200 ms (corpo em colunas, `parseCols`), o próximo pedido só depois do anterior terminar (descanso mínimo de 10 ms); aborta ao fechar ou ocultar a aba; recuo exponencial (1 s até 10 s) em erro ou 429; 404 mostra "Turbo ainda não disponível no servidor" sem erro. Só pontos reais (dedupe por `ts`, ordem, 1500 no máximo = 5 min); linha só liga pontos vizinhos a até 600 ms (3 intervalos), `null` e lacuna quebram a linha.
- **Desenho**: um canvas por interface (espelhado, ↓ acima, ↑ abaixo; saída tracejada e quadrada, entrada contínua e redonda), CPU (janela de 1 s no servidor) e memória (0-100 %). Teto 1/2/5 que sobe de imediato e desce após 8 s. `devicePixelRatio` + `ResizeObserver`, cores lidas dos tokens a cada abertura. `requestAnimationFrame` só com o modal aberto e a aba visível. **Interpolação linear** entre os pontos reais (o traço do canvas já é linear entre vizinhos reais), com **atraso fixo de 0,8 s** na borda direita: o relógio local estima o instante mais novo e a borda é esse instante menos 0,8 s, de modo que sempre há pontos reais dos dois lados; cada ponto novo só corrige o relógio de leve (sem saltos). Nunca se interpola através de lacuna. Os números grandes são o valor linear na borda desenhada (`interpolateAt`), atualizados a 2 Hz; lacuna = "sem dado". Pausado ou com `prefers-reduced-motion` desenha só por evento (reduzir movimento: borda no ponto real mais novo, sem atraso). Selo: `ao vivo · 0,2 s · atraso 0,8 s`.
- **Controles**: escalas 30 s, 2 min, 5 min; Pausar/Continuar (continua coletando; ao continuar salta para o agora). Hover, foco e setas (Home/End) mostram o ponto real mais próximo do instante sob o cursor (mesma conversão `xToTime`/`timeToX` do desenho, já com o atraso; tolerância de 120 ms, lacuna = "sem dado neste instante").
- **Acessibilidade**: canvas com `role="img"` e `aria-label` atualizado a cada 5 s; região de números grandes com `aria-live="off"`; selo `ao vivo · 1 s`, `pausado`, `sem dado`, `aquecendo…`.
- **Limpeza**: fechar, ocultar a aba ou trocar de rota para o rAF, o fetch, o timer e o observer.

## Publicar

`deploy/publish-web.sh` (idempotente, usa `sudo install`, dono `zcockpit`, 644/775): copia o `dist/` do zui para `www/zui/`, `web/app` (sem `test/`) para `www/app/`, e `web/lib`, `web/login`, `web/config`, `web/revisao`. O dist do zui vem de `ZUI_DIST` ou do primeiro `dist/` com `zui.css` nos locais conhecidos (o script mostra qual usou). Nunca toca em `www/index.html` nem nos `.bak`; não apaga arquivos que saíram da origem; não mexe no nginx.

## Testes

`cd web/app && node --test test/` (roteador, mapa do orbit, formatação, `h` com dado hostil, erros).

## CRUD

- Toda gravação valida no cliente (mesmas regras da API), mostra erro por campo (422) ou em `z-alert` (403, 409, outros), fecha o diálogo no sucesso, avisa por toast e recarrega mantendo busca, ordenação e página.
- Exclusão e ação destrutiva passam por `z-dialog` com confirmação (checkbox ou digitar o nome).
- **Token de agente**: aparece uma vez num `z-dialog` com botão de copiar (o aviso de "Copiado" fica dentro do diálogo); ao fechar, o diálogo inteiro sai do DOM. Nunca vai para `localStorage`, URL nem variável que sobreviva.
- Sem sessão, qualquer escrita leva ao login com `?next=` (cockpit-api.js).

### Lacunas da API (não inventei rota)

- Tarefa: sem DELETE (usa-se `descartada`) e sem histórico de alterações; só `origin` e `updated_at`.
- Mudança de memória: sem editar nem apagar.
- PRD: sem editar o texto nem apagar (uma versão nova substitui); `PATCH` só muda o estado.
- Projeto: sem `POST` nem `DELETE` (só `PATCH` de `next_action`, `next_action_at`, `stage`, `is_active`). Criar projeto pela UI depende de uma decisão do Hil.
- Evento: sem editar nem apagar; só resolver.
- Banco: o item não devolve `monitor`; "só metadados" e "vazio: candidato a limpeza" são lidos do `reason` e do tamanho.
- Agente: sem editar `slug`; concessão: não troca escopo nem projeto (revoga e cria outra).


## Notificações (plano 09, fase 3, segunda parte)

Código: `lib/alerts-view.js` (lógica pura: estados, filtros, validação local, corpos, erros, chamadas), `lib/alerts-ui.js` (componentes), `views/notificacoes.js` (as quatro abas). Contrato: `server/api_alerts.py` e `server/alerts.py`. Testes: `test/alerts-view.test.js` e `test/router.test.js`.

- **Alertas** (`#/notificacoes`): severidade (info, aviso, crítico), estado (aberto, reconhecido, resolvido; dispensado à parte), contagem, primeira e última ocorrência, origem (rotina, projeto, agente, job, detector). Filtros por estado e severidade no cliente (a tela carrega 500 alertas com `include_dismissed=true` e filtra sem refetch; padrão "abertos e reconhecidos"). **Ciente** e **Dispensar** só com sessão local do hil (mesmo padrão do painel de permissões: botões desabilitados e aviso com `mcmds cockpit-senha`; 401/403 tardios viram o mesmo aviso). Cada alerta tem "Entregas" recolhível: canal, pendente/enviada/falhou/pulada, primeiro aviso ou reaviso N, tentativas, próxima tentativa, erro (categoria fixa do servidor) e motivo. A tela diz que **enviada = o provedor aceitou; Telegram e e-mail nunca confirmam leitura**. Avisos: relógio que nunca bateu ou parou (`clock` de `GET /api/alerts`) e entregas pendentes há mais de 10 min (passo de entrega provavelmente desligado). `?alerta=<id>` (link das mensagens, só inteiro) abre as entregas desse alerta; não muda estado.
- **Canais** (`#/notificacoes/canais`): sininho (fixo: não edita, não desliga, não apaga) e os cadastrados. Criar (nasce desligado; o corpo nunca leva `enabled`), editar (PATCH só do que mudou), ligar/desligar, **Testar** (só enfileira; o envio é do passo de entrega). O segredo é só a **referência do cofre** (`z-vault://<ns>/<env>/<CHAVE>`): não existe campo de senha, a tela mostra a referência e nunca pede nem exibe valor; valor com cara de segredo (token do Telegram, PEM, `xox`, `sk-`) é recusado localmente sem ser ecoado, igual ao servidor. Canal desligado mostra "Para ligar" (guardar o segredo no cofre, testar, conferir, ligar; o passo de entrega precisa estar ligado).
- **Regras e configuração** (`#/notificacoes/regras`): regras `notify_rules` (casam por severidade, tipo, rotina, agente e projeto; vence a mais específica; `channels: []` = só histórico, escolha explícita; "qualquer" vai como `null`) e cartões de configuração, cada um grava só a sua chave: reaviso por severidade e por tipo (1 a 168 h ou "nunca" = `null`), silêncio noturno (janela, fuso, canais), silêncio por tipo ou rotina (duração de até **24 h**, limite de segurança mostrado; os existentes são reenviados com o `ate` original, os novos viram `agora + horas`, com 1 min a menos em 24 h para não passar do limite do servidor), janelas de cota por provedor, prazos das tarefas em danger, prazos dos detectores e canais do resumo diário. A faixa de cota não tem mais cartão aqui (o servidor removeu `quota_faixa` em 06/12/2026 e responde 422 se vier): a aba traz uma frase com link para Configuração › Faixas, a régua única do usuário em `/cockpit/config/`. A tela ignora chave de configuração ausente ou desconhecida, nunca quebra por ela. `quota_contas` e `entrega` aparecem só para leitura. Listas (tipos, canais, rotinas) vêm da API; a validação local espelha a do servidor e o 422 aparece por campo (`config.x` vira `x`; campo sem lugar na tela vai ao texto geral).
- **Catálogo** (`#/notificacoes/catalogo`): detectores (nome, modo, onde roda, o que dispara, tipos), tipos de alerta (título, canais padrão por severidade, evento único, "Ciente resolve") e **Ainda não implementados** (de `not_implemented` da API; sem catálogo, o texto fixo de `agendamento.md`).
- **Estado vazio** explica o que é alerta, reaviso, que não há escalada e que o relógio e a entrega ainda precisam ser ligados pelo Hil. "Como funciona" é recolhível. Texto da API é sempre texto (`h()`).
- **Contador no menu**: não há padrão de contador no menu nem no cabeçalho, então não foi criado; o total de vivos aparece no cabeçalho do painel "Alertas".

### Lacunas da API (a tela contorna, não inventei rota)

- **Apagar canal**: não há `DELETE alert-channels/{id}` (todo `channel_dict` traz `removable: false`). A tela explica e oferece desligar.
- **Lista de agentes** para a regra de aviso: a API não devolve; a tela usa a lista fixa (`claude`, `codex`, `gemini`, `opencode`, `agy`), como `jobs_core.AGENTS`. Projeto é texto (slug); o servidor confere se existe.
- **Entrega ligada?** Não há sinal do último passo `notify --deliver` (só o `clock` do tick). A tela infere por entregas pendentes há mais de 10 min.
- **Edição de `quota_contas` e `entrega`** (incluindo `link_base`) ficou fora desta parte; a API aceita, a tela só mostra.
- **Contador de alertas no menu** depende de um padrão de contador que ainda não existe.

## Limites conhecidos

- CPU, memória e disco não têm faixa em `settings/thresholds`: os medidores mostram o valor sem veredito de cor (o z-orbit aplica a regra própria de 60%/90%).
- Rede e internet não aparecem no anel externo do orbit (o orbit mostra só CPU, memória e discos); a rede aparece no card Infraestrutura.
- O coletor `rede` mede a cada 60 s: latência e estado dos alvos só mudam uma vez por minuto, mesmo com a tela atualizando a cada 5 s.
- Cadastro de links https (certificados) sem rota HTTP; certificados ficam em "não se aplica" até alguém usar o CLI.
- Busca, ordenação, tamanho e página das tabelas são preservados nas atualizações (reaplicados pelos controles do zui).
- O zui põe `white-space: nowrap` nas células; o `app.css` libera a quebra de linha.
- Aprovar/rejeitar, editar a próxima ação e resolver incidente só foram verificados até o redirecionamento ao login (sem sessão); o fluxo logado depende do Hil.
- Tarefas propostas rejeitadas viram `descartada` por `PATCH`; não há rota de rejeição dedicada.
- Celular: só não quebra (sidebar vira barra; orbit empilha).

## Como o gráfico de tráfego é desenhado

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

## Atribuir tarefa

O menu só **grava o responsável** (`assigned_to`). O modal pode, por opção, também pedir a execução (abaixo); nunca aprova. Código em `lib/assign-ui.js` e `lib/task-templates.js`.

- **Menu inline** (`agentMenu`): `<details class="app-menu">` com os agentes (executáveis + ativos de `GET /api/agents`, sem duplicar), o último escolhido primeiro (`sessionStorage` `cockpit.assign.last`), "Ninguém" no fim; Esc fecha e devolve o foco. Um clique faz `PATCH tasks/{id}` com `{ assigned_to }` (ou `null`), sem confirmação. Fica em Tarefas (coluna "Responsável" e menu "Mais") e no detalhe do agente (tarefas com `assigned_to=<agente>`).
- **Modal curto** (`assignDialog`): no cartão e no resumo do projeto (Portfólio) e no cartão do agente (Agentes). Tarefa aberta existente (`PATCH`) ou nova a partir de modelo de texto (`POST tasks` com `assigned_to`). Os modelos são texto de tarefa (dado), nunca payload de job.
- **Pedir execução (só no modal)**: caixa "Também pedir execução agora (vai para a fila de aprovação)", **desmarcada** por padrão; aparece só quando o agente escolhido é executável (`claude, codex, gemini, opencode, agy`). Marcada, mostra o seletor "Peso" (leve = `light`, pesado = `heavy`). Depois de gravar a tarefa, `POST tasks/{id}/dispatch` com `{ agent, tier }` e nada mais. Sucesso: aviso "Pedido enviado. Aprove em Agentes › Fila." com link `#/agentes/fila`; o job nasce `requested` ("aguarda aprovação") e só a fila aprova, com o diálogo existente. Erro: alerta com a mensagem do servidor, dizendo que a atribuição já gravada continua. Não há botão "executar" fora do modal.
- Sem sessão, a escrita cai no login com `?next=` (comportamento da `api()`).

## Permissões do agente (tarefa 40, fase 4)

Painel "Permissões" na página do agente (`#/agentes/agente/<agente>`), em `lib/run-grant-view.js`, ligado em `views/agentes.js` (o loader do agente também busca `GET agents/{agente}/run-grant` e `GET auth/me`). Contrato: `server/api_run_grants.py`, resumo em `api.md`.

- **Estado atual**: "não roda sozinho" (sem permissão, padrão), "permissão sem execução automática", "permissão vencida" ou "roda sozinho" (com os campos em português; "sem nenhum limite" quando é liberdade total). Mostra o uso de hoje (`used_today`, "3 de 5 hoje" ou "sem limite"), quem deu e quando, e o histórico (até 10 linhas). Estilo de `status-ui.js` (`flowState`, ícone+cor), sem chips.
- **Formulário** (sempre os seis campos no `PUT`, `null` = sem limite): "Pode rodar sozinho" (desligado por padrão quando não há permissão); Peso (qualquer, ou os marcados); Repositórios (qualquer, ou lista, um por linha); Limite por dia (sem limite, ou inteiro 1 a 10000); Validade (até revogar, ou data e hora no fuso do navegador, convertida para UTC); "Liberar tarefas sensíveis" (desligado). Cada limite tem a escolha explícita "qualquer / sem limite / até revogar". Liberdade total é permitida.
- **Avisos** (só quando "Pode rodar sozinho" está ligado): `allow_sensitive` ligado e liberdade total (tudo `null`) mostram alerta visível antes de salvar.
- **Validação local** antes do `PUT` (lista vazia, slug inválido, inteiro fora de 1..10000, data ausente ou no passado). O servidor valida de novo; **422** (`detail = [{field, message}]`) aparece embaixo do campo, em português.
- **Revogar** (`DELETE`) pede confirmação (`confirmDialog`, perigo). 404 ("sem permissão vigente") conta como já revogado.
- **401/403**: `PUT`/`DELETE` só valem para o `hil` com sessão `local`. O painel lê `auth/me`: sem sessão, modo `stub` ou conta que não é o dono, o formulário e o botão Revogar ficam desabilitados e um alerta manda reativar a senha do cockpit (`mcmds cockpit-senha`); o estado atual continua visível (o `GET` é aberto). Se o servidor recusar (401/403) depois do carregamento, o mesmo alerta aparece e o formulário é desligado. As chamadas usam `redirectOn401: false` para o aviso aparecer na tela em vez de ir para o login.
- **Guia "Como funciona"**: recolhível, texto estático (`GUIDE`).
- Testes: `test/run-grant-view.test.js` (corpo do `PUT`, validação, avisos, 401/403/422, revogação, painel desabilitado, texto hostil).

## Rotinas (plano 09, fase 3, primeira parte)

Código: `lib/routines-view.js` (lógica pura: estados, textos, validação local, corpos, erros, chamadas), `lib/routines-ui.js` (formulários e painéis), `views/rotinas.js` (as três páginas). Contrato: `server/api_routines.py`. Testes: `test/routines-view.test.js` e `test/router.test.js`. A tela **Notificações** está na seção seguinte.

- **Lista** (`#/rotinas`): por rotina, nome (link), dono, estado (ativa, pausada, pausada por falhas, desligada), gatilho, ação, próximo disparo, último disparo e resultado (ícone+cor+tempo, `status-ui.js`, sem chips), decisão e motivo do portão e uso de hoje ("2 de 5 hoje" com o limite da regra `limite_dia` da rotina ou da global). Abaixo: "Nova rotina" (recolhível), regras globais, padrões de concorrência (leitura) e o guia "Como funciona".
- **Rotina** (`#/rotinas/<id>`): resumo, Pausar/Retomar (a pausa por falhas pede atenção) e Apagar (confirma digitando o nome); editar; regras de execução (listar, adicionar, editar, remover); concorrência e recursos; **disparos** (estado, decisão do portão e motivo, tentativa, tipo de falha, job ligado, resultado) e **linha do tempo da pipe** agrupada por disparo (vencida, portão, job, execução, resultado).
- **Pipe** (`#/rotinas/pipe`): últimos 500 eventos de todas as rotinas, filtros por rotina, tipo e severidade (a severidade é filtrada no cliente, a API não filtra) e paginação de 25 (Anterior/Próxima), sem refetch ao filtrar.
- **Vocabulário fechado**: ações e tipos de regra vêm de `GET routines/catalog`, e o formulário dos parâmetros é gerado do JSON Schema do servidor (inteiro com mínimo e máximo, lista, texto, escolha, anulável). Ação "ainda não implementada" aparece desabilitada com a explicação; gatilho `evento` também. Sem catálogo vale uma cópia mínima (`CATALOG_FALLBACK`, só `despachar_tarefas`) com aviso. "Sem limite / livre / padrão global" é escolha explícita e vai como `null` (nunca omissão); campo anulável nasce em "Definir", não em "Livre".
- **Corpos**: `POST routines` leva todos os campos; `PATCH` só o que mudou (voltar ao padrão global manda `null`; sem mudança não envia); `PUT gate-rules` leva sempre `routine_id` (`null` = global), `kind`, `params` completo e `enabled`.
- **Validação local** espelha o servidor (nome, dono, ação, cron de 5 campos com só dígitos e `* , - /`, intervalo 1..10080, fuso, tentativas 0..3, esperas 1..1440, timeout 1..1440, parâmetros por tipo, janela HH:MM e início diferente do fim, `recursos` com pelo menos um limite). O servidor valida de novo e o **422** (`[{field, message}]`) aparece embaixo do campo (`trigger.expr`, `action.params.max_jobs`, `params.inicio`...); campo que a tela não conhece vai para o alerta geral.
- **Escrita**: só `hil` com sessão **local**. Lê `auth/me`; sem sessão, modo stub ou conta que não é o dono, os formulários e botões ficam desabilitados e o alerta manda reativar a senha (`mcmds cockpit-senha`); o GET continua visível. 401/403 tardios mostram o mesmo alerta e desligam o formulário. Escritas usam `redirectOn401: false`. Texto da API é sempre texto (`h()`).
- **Estado vazio**: explica o que é uma rotina, que o relógio (`tick`) liga as rotinas e, se houver rotina com horário vencido há mais de 2 min, avisa que o relógio parece parado.

### Lacunas da API (a tela contorna, não inventei rota)

- **Último tick**: não há rota nem evento de "tick ok" (só `tick.slow`). O aviso de relógio parado é inferido do `next_due_at` vencido; com zero rotinas não dá para distinguir relógio desligado de relógio sem o que fazer.
- **Concorrência ao vivo**: `routines/settings` só traz os limites; não há quantos jobs rodam agora. A tela mostra os disparos em aberto (`routines/runs`, últimos 200) e os limites.
- **Uso de hoje**: calculado no cliente a partir de `routines/runs` (`counted` e `local_day`, até 500 disparos); a rotina não devolve o contador nem o limite vigente.
- **Último resultado e próximo disparo**: o `next_due_at` vem da rotina; o último disparo vem de `routines/runs` (limite 500, pode faltar para rotina antiga e quieta).
- **Pipe**: `pipeline-events` não filtra por severidade nem tem cursor de página (só `since_id` e `limit` até 500); filtro e página são do cliente.
- **Padrões globais** (`PUT routines/settings`): a tela só lê; a edição ficou fora desta parte.


## Ajustes ao servidor de 06/12/2026 (commits d48d289 e a54b974)

- **Régua de faixas**: o sinal `disk` (`warn_pct`, `danger_pct`, `enabled`, em %) entra em `/cockpit/config/` e na lista de Configuração só com o rótulo; valores, padrões e unidades vêm do `GET /api/settings/thresholds`. Sinal que o servidor não devolve é ignorado em `/cockpit/config/`.
- **Rotinas, regra `so_avisar`**: o parâmetro `severidade` (`info|aviso|critico`, padrão `aviso`) sai do JSON Schema do catálogo como lista (mesmo mecanismo das demais regras; rótulo "Severidade do aviso" e efeito de cada opção em `enumLabel`). A regra antiga `{}` aparece sem parâmetros e, ao salvar, grava `{"severidade": "aviso"}`.
- **Notificações, catálogo**: `kindLabel` usa o título da API, depois `KIND_LABEL` (inclui `rotina.aviso`, `disco.enchendo`, `git.main_a_frente_de_prod`, `deploy.sem_backup`) e, para tipo desconhecido, `humanizeId` (texto curto, nunca o id cru comprido). Detectores têm `detectorLabel`. O texto de "ainda não implementados" sem a API ficou só com o que o servidor ainda lista.
- **Infra, deploys**: cada deploy mostra `env`, `commit_sha` (7 caracteres) e `job_id` quando existirem (`deployMeta`); deploy antigo sem esses campos aparece como antes.

## Sininho de alertas no topo

- **Onde:** `#bell` no header, antes do usuário/sair (`lib/bell.js`, montado em `app.js`). Só leitura: faz um único `GET alerts?state=vivos&limit=100` (aberto + reconhecido; dispensados não vêm). Nenhuma rota de escrita; reconhecer e dispensar continuam em `#/notificacoes` (sessão local do hil), e o painel diz isso numa linha quando há alerta aberto.
- **Contagem e cor:** conta só alerta `aberto`, não dispensado, de severidade `critico` ou `aviso` (`info` e `reconhecido` não contam). Cor pela pior severidade aberta (crítico = falha, aviso = atenção); sem alertas, sino neutro sem número; acima de 9 mostra "9+". Calculado no cliente a partir da lista (a API só traz `live_counts` agregado por estado e severidade, sem separar dispensados).
- **Painel (popover):** contagem por severidade e até 8 alertas (críticos primeiro, depois o `last_at` mais recente; inclui reconhecidos), cada um com ícone/cor de severidade (`status-ui.js`), título, resumo curto, "há X min" e estado. Cada item leva a `#/notificacoes?alerta=<id>` (a tela abre aquele alerta); "Ver todas" leva a `#/notificacoes`. Ambos fecham o painel. Vazio: "Nenhum alerta aberto".
- **Atualização:** o agendador das telas é por tela e não serve a um item global; o sininho tem o seu: `REFRESH.bellMs` (60 s), mais uma leitura ao abrir o painel e ao voltar a aba a ficar visível; pausa com a aba oculta; uma requisição por vez. Falha de rede não apaga o último estado bom: o painel mostra "Desatualizado há X" e o sino ganha "(desatualizado)" no rótulo. Sem nenhum estado bom: sino neutro com `title` "indisponível" e nunca um número.
- **Acessibilidade:** `button` com `aria-label` ("Notificações: 2 alertas abertos, crítico"), `aria-expanded`, `aria-controls`; ao abrir o foco vai ao painel; Esc fecha e devolve o foco ao botão; clique fora fecha; Tab percorre os links; a animação só roda sem `prefers-reduced-motion`. Texto da API entra só por `h()` (texto).
