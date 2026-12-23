---
id: cockpit.codex-quotas.armazenamento
title: "Cotas do Codex: armazenamento, atualização e estados"
summary: "Onde as janelas oficiais do Codex ficam guardadas, cadência configurável, estados ok, failed, stale e missing e campos da API. Leia ao mexer na tela ou no coletor de cotas."
kind: reference
tags: [codex, quotas, coletores, api]
parent: cockpit.codex-quotas
status: stable
updated: 2026-12-23
---

# Cotas do Codex: armazenamento, atualização e estados

## Contexto

Implementado em z-cockpit#32.05 (23/12/2026). A API e o coletor estão no ar desde 23/12/2026 (commit `812b517`) e já gravam as duas janelas. O `host-snapshot.sh` é instalado à parte, como root, porque o `deploy.sh` só copia o app. Ele está no ar desde 23/12/2026, 01:08, igual ao do repositório: `codex-quota-status.json` é gravado a cada minuto e a API devolve `attempted_at` e as duas janelas em `ok`. A falha total (`failed`) está coberta por teste e não foi provocada em produção.

## Regras

- **Onde fica:** tabela `quotas`, provedor `codex:plan`, janelas `5h` e `weekly`. `ts` é o instante real da medição, `used` são centésimos de percentual sobre `lim` 10000 e `reset_at` é o reset da própria janela. Sem mudança de schema.
- **Falha parcial:** a janela que não veio mantém a última linha, com data e reset.
- **Tentativas:** `host-snapshot.sh` grava `codex-quota-status.json` (`attempted_at`, `ok`, `interval_minutes`). Coleta que falha não sobrescreve `codex-quota.json`.
- **Cadência:** `CODEX_QUOTA_INTERVAL_MINUTES`, padrão 1. A leitura vale três ciclos, no mínimo 5 minutos. Para mudar, use um drop-in do systemd em `z-cockpit-host-snapshot.service` com `Environment=CODEX_QUOTA_INTERVAL_MINUTES=5`.
- **Estados por janela:** `ok`; `failed` (última tentativa falhou ou a coleta mais nova veio sem a janela); `stale` (medição velha ou reset já passado); `missing` (nunca medida). Só `missing`, ou `failed` sem medição anterior, vem sem percentual. Falha não vira zero.
- **API:** `GET /api/agents/overview` traz `codex_plan` (`interval_minutes`, `attempted_at`, `windows[]` com `window`, `state`, `used_pct`, `resets_at`, `sampled_at`). As linhas `codex:plan` de cota levam `state` e `available`. `codex_windows` e `codex_paid` continuam.
- **Tela (z-cockpit#32.06):** o cartão e a página do Codex leem `codex_plan.windows[]`. Mostram utilizado, disponível, renovação, contagem regressiva e última atualização. Fora de `ok`, a última medição permanece com a data e o aviso. Sem `used_pct` a linha diz "sem medição", nunca 0. A cadência não usa mais o corte fixo de 5 minutos. As barras `codex:plan` saem dos medidores locais do cartão, para não duplicar a cota oficial.
- **Validação (z-cockpit#32.07, 23/12/2026):** `codex-quota.py` devolveu 9% na janela de 5 h e 73% na semanal. O cartão publicado mostrou 9% utilizado · 91% disponível e 73% utilizado · 27% disponível, com resets 20h20 e 28/12 12h52. Os testes cobrem 1% e 60% utilizados, leitura velha e ausência de percentual. A janela de contexto não entra nessas cotas.
- **Sinal e alertas:** janela já renovada sai do sinal geral e dos alertas; leitura velha dentro da janela continua contando.
- **Limite:** conta sem janelas oficiais (plano gratuito) aparece como `failed`, porque o coletor não distingue esse caso de uma falha.
