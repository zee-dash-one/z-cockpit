# App web (front conectado à API)

Front novo do cockpit, ao lado do protótipo `web/shell/`. Lê a API real e usa o zui para todos os componentes. Publicado em **`/cockpit/app/`**; trocar o `/cockpit/` para este front fica para depois da aprovação do Hil.

O zui é publicado em `/cockpit/zui/` a partir do `dist/` do projeto zui; o app só usa esse caminho publicado.

## Estrutura (`web/app/`)

| Arquivo | Papel |
| --- | --- |
| `index.html` | casca: sidebar com as telas (links funcionam sem JS), topo com sessão, `<main>` |
| `app.css` | só o que é do app (layout, composição), com tokens `--z-*` |
| `app.js` | roteador por hash, carga de views sob demanda, erros, atualização a cada 60 s |
| `lib/dom.js` | `h(tag, attrs, ...filhos)`: texto da API entra só como nó de texto ou valor de atributo; sem `innerHTML`; remove ANSI e controles (NUL) |
| `lib/format.js` | idade, tamanho, data, RAG para chip/medidor (puro) |
| `lib/router.js` | `parseHash` (puro) |
| `lib/errors.js` | `errorMessage`, `loadAll` (falha de um bloco não derruba a tela), `fingerprint` |
| `lib/orbit-map.js` | API para o JSON do z-orbit (puro, nunca inventa dado) |
| `lib/ui.js` | construtores de marcação do zui (painel, chip, alerta, medidor, tabela, diálogo) |
| `lib/raw.js` | POST cru, só para ler o `confirm_token` do 428 do approve |
| `views/*.js` | uma view por tela: `{ title, load(route), render(data, route, ctx) }` |
| `test/` | `node --test` (sem dependência) |

## Rotas

`#/hoje` (padrão), `#/portfolio`, `#/portfolio/<slug>`, `#/agentes`, `#/infra`, `#/conhecimento`, `#/config`. Tela desconhecida volta para Hoje; slug inválido é descartado.

## Tela -> endpoints

| Tela | Leitura | Escrita (exige sessão) |
| --- | --- | --- |
| Hoje | `today`, `projects`, `infra`, `jobs?state=requested`, `tasks?status=proposta`, `events?open=1` | nenhuma |
| Portfólio | `projects`; no detalhe também `databases`, `tasks?project=`, `projects/{slug}/changes`, `projects/{slug}/docs?status=vigente`, `agent/context?project=` | `PATCH projects/{slug}` (`next_action` ao sair do campo; `is_active`) |
| Agentes | `agents/overview`, `agents/runs`, `jobs`, `job-templates`, `agents`, `grants`, `settings/thresholds`, `tasks?status=proposta` | `POST jobs/{id}/approve` (428 com `confirm_token` -> diálogo de confirmação dupla -> reenvio) e `reject`; `POST jobs/from-template` (só `template_id`); `POST tasks/{id}/approve`; `PATCH tasks/{id}` com `descartada` (rejeitar) |
| Infra | `infra`, `databases`, `collect/status` | nenhuma |
| Conhecimento | `knowledge?project=&kind=&q=&limit=500`, `projects`, `events?limit=60` | `POST events/{id}/resolve` |
| Configuração | `settings/thresholds` | nenhuma (edição em `/cockpit/config/`) |

Mapa do orbit: projetos ativos (`today.active`) na lista e no círculo, com os grupos "Operação" e "Momentum" como `x/y` de sinais conhecidos que estão verdes; **sem `progress`** (a API não tem fonte). Inativos usam o último commit (ou `updated_at`). Anéis de infra: CPU, memória e cada disco do host; some se a amostra estiver `stale` ou fora do ar. Rede e internet não têm coletor e ficam de fora.

## Comportamento

- Leituras abertas; escrita usa `cockpit-api.js` (401 leva ao login com `?next=`; 403/409/422 viram `z-alert` ou aviso com a mensagem do servidor).
- Atualização a cada 60 s só com a aba visível. Se os dados não mudaram, nada é redesenhado; se o usuário está digitando ou há diálogo aberto, a troca espera. O orbit é reaproveitado e anima (`update`); a seleção do foco é mantida.
- Cada bloco traz selo de idade; blocos `stale` aparecem como "desatualizado".
- Faixas de cota vêm de `settings/thresholds`.

## Publicar

`deploy/publish-web.sh` (idempotente, usa `sudo install`, dono `zcockpit`, 644/775): copia o `dist/` do zui para `www/zui/`, `web/app` (sem `test/`) para `www/app/`, e `web/lib`, `web/login`, `web/config`, `web/revisao`. O dist do zui vem de `ZUI_DIST` ou do primeiro `dist/` com `zui.css` nos locais conhecidos (o script mostra qual usou). Nunca toca em `www/index.html` nem nos `.bak`; não apaga arquivos que saíram da origem; não mexe no nginx.

## Testes

`cd web/app && node --test test/` (roteador, mapa do orbit, formatação, `h` com dado hostil, erros).

## Limites conhecidos

- CPU, memória e disco não têm faixa em `settings/thresholds`: os medidores mostram o valor sem veredito de cor (o z-orbit aplica a regra própria de 60%/90%).
- Rede e internet não aparecem no anel externo (sem coletor).
- Ordenação e página das tabelas voltam ao padrão quando os dados mudam (o texto de busca é preservado).
- Aprovar/rejeitar, editar a próxima ação e resolver incidente só foram verificados até o redirecionamento ao login (sem sessão); o fluxo logado depende do Hil.
- Tarefas propostas rejeitadas viram `descartada` por `PATCH`; não há rota de rejeição dedicada.
- Celular: só não quebra (sidebar vira barra; orbit empilha).
