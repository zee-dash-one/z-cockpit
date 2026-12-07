# .todo — tarefas abertas

Índice único das frentes de trabalho do z-cockpit. Só o que está **ativo** permanece aqui. O plano completo está em [`.docs/plano.md`](../.docs/plano.md).

## Tarefas abertas — MVP (na ordem de execução)

- [ ] [01 — Fundação: schema, API e Hoje](01-fundacao.md)
- [ ] [02 — Coletores e RAG](02-coletores.md)
- [ ] [03 — Agentes e aprovações](03-agentes-aprovacoes.md)
- [ ] [04 — Infra e Conhecimento](04-infra-conhecimento.md)
- [ ] [06 — Bancos SQLite por projeto](06-bancos-sqlite.md) (junto com 04, dias 7–8)
- [ ] [05 — Publicação: nginx, systemd e portal](05-publicacao.md) (último passo do MVP)

## Fase 2 (fora do MVP)

- [ ] [07 — Cofre de segredos por projeto](07-cofre.md)
- [ ] [08 — Cérebro de tarefas e decisões](08-cerebro-tarefas.md)
- [ ] [09 — Agendamento e alertas no cockpit](09-agendamento-alertas.md) (substitui cron do z-cron e sininho antigo) (dependente da 01; desenho em `.docs/cerebro.md`)

## Conhecimento

- [ ] [43 — Tela de Conhecimento que ajuda a decidir](43-tela-conhecimento.md) (desenho aguardando aprovação)
- [ ] [41 — Conhecimento em níveis](41-conhecimento-em-niveis.md) (base pronta em 06/12/2026; próximas: regra no AGENTS.md, converter os docs, tela, gestão, z-vault, cubu_bot)

## Interface (zui)

- [x] [10 — zui, plano 1: fundação](10-zui-fundacao.md) (pronto em 02/12/2026)
- [x] [11 — zui, plano 2: componentes](11-zui-componentes.md) (pronto em 02/12/2026)
- [x] [12 — zui, plano 3: z-orbit](12-zui-orbit.md) (pronto em 03/12/2026)

## Como operar

1. Leia [`AGENTS.md`](../AGENTS.md) → este arquivo → [`.docs/README.md`](../.docs/README.md) → arquivo da tarefa.
2. Uma tarefa por arquivo `NN-slug-curto.md`, com objetivo, decisões e checklist de verificação.
3. Sem dúvida de escopo aberta no código: pare e pergunte ao Hil.
4. Ao concluir, atualize os documentos afetados e remova a tarefa do índice.
