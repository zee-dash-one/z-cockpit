# 23 — Agentes: dashboard, cartões por agente, abas e detalhe

Onda 2. **Modelo: sonnet.** Dependências: 17, 18, 19. Paraleliza com 20–22, 24–28, 36.

## Regras desta tarefa

- Leia antes: `/data/git/z-one/z-cockpit/AGENTS.md` (limites de segurança), `.docs/principios-ui.md`, `.docs/plano-ui-v2.md` (seção 3, linha Agentes; seção 10, item 3), `.docs/app-web.md` (Agentes), `.docs/seguranca.md` ("Aprovação e execução").
- Edite **só** os arquivos listados. **Não edite** `app.css`/`lib/ui.js`/`lib/quota-*.js` (anote "CSS que faltou").
- **Não commite**, não publique, não reinicie nada.
- Termine com: o que mudou, o que foi verificado, o que falta; ou `ESCALAR: <motivo>`.

## Contexto

`web/app/views/agentes.js` é uma página longa: fila de 5 chips de resumo, propostas, modelos de job, quota por agente, tabela de jobs (aprovar com 428 + `confirm_token` → diálogo de confirmação → reenvio via `lib/raw.js`; rejeitar), execuções, agentes e concessões. Leituras: `agents/overview` (`failures_24h`, `queue`, `quota`, `9router`, `sampled_at`), `agents/runs?agent=&limit=`, `jobs`, `job-templates`, `agents`, `grants`, `settings/thresholds`, `tasks?status=proposta`. Agentes executáveis: `claude, codex, gemini, opencode, agy`. A tarefa 19 criou `route.section` ∈ `fila, execucoes, propostas, acessos, agente` e `route.slug` (agente) para `#/agentes/agente/<agente>`.

**Não mude a lógica de aprovação** (fluxo 428/confirm_token, `confirmDialog`, `withBusy`): só mova o código para a aba `fila`.

## Arquivos

- `web/app/views/agentes.js`
- criar `web/app/lib/agents-view.js` (puro: modelo dos cartões, alertas, último status por agente) e `web/app/test/agents-view.test.js`

## Passos

1. **Dashboard** (`#/agentes`, busca `agents/overview`, `agents/runs?limit=50`, `settings/thresholds`, `jobs?state=requested`):
   - cartões de número: falhas em 24 h (link `execucoes`), aguardando aprovação (link `fila`), rodando, quota mais alta (link `#/infra/quotas`);
   - "Em alerta": jobs `requested`, agentes cuja última execução falhou, quotas em perigo pela faixa do usuário (`stateFromThresholds` de `lib/format.js`; nunca número fixo);
   - grade `.app-grid-cards` com um cartão por agente executável: nome (link para `#/agentes/agente/<agente>`), provedor (`AGENT_PROVIDER` de `smart-search.js`), última execução como `status({ kind: success ? "ok" : "fail", at: ended_at || started_at })`, até 3 meters nativos de quota reaproveitando `topMeters`/`classify` de `lib/quota-view.js` (importe; não edite), e `data-slot="assign"` vazio (tarefa 31);
   - 9router: uma linha de texto com `status` (não chip).
2. **Abas** (barra de links; cada aba busca só o que desenha):
   - `fila`: tabela de jobs (estado com `flowState`; só `requested` e `failed` com cor) + aprovar/rejeitar (fluxo atual) + painel "Criar job de modelo" (atual);
   - `execucoes`: tabela de `agents/runs` com busca inteligente (agente com aliases, estado, projeto);
   - `propostas`: tarefas propostas (aprovar `POST tasks/{id}/approve`, rejeitar `PATCH` com `descartada`), `countBadge` no cabeçalho;
   - `acessos`: agentes e concessões **só leitura** em texto (sem chips de slug/escopo), link "Gerir em Acessos" → `#/acessos`.
3. **Detalhe** `#/agentes/agente/<agente>`: "Voltar para os agentes", execuções desse agente (`agents/runs?agent=`), jobs dele, link "Ver quota" → `#/infra/quotas/<agente>`, e uma seção vazia "Tarefas atribuídas" com `data-slot="assigned"` (a tarefa 31 preenche). Agente fora da lista → volta ao dashboard com aviso.
4. Nenhum `chip(` ou `ageBadge(` sobra no arquivo.
5. Testes puros: alertas (job requested, falha recente, quota em perigo só com faixa configurada), último status por agente, agente desconhecido.

## Critérios de aceite

- [ ] `grep -c "chip(\|ageBadge(" web/app/views/agentes.js` = 0
- [ ] `node --test test/` passa
- [ ] Aprovar job com confirmação dupla segue igual (diff da função de aprovação só move de lugar)
- [ ] Sem número fixo de faixa no código

## Testes

```sh
cd /data/git/z-one/z-cockpit/web/app && node --test test/
```
