# Orientações para agentes — z-cockpit

> **Antes de procurar nos docs: use `python3 zk find --q <termos>` (na raiz do repositório), não `grep -r` nem busca de texto da sua ferramenta.** Três comandos: `python3 zk find --q <termos>` → `python3 zk show <id> --toc` → `python3 zk show <id> --section <âncora>`. Custa cerca de 1,5 mil caracteres; `grep -r` custa 7 a 12 mil tokens. Detalhe na regra de documentação em níveis abaixo.

Cockpit pessoal de portfólio e operações do Hil, e cérebro compartilhado dos agentes: tarefas, decisões, memória dos projetos e saúde do servidor. Leia este arquivo antes de mexer em qualquer coisa.

## Regra única

1. Faça o que o Hil pedir acima de tudo.
2. Documentação em português. Código e commits em inglês.
3. Este projeto **documenta e constrói** o cockpit. Ele não autoriza alterar o host, o nginx ou outros projetos sem pedido explícito.
4. **Teste antes do código:** escreva o teste que falha (`tests/blue` para o comportamento, `tests/red` para abuso; `web/app/test` na tela), veja falhar e só então implemente. Trabalhar na `main`, sem branch por tarefa, salvo pedido explícito. Commits por escopo, com motivo, alteração e validação.
5. Nunca imprimir senha, token, chave ou conteúdo de `.env` em log, commit ou resposta. Valores de rede ficam no `.env` (modelo em [`.env.example`](.env.example)).
6. **Uma única fonte de verdade para cada dado**, principalmente o externo (lista de agentes, limites de cada agente, docs de conhecimento, PRDs, saúde e status do servidor): leia da fonte, nunca copie o valor para lista, constante ou texto próprio; sem fonte, a tela diz "sem medição" e não inventa número. Ver [.docs/fonte-unica.md](.docs/fonte-unica.md).
7. Separe, no texto, o que foi **verificado**, a **decisão** e a **pendência**. Documento antigo não reabre decisão já substituída.
8. **Procure no conhecimento com o `zk`, não com `grep -r`.** Receita de 3 comandos: `zk find --q <termos>` (acha o nó e a seção certos, ~1,5 mil caracteres) → `zk show <id> --toc` → `zk show <id> --section <âncora>`. `grep -r` em `.docs/` gasta 7 a 12 mil tokens por pergunta; o `zk`, menos de 2 mil. O `zk` vem no repositório: `python3 zk ...` na raiz funciona em qualquer cópia; onde houver o atalho `zk` no PATH, é o mesmo. Mudou algo em `zk/`? Rode `deploy/zk-sync.py` (ver [ferramentas.md](.docs/conhecimento/ferramentas.md)). Comece por [`.docs/INDEX.md`](.docs/INDEX.md) e leia [`.docs/conhecimento/consumo.md`](.docs/conhecimento/consumo.md) se for a primeira vez; nunca carregue a pasta inteira. Ao escrever ou converter, siga [`.docs/conhecimento/escrita.md`](.docs/conhecimento/escrita.md): mantenha a ideia geral, resolva ponto a ponto, com exemplos, de forma progressiva. Antes do commit, rode `zk validate` e `zk build` e commite `.docs/_index.json` junto. A mesma regra vale no z-vault e no cubu_bot, cada um com o seu id de raiz.

## Ordem de leitura

[`README.md`](README.md) → este arquivo → [`.docs/INDEX.md`](.docs/INDEX.md) (mapa por níveis; regra 7) → [`.todo/README.md`](.todo/README.md) → documento do assunto.

## Documentação

### Produto e interface

| Documento | Conteúdo |
| --- | --- |
| [.docs/visoes.md](.docs/visoes.md) | as cinco visões, layout do Hoje, regras de sinal (RAG) e KPIs |
| [.docs/prd-design-system.md](.docs/prd-design-system.md) | PRD do design system: tokens, tipografia, geometria, componentes, telas, prioridade de conteúdo e decisões pendentes |
| [.docs/design.md](.docs/design.md) | casca visual construída: regiões, navegação, cores e regras desta fase |
| [.docs/zui.md](.docs/zui.md) | zui: framework de interface genérico (CSS + JS) extraído do design system; decisões, nomes, grid e ordem de trabalho |
| [.docs/zui-orbit.md](.docs/zui-orbit.md) | z-orbit: painel central do Hoje (círculo de foco, anéis, lista e conectores) no zui; geometria, JSON e acessibilidade |
| [.docs/glossario.md](.docs/glossario.md) | termos oficiais (concessão, proposta, ajuste pequeno, registro de mudança, PRD…) |

### Cérebro dos agentes

| Documento | Conteúdo |
| --- | --- |
| [.docs/cerebro.md](.docs/cerebro.md) | tarefas de servidor e de projeto, concessões, memória de mudanças, PRDs, acesso dos agentes aos projetos, regra para o `AGENTS.md` de cada projeto |
| [.docs/agendamento.md](.docs/agendamento.md) | rotinas, portão de regras, eventos, alertas, canais e entregas (arquitetura v2: o cockpit como sistema central de automação e observabilidade) |

### Técnica

| Documento | Conteúdo |
| --- | --- |
| [.docs/arquitetura.md](.docs/arquitetura.md) | componentes, fluxo de escrita e aprovação, coletores, degradação |
| [.docs/modelo-dados.md](.docs/modelo-dados.md) | tabelas, estado derivado, retenção e backup |
| [db/schema.sql](db/schema.sql) | DDL SQLite (fonte do schema) |
| [.docs/api.md](.docs/api.md) | endpoints no ar (v0.1) e planejados |
| [.docs/seguranca.md](.docs/seguranca.md) | acesso interno, token de produtor, allowlist, autenticação pendente |
| [.docs/bancos.md](.docs/bancos.md) | bancos SQLite por projeto, sempre em leitura |
| [.docs/cofre.md](.docs/cofre.md) | cofre de segredos por projeto e ambiente (`zvault`, fase 2) |
| [.docs/componentes.md](.docs/componentes.md) | modularização e contrato de componente |

### Tarefas

Índice em [.todo/README.md](.todo/README.md).

| Tarefa | Assunto |
| --- | --- |
| [01](.todo/01-fundacao.md) | fundação: schema, API e Hoje |
| [02](.todo/02-coletores.md) | coletores e RAG |
| [03](.todo/03-agentes-aprovacoes.md) | agentes e aprovações |
| [04](.todo/04-infra-conhecimento.md) | infra e conhecimento |
| [05](.todo/05-publicacao.md) | publicação: nginx, systemd e portal |
| [06](.todo/06-bancos-sqlite.md) | bancos SQLite por projeto |
| [07](.todo/07-cofre.md) | cofre (fase 2) |
| [08](.todo/08-cerebro-tarefas.md) | cérebro de tarefas e decisões |
| [09](.todo/09-agendamento-alertas.md) | agendamento e alertas |

## Onde fica cada coisa

| O quê | Onde |
| --- | --- |
| Código da API | [`server/`](server/) (FastAPI); serviço `z-cockpit.service` em `127.0.0.1:9090` |
| Casca visual publicada | [`web/shell/index.html`](web/shell/index.html), copiada para `/opt/data/z-cockpit/www/` e servida em `/cockpit/` |
| SPA (Vite + Svelte) | [`web/src/`](web/src/) — ainda não publicada |
| Banco de produção | `/opt/data/z-cockpit/cockpit.db` (dono `zcockpit`, modo 600) |
| Deploy do código | `/opt/z-cockpit/app` (cópia do commit) e `/opt/z-cockpit/venv` |
| Ambiente do serviço | `/etc/z-cockpit/cockpit.env` (fora do repo) |

Publicar o front: `deploy/publish-web.sh` copia `web/app/` para `/opt/data/z-cockpit/www/app/`; a raiz `/cockpit/` responde 301 para `/cockpit/app/` (o `www/index.html` antigo fica só como backup). Mudança na API exige atualizar `/opt/z-cockpit/app` e reiniciar `z-cockpit.service`.

## Limites de segurança (não negociáveis)

- O serviço escuta **somente** `127.0.0.1:9090`. Nada de `0.0.0.0`.
- Nenhum handler HTTP executa comando. Execução só pelo runner, a partir de `jobs` com `state=approved`.
- A allowlist de jobs é fechada: `run_agent`, `deploy`, `restart_service`, `backup` e `docs_write`. `docs_write` só nasce de um pedido do `hil` com sessão local própria na gestão de docs (`POST /api/knowledge/changes`), só é aprovado em `POST /api/knowledge/changes/{id}/approve` (mesma regra) e só roda no executor `z-cockpit-docs-writer`: grava só em `.docs/` dos repositórios da lista fixa, valida com o `zk` antes, recusa `.docs/` com alteração não commitada, gera sempre um commit só com esses caminhos e um evento, e nunca faz push. Nenhum outro caminho (produtor, modelo, rotina, despacho, runner genérico) aceita `docs_write`; agentes só sugerem (validar e abrir tarefa `proposta`). A UI só cria job escolhendo o id de um modelo fixo do servidor **ou despachando uma tarefa existente (id da tarefa + agente + tier, listas fechadas); o prompt e o diretório de trabalho são montados pelo servidor, sem texto do cliente.** Todo job criado pela UI ou por uma rotina passa por aprovação: humana (`hil`), ou antecipada por uma permissão vigente do agente (definida por `hil`, revogável, com peso, repositórios, limite diário e validade opcionais; sem permissão vigente o job espera na fila).
- Automação é **rotina** (relógio único, portão de regras, eventos e alertas). Só o `hil` com sessão local própria cria ou altera rotinas, regras, canais de aviso e permissões de execução; agentes só leem. O cron de sistema e timers soltos não criam job. Ver [.docs/agendamento.md](.docs/agendamento.md).
- Toda permissão é do Hil primeiro. Agentes recebem e perdem concessão. Só `melchior` (no cockpit, o usuário `hil`: a mesma pessoa) aprova jobs e revela segredos; MALICE e SIX só leem.
- Sem segredo no banco. Só nomes e referências (inclusive chaves SSH: só o nome).
- Reiniciar container, servidor ou unidade exige o "sim" do Hil.

**Estado atual (07/12/2026):** a escrita exige autenticação (`COCKPIT_AUTH_MODE=local`; leitura aberta). Humano usa sessão local própria; agente usa token em `/etc/z-cockpit/agent-tokens`. Ver [.docs/api.md](.docs/api.md).

## Onde documentar

| O quê | Onde |
| --- | --- |
| Visão de produto e regras | `.docs/visoes.md` |
| Design system e telas | `.docs/prd-design-system.md` e `.docs/design.md` |
| Termos | `.docs/glossario.md` |
| Cérebro, tarefas e permissões | `.docs/cerebro.md` |
| Componentes e fluxo | `.docs/arquitetura.md` |
| Schema | `db/schema.sql` e `.docs/modelo-dados.md` |
| Contrato da API | `.docs/api.md` |
| Tarefas abertas | `.todo/README.md` e o arquivo da tarefa |

## Tarefas e decisões (z-cockpit)

Antes de editar qualquer arquivo deste projeto, consulte as tarefas e decisões no z-cockpit. Se a tarefa não existir, proponha uma. Não implemente sem tarefa aprovada.

- **Ajuste pequeno não exige tarefa:** é o que não mexe em segurança, dados, funcionamento de serviços nem acessos. Exemplos: CSS, texto, arquivos de plano, testes e documentação auxiliar.
- **Consultar (leitura):** `curl -s "http://127.0.0.1:9090/api/tasks?scope=projeto&project=z-cockpit"`, na máquina do servidor.
- **Propor (escrita):** `POST /api/tasks` com `"status": "proposta"` e o token do seu agente em `/etc/z-cockpit/agent-tokens/` (cabeçalho `Authorization: Bearer`). O token nunca vai para repositório, prompt ou log.
- Desenho completo e permissões: `.docs/cerebro.md` no z-cockpit.

## Sincronia com a main

Mantenha tudo atualizado e nivelado com a `main` da origin. Vale para qualquer agente.

- **Ao começar:** `git fetch` e confira se a `main` local está igual à `origin/main`. Se estiver atrás, atualize antes de editar.
- **Ao terminar:** o trabalho concluído é commitado e vai para a `main` na origin (push), sem esperar pedido. Não deixe commit só local nem branch pronta sem mesclar.
- **Árvore com alterações de outra pessoa:** não as inclua no seu commit nem as descarte. Trabalhe numa `git worktree` e integre pela `main`.
- **Exceções:** branch de trabalho em andamento e projeto que o Hil mandou não mesclar. Nesses casos, diga no relatório o que ficou fora da `main`.
