---
id: cockpit.conhecimento.cotas-calculo
title: "Como as cotas são calculadas no z-cockpit"
summary: "Fontes, precedência, percentuais, severidade, janelas, contas por provedor, rate limiting, Codex pago/grátis, OpenCode, Grok, 9router, detector cota.agente, quota_overview, config do Hil."
kind: reference
tags: [conhecimento, cotas, agent-control, rate-limiter, opencode, codex, openrouter, alertas]
parent: cockpit.conhecimento
status: stable
updated: 2026-12-17
---

# Como as cotas sao calculadas no z-cockpit

## Contexto

> **Fonte única:** este documento descreve o comportamento em vigor no código (`server/collectors/quotas.py`, `server/alert_detectors.py`, `server/derive.py`, `server/codex_quota.py`, `deploy/bin/agent-control.sh`, `deploy/bin/rate-limiter.sh`, `server/collectors/ninerouter.py`). Não duplique valores aqui; consulte a fonte.

---

## Visão geral

O cockpit mede o uso no host, por estas fontes:

1. `agent-control.sh` — contadores locais por agente/unidade/período (`/opt/data/MALICE/agent-control/`)
2. `rate-limiter.sh` — janelas deslizantes 1m/30m por agente/unidade (`/opt/data/MALICE/rate-limits/`)
3. `opencode-usage.py` — retrato do banco SQLite do OpenCode (`~/.local/share/opencode/opencode.db`), via `host-snapshot.sh`
4. `grok-usage-report.py` e `agy-usage-report.py` — consumo das contas Grok e AGY
5. `ninerouter-usage-export.py` (root) — exporta uso do 9router para `/opt/data/z-cockpit/host/ninerouter-openrouter.json`
6. `claude-usage.py` — soma os transcritos do Claude Code (`~/.claude/projects`), via `host-snapshot.sh` (`claude-usage.json`)

Coletor `quotas` (5 min) valida estrito e grava em `quotas`:
- `provider` = `<agente>:<unidade>` ou `<provedor>-<conta>:<unidade>` (ex.: `openrouter-a:requests`)
- `window` = `5h` | `daily` | `weekly` | `monthly` | `1m` | `30m`
- `used`, `lim`, `ts`

---

## Fontes por agente

| Agente | Fonte primária | Janelas | Limite (`lim`) | Obs |
|--------|---------------|---------|----------------|-----|
| **Codex** | `agent-control.sh` + `codex-quota.json` | daily/weekly/monthly | `limits.conf` local **ou** janelas conta paga (5h/semanal) | Se paga (`codex_quota.account_is_paid`), descarta `codex:*` do `agent-control` |
| **Claude Code** | `claude-usage.py` (transcritos; uso real, inclui sessões fora do cockpit) | daily/weekly/monthly | semanal: `limits.conf`; diário/mensal sem teto | Tokens = entrada + criação de cache + saída; leitura de cache não conta. Sem o retrato, vale o contador do `agent-control.sh` |
| **OpenCode** | `opencode-usage.py` (retrato) | daily/weekly/monthly | `NO_CEILING = 999_999_999` (sem teto) | Substitui `opencode:*` do `agent-control`; `free_hits` em `daily` |
| **Gemini** | `agent-control.sh` | daily | `limits.conf` | |
| **agy** | `agy-usage-report.py --json` | 5h/weekly | 10000 (centésimos %) | `agy:gemini` e `agy:3p`; ver `cockpit.agy-quotas` |
| **OpenRouter** | `ninerouter` (9router) | daily | `quota_contas` (Hil) ou 1000 req/dia/conta | 1 linha/conta ativa: `openrouter-<conta>:requests`; total não alerta |
| **Grok** | `grok-usage-report.py --json` | weekly/monthly | `GROK_LIM = 10_000` (centésimos %) | Só `kind=plan`; `used` = centésimos do % |

---

## Precedência (uma fonte por provider/janela)

Em `quotas.run()`:
1. **OpenCode** vence `agent-control` para `opencode:*` → remove `opencode:*`
2. **Claude** vence `agent-control` para `claude:*` (herda o teto semanal do `limits.conf`)
3. **Grok** vence `agent-control` para `grok:plan` → remove `grok:plan`
4. **AGY** vence `agent-control` → remove `agy:tokens` e `agy:requests` (taxa `1m`/`30m` continua)
5. **Codex conta paga**: se `codex_local_applies() == False`, remove `codex:*` (daily/weekly/monthly)

> Princípio: uma fonte de verdade por provider/janela.

---

## Percentual e severidade

```
pct = 100.0 * used / lim
```
- `lim <= 0` ou `lim >= NO_CEILING` → **sem teto** → ignorado
- `used`/`lim` nulos → ignorado

Severidade pela régua `thresholds.quota` (`alert_settings`):
- `warn_pct` (ex.: 70) → aviso (amarelo)
- `danger_pct` (ex.: 90) → crítico (vermelho)
- `enabled` liga/desliga
- Função: `thr.level_asc(pct, warn_pct, danger_pct)` → `GREEN` | `YELLOW` | `RED`

Mesma régua: painel Quotas, detector `cota.agente`, `quota_overview` (RAG).

---

## Janelas de alerta (`quota_alert_windows`)

Config em `alert_settings` (UI Configuração):
```json
{
  "padrao": ["weekly", "monthly"],
  "por_provedor": {
    "openrouter": ["daily"], "codex": ["weekly", "monthly"],
    "claude": ["weekly"], "gemini": ["daily"], "agy": ["weekly"]
  }
}
```
- Detector `cota.agente` só alerta nas janelas configuradas do provedor base.
- OpenRouter (por conta): janela = provedor base (`daily`).

---

## Contas cadastradas (`quota_contas`)

Só OpenRouter hoje:
```json
{"provedores": {"openrouter": {"unidade": "requests", "contas": [{"nome": "a", "limite": 1000}]}}}
```
- Linha: `openrouter-a:requests` (provider inclui conta)
- Limite = cadastro da conta
- Conta ativa fora do cadastro → limite do coletor (`DEFAULT_LIMITS["openrouter"] = 1000`)
- Conta inativa → linha "encerrada" (nulos) → alerta resolve
- Total `openrouter:requests` **nunca alerta**

---

## Rate limiting (1m/30m)

Separado das cotas. Fonte: `rate-limiter.sh` (`/opt/data/MALICE/rate-limits/`).
- Janelas deslizantes (timestamps, limpa > janela)
- Limites hardcoded no script (`RATE_LIMITS` por agente/unidade/janela)
- Ex.: `codex_requests_1m=5`, `codex_requests_30m=100`
- Coletor grava `window = "1m"` e `"30m"`
- **Não usam `thresholds.quota`** — são taxa, não cota. Detector ignora `1m`/`30m`.

---

## Codex: conta paga vs. grátis

Arquivo: `server/codex_quota.py`
- **Paga** = `codex-quota.json` tem janelas 5h (300min) e semanal (10080min) vigentes (`resets_at > now`), última até 7 dias (`PAID_MAX_AGE`)
- **Gratuita** = só limite mensal
- `codex_local_applies(dir, now)` → `True` se gratuita (teto local); `False` se paga (janelas da conta)
- `without_local_codex(rows, ...)` remove `codex:*` (daily/weekly/monthly) quando paga
- Defeito: [auditoria](../codex-quotas.md)

---

## OpenCode: sem teto publicado

Doc: `cockpit.opencode-quotas` (zk).
- Zen não publica limite grátis; único dado: `provider.free-limit` (erro 429)
- Plano Go: 5h (20%), semanal (50%), mensal. **Valores em $ não publicados**
- Cockpit: `lim = NO_CEILING` → sem cor por %; detector não alerta
- Decisão aberta: teto diário opcional do usuário

---

## Grok: % em centésimos

Ver `cockpit.grok-quotas`.

---

## 9router / OpenRouter

**Exportador** (`deploy/bin/ninerouter-usage-export.py`, root, 5min):
- Lê `usageHistory` do 9router (`provider=openrouter`, status `ok/success`)
- Conta por conta ativa (`isActive`) e dia UTC (corte OpenRouter)
- Gera `/opt/data/z-cockpit/host/ninerouter-openrouter.json` (`v:1`, `accounts: [{name, active, today, days}]`)

**Coletor** `ninerouter` (5min):
- Valida 64KB, esquema, idade ≤15min
- Grava `provider=openrouter-<conta lower>:requests`, `window=daily`, `used=hoje UTC`, `lim=quota_contas` ou 1000
- Inativa → linha "encerrada" (nulos)

---

## Tabela `quotas`

```sql
CREATE TABLE quotas (
  id INTEGER PRIMARY KEY,
  provider TEXT NOT NULL, window TEXT NOT NULL, ts TEXT NOT NULL,
  used INTEGER, lim INTEGER,
  UNIQUE(provider, window, ts)
);
```

---

## Consultas-chave

**Última por provider/janela** (detector, `quota_overview`):
```sql
SELECT q.provider, q.window, q.used, q.lim
FROM quotas q JOIN (
  SELECT provider, window, MAX(id) mid FROM quotas
  WHERE window NOT IN ('1m','30m') GROUP BY provider, window
) m ON m.mid = q.id
```

**Taxa (1m/30m):**
```sql
SELECT * FROM quotas WHERE window IN ('1m','30m') ORDER BY ts DESC;
```

---

## Detector `cota.agente` (`alert_detectors.py::detect_quota`)

1. Coletor `quotas` não `ok` → `None` (keep)
2. `thresholds.quota.enabled == False` → vazio
3. Lê `quota_alert_windows` e `quota_contas`
4. Para cada linha (já sem `without_local_codex`):
   - Extrai `base`, `account` (se `-`), `unit`
   - Provedor por conta (`prefix` em `accounts` ou `AUTO_ACCOUNT_PROVIDERS`):
     - Limite = cadastro ou padrão coletor; unidade = cadastro
     - Conta fora do cadastro e não-auto → ignora
   - Provedor por conta sem sufixo → ignora (total não alerta)
   - Janela em `quota_alert_windows["por_provedor"][base]` ou `padrao`
   - `lim > 0` e `< NO_CEILING` e `used` não nulo → `pct`
   - Severidade por `thresholds.quota`
   - `Finding` kind `cota.agente`, fp `cota.agente:<provider>:<window>`

---

## `quota_overview` (RAG / painel Hoje)

`derive.quota_overview(conn, states, th)`:
- `th.quota.enabled == False` → `desligado`
- Coletor gap → `unknown` + motivo
- Mesma query (sem `1m`/`30m`, sem `without_local_codex` — já no coletor)
- Filtra `lim > 0`, `used` não nulo
- Pior `MAX(pct)`
- `sig(level, {provider, window, pct}, reason)`

---

## Configuração do Hil (UI Configuração → Quotas)

| Campo | Onde | Efeito |
|-------|------|--------|
| `thresholds.quota.warn_pct` | `alert_settings` | Amarelo (padrão 70) |
| `thresholds.quota.danger_pct` | `alert_settings` | Vermelho (padrão 90) |
| `thresholds.quota.enabled` | `alert_settings` | Liga/desliga |
| `quota_alert_windows.padrao` | `alert_settings` | Janelas padrão |
| `quota_alert_windows.por_provedor.<slug>` | `alert_settings` | Sobrescreve por provedor |
| `quota_contas.provedores.<prov>.unidade` | `alert_settings` | Unidade (hoje `requests`) |
| `quota_contas.provedores.<prov>.contas[]` | `alert_settings` | Lista `nome`, `limite` |

---

## Limites padrão `agent-control.sh` (`/opt/data/MALICE/agent-control/limits.conf`)

> Atualize: `agent-control.sh limits <agente> <unidade> <periodo> <valor>`

| Agente | Unid | Período | Limite | Reset |
|--------|------|---------|--------|-------|
| codex | tokens | monthly | 1M | monthly |
| codex | requests | monthly | 1K | monthly |
| claude | tokens | weekly | 500K | weekly |
| claude | requests | weekly | 1K | weekly |
| opencode | tokens | weekly | 999M | weekly |
| opencode | requests | weekly | 999M | weekly |
| gemini | tokens | daily | 1.5M | daily |
| gemini | requests | daily | 50 | daily |
| agy | tokens | weekly | 2M | weekly |
| agy | requests | weekly | 1K | weekly |

---

## Rate limits padrão `rate-limiter.sh`

| Agente | Unid | 1m | 30m |
|--------|------|-----|-----|
| codex | requests | 5 | 100 |
| codex | tokens | 50K | 500K |
| gemini | requests | 5 | 100 |
| gemini | tokens | 100K | 1M |
| agy | requests | 10 | 200 |
| agy | tokens | 100K | 1M |
| claude | requests | 10 | 200 |
| claude | tokens | 50K | 500K |
| opencode | requests | 999K | 999K |

---

## Verificação rápida no host

```bash
/opt/data/MALICE/scripts/agent-control.sh status
/opt/data/MALICE/scripts/rate-limiter.sh status
sqlite3 /opt/data/z-cockpit/cockpit.db "
  SELECT provider, window, used, lim, ts FROM quotas
  WHERE window IN ('daily','weekly','monthly')
  ORDER BY provider, window, ts DESC LIMIT 50;
"
sqlite3 /opt/data/z-cockpit/cockpit.db "
  SELECT key, value FROM alert_settings WHERE key LIKE 'quota%';
"
```

---

## Pendências

1. Teto diário opcional OpenCode (usuário define, sem padrão)
2. API uso/saldo conta OpenCode — se existir, exige token; **não usar** sem Hil
3. Confirmar valor janela 5h Go no console antes de alerta em $
4. Estender `AUTO_ACCOUNT_PROVIDERS` (hoje só `openrouter`)
5. Grok `team/no_billing` — decidir se aparece "sem cota" no painel

---

## Referências

- Código: `server/collectors/quotas.py`, `server/alert_detectors.py::detect_quota`, `server/derive.py::quota_overview`, `server/codex_quota.py`, `server/collectors/ninerouter.py`
- Scripts: `deploy/bin/agent-control.sh`, `deploy/bin/rate-limiter.sh`, `deploy/bin/opencode-usage.py`, `deploy/bin/ninerouter-usage-export.py`
- Zk: `cockpit.opencode-quotas`, `cockpit.agendamento.motor-alertas#cota-disco-e-deploys`, `cockpit.seguranca.rotinas-alertas#lacunas-fechadas-em-06122026-so_avisar-exemplos-cota-disco-deploys`
- Testes: `tests/blue/test_opencode_usage_blue.py`, `tests/blue/test_alerts_blue.py::test_quota_long_windows_only_by_default`, `tests/blue/test_alerts_blue.py::test_openrouter_per_account_daily`

---

*z-cockpit#25 — 2026-12-17*