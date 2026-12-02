# Plano de execução: zvault, 02, 03 e 04

Pedido do Hil em 02/12/2026. Ordem fixa; cada etapa só começa quando a anterior passa nos testes.

| Etapa | O quê | Quem executa | Validação externa |
| --- | --- | --- | --- |
| 0 | zvault vira projeto próprio em `/data/git/z-one/zvault` (docs, plano, git) | subagente nível 1 (`coder`) | revisão da sessão principal |
| 1 | 02 — coletores e RAG | subagente nível 2 (sonnet) | opencode (revisão adversarial) |
| 2 | 03 — jobs, runner e aprovações | subagente nível 2 (sonnet) | opencode ou MALICE |
| 3 | 04 — infra e conhecimento | subagente nível 2 (sonnet) | opencode |

Escalada: se o nível 2 falhar duas vezes nos testes, sobe para `senior` (opus) com o histórico.

## Testes

- `tests/` com pytest, banco temporário por teste (`COCKPIT_DB` em `tmp_path`). Nunca o banco de produção.
- **Azuis** (`tests/blue/`): o comportamento esperado, os itens de "Verificação" de cada `.todo`.
- **Vermelhos** (`tests/red/`): ataque e cenários inusitados. Exemplos: saída de script malformada,
  URL apontando para `file://` ou para a rede interna, nome de arquivo com `../`, checkbox dentro de bloco de
  código, relógio voltando, banco travado, payload com campo extra, aprovar duas vezes ao mesmo tempo,
  `kind` fora da allowlist, injeção de shell em campo de job, coletor que nunca termina.
- Rodar: `.venv/bin/python -m pytest -q` na raiz do repo.

## Regras que valem para todos

- Nenhuma rota HTTP executa comando. Coletor e runner são processos separados.
- Coletor só lê. Nada de `mode=rw`, nada de escrever em repo de projeto.
- Sem segredo em log, teste ou commit. Token de produtor fora do repo.
- Unidades systemd ficam em `deploy/systemd/` no repo. Instalar, habilitar ou reiniciar
  qualquer unidade exige o "sim" do Hil.
- Não tocar nos arquivos do outro agente (zui): `web/shell/`, `packages/`, `AGENTS.md`,
  `.todo/README.md`, `.docs/zui.md`, `.todo/10-*`, `.todo/11-*`.
