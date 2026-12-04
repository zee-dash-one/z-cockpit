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
| `lib/forms.js` | validadores que espelham os modelos Pydantic (`extra="forbid"`), montagem dos corpos (só campos do modelo; PATCH só o que mudou) e mapeamento de erros 422 para campos (puro, testado) |
| `lib/crud.js` | formulário em `z-dialog` guiado por campos, diálogo de segredo de uso único, filtros e seletor de projeto |
| `lib/tablestate.js` | preserva busca, ordenação, tamanho e página das tabelas entre atualizações |
| `lib/raw.js` | POST cru, só para ler o `confirm_token` do 428 do approve |
| `views/*.js` | uma view por tela: `{ title, load(route), render(data, route, ctx) }` |
| `test/` | `node --test` (sem dependência) |

## Rotas

`#/hoje` (padrão), `#/portfolio`, `#/portfolio/<slug>`, `#/agentes`, `#/infra`, `#/conhecimento`, `#/config` e, no grupo "Gerir", `#/tarefas`, `#/memoria[/<slug>]`, `#/prds[/<slug>]`, `#/bancos`, `#/acessos`. Tela desconhecida volta para Hoje; slug inválido é descartado.

## Tela -> endpoints

| Tela | Leitura | Escrita (exige sessão) |
| --- | --- | --- |
| Hoje | `today`, `projects`, `infra`, `jobs?state=requested`, `tasks?status=proposta`, `events?open=1` | nenhuma |
| Portfólio | `projects`; no detalhe também `databases`, `tasks?project=`, `projects/{slug}/changes`, `projects/{slug}/docs?status=vigente`, `agent/context?project=` | `PATCH projects/{slug}` (`next_action` ao sair do campo; `is_active`) |
| Agentes | `agents/overview`, `agents/runs`, `jobs`, `job-templates`, `agents`, `grants`, `settings/thresholds`, `tasks?status=proposta` | `POST jobs/{id}/approve` (428 com `confirm_token` -> diálogo de confirmação dupla -> reenvio) e `reject`; `POST jobs/from-template` (só `template_id`); `POST tasks/{id}/approve`; `PATCH tasks/{id}` com `descartada` (rejeitar) |
| Infra | `infra`, `databases`, `collect/status` | nenhuma |
| Conhecimento | `knowledge?project=&kind=&q=&limit=500`, `projects`, `events?limit=60` | `POST events/{id}/resolve` |
| Configuração | `settings/thresholds` | nenhuma (edição em `/cockpit/config/`) |
| Tarefas (`#/tarefas`) | `tasks`, `projects` | `POST tasks` (criar/propor), `PATCH tasks/{id}` (título, texto, estado, prioridade, dependências; só o que mudou), `POST tasks/{id}/approve`. "Apagar" é estado `descartada` |
| Mudanças (`#/memoria/<slug>`) | `projects`, `projects/{slug}/changes` | `POST projects/{slug}/changes`, `POST projects/{slug}/changes/summaries` |
| PRDs (`#/prds/<slug>`) | `projects`, `projects/{slug}/docs`, `.../docs/{id}` (ler como texto) | `POST projects/{slug}/docs`, `PATCH .../docs/{id}` (vigente, substituído; este com confirmação) |
| Bancos (`#/bancos`) | `databases`, `projects` | `POST databases` (com `monitor` full/metadata), `POST databases/{id}/check`, `DELETE databases/{id}` (digitar o nome; não toca no arquivo) |
| Acessos (`#/acessos`) | `agents`, `grants`, `projects` | `POST agents`, `PATCH agents/{slug}`, `DELETE agents/{slug}` (digitar o slug), `POST agents/{slug}/token`, `POST/PATCH/DELETE grants` |
| Eventos (em Conhecimento) | `events` | `POST events`, `POST events/{id}/resolve` |
| Portfólio (detalhe) | (já listado) | `PATCH projects/{slug}`: `next_action` (ao sair do campo), `is_active`, `stage` |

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

## Limites conhecidos

- CPU, memória e disco não têm faixa em `settings/thresholds`: os medidores mostram o valor sem veredito de cor (o z-orbit aplica a regra própria de 60%/90%).
- Rede e internet não aparecem no anel externo (sem coletor).
- Busca, ordenação, tamanho e página das tabelas são preservados nas atualizações (reaplicados pelos controles do zui).
- O zui põe `white-space: nowrap` nas células; o `app.css` libera a quebra de linha.
- Aprovar/rejeitar, editar a próxima ação e resolver incidente só foram verificados até o redirecionamento ao login (sem sessão); o fluxo logado depende do Hil.
- Tarefas propostas rejeitadas viram `descartada` por `PATCH`; não há rota de rejeição dedicada.
- Celular: só não quebra (sidebar vira barra; orbit empilha).
