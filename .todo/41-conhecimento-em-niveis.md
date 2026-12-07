# 41 — Conhecimento em níveis (docs ramificados para agentes)

**Status:** base feita em 06/12/2026 (desenho, CLI `zk`, coletor e rotas de leitura, dois pilotos convertidos). Desenho em [`.docs/conhecimento.md`](../.docs/conhecimento.md) (id `cockpit.conhecimento`). **Pedido do Hil (06/12/2026):** organização que ramifica como um índice que afunila a complexidade, com contexto em cada arquivo, que os agentes filtrem e carreguem só o que precisam; tela para criar, alterar e excluir; todo agente mantém a ideia geral e resolve ponto a ponto, com exemplos, de forma progressiva. Rollout: z-cockpit, depois z-vault, depois cubu_bot (hoje `z-bots`).

## Feito (06/12/2026)

- [x] Desenho, esquema, guia de escrita, guia de consumo, ferramentas, gestão (fase 2) e decisões em `.docs/conhecimento/`
- [x] `zk/` (stdlib): `build`, `validate`, `tree`, `find`, `show`; `.docs/_index.json` gerado
- [x] Coletor `knowledge` recursivo com front matter, mapa de seções e problemas; rotas `tree`, `search`, `doc` (só leitura)
- [x] Pilotos: `cofre.md` e `agendamento.md` viraram índice mais filhos; `.docs/INDEX.md` raiz com os demais como `draft`
- [x] Testes: `tests/blue|red/test_zk_*`, `tests/blue|red/test_knowledge_v2_*`

## Próximas etapas (em ordem)

1. [ ] **Regra no `AGENTS.md`** (orquestrador): ler o guia de consumo antes dos docs; converter seguindo o guia de escrita; `zk validate` e `zk build` antes do commit.
2. [ ] **Converter os docs restantes** (lista "A converter" no `INDEX.md`), um por commit, movendo texto sem reescrever. Áreas propostas (o agente pode ajustar com motivo):
   - `produto` (índice): `visoes`, `glossario`, `plano`
   - `interface` (índice): `design`, `principios-ui`, `padroes-graficos`, `componentes`; `prd-design-system` (53 KB), `app-web` (48 KB), `plano-ui-v2` (28 KB), `zui` (22 KB) e `zui-orbit` (19 KB) viram áreas próprias com filhos
   - `cerebro` (índice): `cerebro`
   - `tecnica` (índice): `arquitetura`, `modelo-dados` (14 KB: dividir), `bancos`, `infra-rede`, `opencode-quotas`
   - `api` (64 KB): índice por domínio (tarefas, jobs, rotinas, alertas, infra, conhecimento, cofre...)
   - `seguranca` (31 KB): índice com auth, aprovação e execução, superfície, rede
   - Ao final: `.docs/README.md` vira só um ponteiro; `zk validate --strict` sem aviso
3. [ ] **Tela de conhecimento (leitura)** em `web/` (outro agente): árvore, busca, mapa de seções e seção, com tokens; problemas do `zk validate` por doc.
4. [ ] **Gestão (fase 2)**, pedido do Hil em 06/12/2026 ("tela que permita alterar, criar e excluir"):
   - [x] Servidor (06/12/2026): `POST /api/knowledge/validate`, `POST|GET /api/knowledge/changes`, `GET .../{id}/content`, `approve|reject`; tabela `knowledge_changes`; job `docs_write` (quinto tipo, fora do runner genérico); executor `server/docs_writer.py`; unidades `z-cockpit-docs-writer.{service,timer}` (instaladas em 06/12); `zk.overlay`; testes `tests/blue|red/test_docs_write_*`. Desenho e desvios em `.docs/conhecimento/gestao.md`, contrato em `.docs/api/conhecimento.md`.
   - [x] Tela em `web/` (outro agente), consumindo o contrato.
   - [x] Regra de jobs no `AGENTS.md` (orquestrador; texto em `gestao.md#impacto-no-agentsmd`).
   - [x] Instalação (Hil): `melchior` no `zdev`, `COCKPIT_DOCS_WRITE_REPOS`, unidade e timer, nginx 64k em `/cockpit/api/knowledge/` (passos em `deploy/README.md`).
5. [ ] **z-vault:** `.docs/INDEX.md` com raiz `vault`, converter `cofre.md` e `tutorial.md`, regra no `AGENTS.md` de lá, `zk validate` no CI/local.
6. [x] **cubu_bot** (antes `z-bots`): raiz `cubu-bot`; no GitHub é `zee-dash-one/cubu-bot` desde 07/12/2026.
7. [ ] **Extrair `zk/`** para repositório próprio quando o segundo projeto adotar (o cockpit fixa a versão).

## Verificação

- [x] `python3 zk validate` no cockpit: 0 erro (avisos só nos legados)
- [x] `python3 -m pytest -q` verde

## Estado em 06/12/2026 (fim do dia)

- **Feito e em produção:** base (`zk`, índice, rotas de leitura), 103 nós do z-cockpit, regra 7 no `AGENTS.md`, tela de leitura, servidor da gestão (`docs_write`), z-vault (10 nós, regra 6 no `AGENTS.md` dele). **Publicado, sem uso real ainda:** tela de gestão (criar, editar, mover, excluir).
- **Gestão instalada (06/12/2026, 21:27), conferida em 07/12:** executor e timer ativos, variável, `zdev` e nginx 64k. Falta só a primeira mudança real do Hil pela tela.
- **Lacunas da API para a tela de gestão:** `GET /doc?raw=1` (hoje o corpo vem sem front matter e o editor o remonta), saber se o executor está instalado, documentar o formato de `ops` em `GET /changes`, tokens "antes" no `validate`, operação própria para renomear id.
- **Limpeza de links:** links com nome de seção para `cofre.md` (z-vault e `.todo`) e para `api.md`/`seguranca.md` caem no índice, não na seção exata; o índice tem mapa "onde foi cada seção".

## cubu_bot: plano original (executado; ver Fechamento)

Pedido do Hil: renomear local e repositório para `cubu_bot` e aplicar o mesmo conhecimento em níveis.

- **Bloqueios:** (1) o repositório no GitHub só o Hil renomeia (`gh` não autenticado aqui; o GitHub mantém redirecionamento); (2) há alterações não commitadas de outros agentes (cerca de 20 arquivos, p.ex. `core/desktop/app/main.js`, `core/thalamus/api/chat.py`), e mover a pasta no meio de uma edição quebra os caminhos deles. Fazer só quando o Hil disser que ninguém está trabalhando ali.
- **O bot em produção não depende da pasta:** o contêiner `botz-personal-telegram-gateway` roda de `/opt/botz-personal/`.
- **Passos:** `git mv`-equivalente (`mv /data/git/z-one/z-bots /data/git/z-one/cubu_bot`), `git remote set-url origin git@github.com:zee-dash-one/cubu_bot.git` depois do renome no GitHub, projeto do cockpit (slug `z-bots` → `cubu_bot`), texto de `AGENTS.md`/`README.md`/`help.md`/`hermes-bots.md` (deixar `post-mortem/` como histórico), `/opt/zlab/check_queue.py` (caminho fixo, 2 ocorrências), lista de palavras sensíveis do `egress_guard.py` da MALICE (manter `z-bots` e acrescentar `cubu_bot`), menções em memória da MALICE e em `z-skills`.
- **Conhecimento:** ids do `zk` não aceitam `_`: raiz `cubu-bot`. O `zk` só indexa `.docs/`, e o repositório tem `.docs/` (10 arquivos) e `docs/` (cerca de 25, com `ponte-local.md` de 69 KB): decidir mover `docs/*` para `.docs/` ou ensinar o `zk` a ler os dois; fazer na mesma passada, com a árvore limpa.

## Fechamento (06/12/2026, noite)

- **cubu_bot feito:** pasta local renomeada (`/data/git/z-one/cubu_bot`, link de compatibilidade `z-bots -> cubu_bot`), projeto do cockpit renomeado, 81 nós com raiz `cubu-bot`, `.docs/zk.json` com `{"extra_roots": ["docs"]}` (opção b: o `zk` lê `docs/` somente leitura; o executor de gestão grava só em `.docs/`). `zk` novo implantado em `/opt/z-cockpit/app`; a coleta já lista 104 docs do z-cockpit, 10 do z-vault e 83 do cubu_bot.
- **Falta do Hil:** (1) renomear o repositório no GitHub (`z-bots` -> `cubu_bot`) e então `git remote set-url origin git@github.com:zee-dash-one/cubu_bot.git`; (2) **fazer a primeira mudança real pela tela** (propor e aprovar com a senha do cockpit): o executor foi instalado em 06/12 às 21:27 e a gravação foi verificada de ponta a ponta no sandbox real contra um repositório descartável (ver `deploy/README.md`); falta só a primeira mudança real do Hil pela tela.
- **Pendente nos arquivos dos outros agentes:** converter `docs/tarefas-proposta.md` e `.docs/plano-execucao/andamento.md` quando forem commitados; enquanto tiverem alteração sem commit, o executor recusa jobs no cubu_bot (falha fechada).
- **Limpeza futura:** tirar o link `z-bots` quando as referências ao caminho antigo forem atualizadas (`/opt/zlab/check_queue.py`, `egress_guard.py` da MALICE, comandos `docker exec` em `aparelhos.md`), e o `seed.py` do cockpit passaria a listar o link como projeto se for rodado de novo.

## Renome no GitHub (07/12/2026)

O Hil renomeou o repositório (nome final: `zee-dash-one/cubu-bot`) e pôs a `main` como principal; o `origin` local foi atualizado e conferido. Nomes em uso: repositório `cubu-bot`, pasta `cubu_bot`, raiz dos docs `cubu-bot`. O item (1) de "Falta do Hil" acima está feito.

**Primeira mudança real pela tela (07/12/2026):** criação aplicada (mudança 1, commit `02f2471`). Faltam editar e excluir.
