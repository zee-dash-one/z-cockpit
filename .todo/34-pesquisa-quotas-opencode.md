# 34 — Pesquisa: quotas grátis do OpenCode (Zen, Go, modelos `-free`)

Onda 1. **Modelo: haiku (agente `researcher`).** Dependências: nenhuma. Paraleliza com tudo da onda 1.

## Regras desta tarefa

- Leia antes: `/data/git/z-one/z-cockpit/AGENTS.md`, `.docs/plano-ui-v2.md` (seções 2 e 5).
- Edite **só** `.docs/opencode-quotas.md` (crie). **Não commite.**
- Não envie dado do Hil (nome, e-mail, host, projeto) a serviço externo; buscas genéricas.
- **Não** leia as tabelas `account` e `credential` do `opencode.db`, nem o `~/.config/opencode/opencode.json` além das chaves de primeiro nível (podem conter chave de provedor). Nunca imprima token.
- Termine com: o que mudou, o que foi verificado (cada fato com fonte e data de acesso), o que falta; ou `ESCALAR: <motivo>`.

## Contexto (já verificado pelo planejador em 04/12/2026)

- OpenCode local v2.4.3; uso em `~/.local/share/opencode/opencode.db`, tabela `session_message`, `type='assistant'`, JSON `data` com `model.providerID`, `model.id`, `tokens.{input,output,reasoning,cache.read,cache.write}`, `cost`, `error.type` (`provider.free-limit` com `retryAfterMs`, `provider.quota`, `provider.auth`, `aborted`...).
- Modelos usados: `opencode/hy4-flash-free`, `opencode/deepseek-v4.1-flash-free`, `opencode-go/*-free`, `google/*` (pagos, `cost` > 0), `9router/*`.
- Pesquisa rápida: o Zen **não publica** limite para os grátis; estouro = HTTP 429 `FreeUsageLimitError` ("Free usage limit reached", sugere o OpenCode Go); lista de grátis muda. Fontes iniciais: <https://opencode.ai/docs/zen>, <https://opencode.ai/docs/en/go/>, <https://github.com/anomalyco/opencode/issues/42074>, <https://manifest.build/errors/opencode-zen/429-freeusagelimiterror-60fcef/>. "100 pedidos/dia" (opencode.asia) **não confirmado**.

## Perguntas a responder (cada uma com fonte primária e data)

1. Quais modelos grátis o Zen e o Go oferecem hoje e como reconhecê-los pelo id (sufixo `-free`? lista oficial? endpoint `/models`?).
2. Existe limite publicado (por minuto, dia, mês, tokens ou pedidos) para grátis no Zen? E no Go (plano pago: qual a cota)?
3. O 429 de limite traz `retry-after`/janela? Por quanto tempo costuma durar (relatos em issues oficiais)?
4. Existe API de uso/saldo por conta (console do Zen) consultável por token? Se existir, ela exigiria guardar token no cockpit (resposta esperada: **não usar** sem decisão do Hil; registrar só a possibilidade).
5. Restrição "grátis só aceita pedidos do próprio OpenCode": confirmar e anotar a implicação (o cockpit só pode **medir**, não chamar).
6. Mudanças recentes (deprecações de modelos grátis) que afetem a medição.

## Entrega: `.docs/opencode-quotas.md`

Seções: **Verificado** (fatos com link e data), **Não confirmado**, **Como o cockpit mede** (resumo do desenho da tarefa 35: retrato do host como `melchior`, consulta fixa só em `session_message`, `opencode-usage.json`, linhas `opencode:requests|tokens|free_hits`, "sem limite" por padrão), **Decisões abertas para o Hil** (teto diário opcional como faixa do usuário; uso de API de conta, se existir).

## Critérios de aceite

- [ ] Cada afirmação tem link e data de acesso, ou está em "Não confirmado"
- [ ] Nenhum token, e-mail ou valor de configuração do Hil no documento

## Testes

Não há código. Confira os links com `WebFetch` antes de citar.
