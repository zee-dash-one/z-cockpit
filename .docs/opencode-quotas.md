---
id: cockpit.opencode-quotas
title: "OpenCode: quotas dos modelos grátis e do plano Go"
summary: "Pesquisa de 04/12/2026 sobre limites do OpenCode Zen e do plano Go: o verificado, o não confirmado, como o cockpit mede e decisões abertas. Leia ao mexer no coletor ou em faixas de quota do OpenCode."
kind: reference
tags: [opencode, quotas, pesquisa, agentes]
parent: cockpit
status: stable
updated: 2026-12-06
---

# OpenCode: quotas dos modelos grátis (Zen) e do plano Go

## Contexto

Pesquisa feita em 04/12/2026 (tarefa 34, `.todo/34-pesquisa-quotas-opencode.md`). Todas as datas de acesso são 04/12/2026, salvo indicação. Fontes de terceiros estão marcadas como tais.

**TL;DR:** o Zen não publica limite para os grátis; o Go tem janelas de 5 h (20%), semanal (50%) e mensal. O cockpit só mede o uso pelo banco local. Ver [verificado](#verificado), [não confirmado](#não-confirmado), [como mede](#como-o-cockpit-mede) e [decisões abertas](#decisões-abertas-para-o-hil).

## Verificado

1. **Modelos grátis do Zen (lista na página de preços da documentação).** Fonte: <https://opencode.ai/docs/zen> (acesso 04/12/2026, via leitura automatizada). Listados como "Free": `big-pickle`, `tinsel-alpha-free`, `tidepool-alpha-free`, `seaglass-alpha-free`, `iceman-free`, `deepseek-v4.1-flash-free`, `flint-40b-free`, `hy4-flash-free`, `mimo-v2.6-flash-free`, `nemotron-3.5-lightning-free`, `nemotron-3.5-super-vl-free`, `subq-savant-1.4-free`. `jev-1.13-free` aparece como grátis, mas é modelo de decisão, não de chat. Reconhecimento: a maioria termina em `-free`, mas `big-pickle` não. A lista muda com o tempo; a fonte é a página, não um endpoint.
2. **Zen não publica limite para os grátis.** Mesma fonte (acesso 04/12/2026): não há limite por minuto, dia, mês, tokens ou pedidos. Única exceção: o SubQ Savant 1.4 Free tem "its own daily request limit", sem valor.
3. **Restrição de cliente.** Mesma fonte (04/12/2026): "Free-tier chat models require OpenCode". Os grátis de chat só aceitam pedidos do próprio OpenCode. Implicação para o cockpit: só pode **medir** o uso pelo banco local; não pode chamar esses modelos.
4. **Ocultar grátis.** Mesma fonte: variável `OPENCODE_DISABLE_FREE_MODELS=1` oculta os modelos grátis.
5. **Plano Go: cota.** Fonte: <https://opencode.ai/docs/go.md> (acesso 04/12/2026). Texto: "The 5-hour limit is 20% of your monthly allowance."; "The weekly limit is 50% of your monthly allowance. It resets on Monday at 00:00 UTC."; "Your monthly allowance resets when a new paid period starts."; preço "$10/month". Limites mensais em dólares aparecem por modelo (ex.: decisão, "$10 on Go and $40 on Go Plus"). **Não há valor em dólares por janela de 5 h nem total da cota na página.**
6. **Go não tem modelos `-free`** na página (acesso 04/12/2026). Os modelos são pagos dentro da cota. Há a menção de que, ao atingir o limite, "you can continue using the free models", sem nomeá-los.
7. **Erro 429 de limite grátis.** Fonte: <https://manifest.build/errors/opencode-zen/429-freeusagelimiterror-60fcef/> (terceiro; página "Last verified Aug 18, 2026"; acesso 04/12/2026). Tipo `FreeUsageLimitError`, HTTP 429, mensagem "Rate limit exceeded. Please try again later.". Sem `retry-after` no exemplo; sem janela de reset; corpo com `"metadata": {}`. Diz que o gateway repassa o limite do provedor upstream, independente do saldo.
8. **Relato oficial de bloqueio.** Fonte: <https://github.com/anomalyco/opencode/issues/42074> (issue aberta em 12/08/2026; acesso 04/12/2026). Relato de 429 `FreeUsageLimitError` em `deepseek-v4-flash-free` por chamada direta à API. Sem resposta de mantenedor; fechada como duplicata pelo próprio autor. Nenhuma janela de bloqueio nem `retry-after` citados. Um usuário atribuiu o problema ao cabeçalho `User-Agent` (opinião não verificada no código). Autor disse, em 15/08, que os 429 ficaram "much less noticeable".
9. **Fontes de terceiros que não confirmam nada do acima.** Busca de 04/12/2026 retornou <https://teamorouter.com/blogs/opencode-free-usage-limit> e issues #42013, #36506, #27492, #32391, #34483, #7479, #36265; não foram lidas com detalhe. Um usuário relatou contagem regressiva de 17 h (não 5 h) em alguma janela; relato isolado, não verificado.

## Não confirmado

- **"100 pedidos/dia" no Zen grátis** (opencode.asia): fonte de terceiros, não confirmada. Não usar.
- **Duração da janela de bloqueio do 429 grátis** (horas, dia, reset): não publicada. O relato de 17 h é isolado.
- **Valor em dólares da janela de 5 h do Go**: a busca indicou "$12 de uso / 5 h, $30 semanal, $60 mensal" (fonte: snippet de busca, não página oficial). **Conflita** com a página `go.md`, que não dá valor em dólares para a janela. Não usar até confirmar.
- **`retry-after` no 429**: não há evidência oficial.
- **Endpoint `/models` como lista oficial de grátis**: não foi verificado.
- **Mudanças recentes de deprecação dos grátis**: não há data oficial; a lista da página de preços é a única referência, sem histórico.
- **Região**: `tinsel-alpha-free` só em algumas regiões (fonte: zen docs; sem detalhe).

## Como o cockpit mede

Implementado na tarefa 35 (`.todo/35`):

- **Fonte**: `~/.local/share/opencode/opencode.db` (v2.4.3), lido por `deploy/bin/opencode-usage.py` como `melchior`, dentro do retrato do host (`host-snapshot.sh`, com `OPENCODE_DB` explícito), nunca pelo `zcockpit`, que não tem ACL no banco. Abre com `mode=ro`, `query_only=ON`, recusa symlink. Nunca lê `account` nem `credential`.
- **Consulta fixa** (constante `QUERY`) só em `session_message` (`type='assistant'`), colunas via `json_extract`: `time_created`, `model.providerID`, `model.id`, `tokens.input/output/reasoning`, `cost`, `error.type`, `error.retryAfterMs`. Sem conteúdo, título, diretório nem ids de sessão.
- **Saída**: `/opt/data/z-cockpit/host/opencode-usage.json` (`v: 1`), janelas locais `daily` (00:00), `weekly` (segunda 00:00) e `monthly` (dia 1), cada uma com pedidos, tokens (entrada; saída = output + reasoning), grátis x pagos, `free_limit_hits` (`provider.free-limit`), `last_free_limit_at`, `retry_after_ms_max`, `cost_usd` e `top_models` (até 5; id fora de `^[A-Za-z0-9._:/-]{1,80}$` vira `outro`). Grátis = provedor `opencode`/`opencode-go` e id terminado em `-free` (`big-pickle` não é contado como grátis). Em erro, o script sai != 0 sem stdout e o retrato anterior envelhece.
- **Linhas no coletor** (`quotas.py`, fonte `opencode-usage`): `opencode:requests` e `opencode:tokens` em `daily|weekly|monthly`, `opencode:free_hits` em `daily`, todas com `lim = 999999999` ("sem teto"). Lido com sucesso, descarta as linhas `opencode:*` do `agent-control`; se falhar, mantém as dele. JSON fora do formato estrito vira `BadFormat`.
- **Faixa**: sem teto publicado, logo sem cor por percentual. Teto configurável pelo usuário fica em aberto (abaixo).

**Implicação da restrição (item 3):** o cockpit mede pelo banco local; não chama modelos grátis nem tenta reproduzir pedidos.

## Decisões abertas para o Hil

1. **Teto diário opcional do OpenCode**, como faixa definida pelo usuário (ex.: pedidos/dia). Sem valor padrão no código, já que não há limite publicado.
2. **API de uso/saldo por conta no console**: não encontrada na documentação consultada. Se existir, exigiria guardar token no cockpit; **não usar** sem decisão do Hil. Nada foi testado.
3. **Confirmar o valor da janela de 5 h do Go** no console antes de qualquer alerta baseado em dólares.
