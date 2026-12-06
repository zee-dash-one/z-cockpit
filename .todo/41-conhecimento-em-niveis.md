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
4. [ ] **Gestão (fase 2)**, só com o "sim" do Hil: `POST /api/knowledge/validate` primeiro; depois `knowledge_changes`, job `docs_write`, unidade `z-cockpit-docs-writer` e a mudança na allowlist do `AGENTS.md` (texto em `.docs/conhecimento/gestao.md`). Testes red antes.
5. [ ] **z-vault:** `.docs/INDEX.md` com raiz `vault`, converter `cofre.md` e `tutorial.md`, regra no `AGENTS.md` de lá, `zk validate` no CI/local.
6. [ ] **cubu_bot** (hoje `z-bots`, será renomeado): raiz `cubu`; esperar o rename para não trocar caminhos duas vezes.
7. [ ] **Extrair `zk/`** para repositório próprio quando o segundo projeto adotar (o cockpit fixa a versão).

## Verificação

- [x] `python3 zk validate` no cockpit: 0 erro (avisos só nos legados)
- [x] `python3 -m pytest -q` verde
