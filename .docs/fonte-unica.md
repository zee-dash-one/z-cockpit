---
id: cockpit.fonte-unica
title: "Regra: uma única fonte de verdade para cada dado"
summary: "Todo dado do cockpit, principalmente o externo, tem uma só fonte; o resto lê dela. Fontes definidas e cópias a eliminar. Leia antes de criar lista, constante ou tabela nova."
kind: decision
tags: [regra, fonte-unica, agentes, limites, prds, docs, saude]
parent: cockpit
status: stable
updated: 2026-12-09
---

# Regra: uma única fonte de verdade para cada dado

## Contexto

Decisão do Hil em 09/12/2026. Qualquer dado ou informação do cockpit, **principalmente a que vem de fora** (agentes, limites de uso, docs de conhecimento, PRDs, saúde e status do servidor), tem **uma única fonte**. Todo o resto (API, telas, testes, rotinas, prompts) lê dessa fonte; ninguém copia o valor para uma lista, constante ou texto próprio. Leia antes de criar lista fixa, constante, tabela ou tela que mostre um dado que já existe em outro lugar.

## A regra

1. **Um dado, um dono.** Antes de guardar ou mostrar um dado, descubra onde ele já nasce. Se existe, leia dali. Se não existe, crie a fonte uma vez e registre aqui.
2. **O dono é quem mede ou decide**, não quem exibe: o limite de um agente é o que o agente ou o provedor informa; a lista de agentes é o cadastro de executores; o texto de um doc é o arquivo em `.docs/`.
3. **Cópia só como cache descartável**, com a fonte nomeada ao lado e sem poder divergir: se a fonte muda, a cópia muda sozinha ou some.
4. **Nunca inventar valor.** Sem fonte não há número: a tela mostra "sem medição", não zero nem um teto chutado.
5. **Teste cobra a regra:** um teste lê a fonte e confere que nenhuma tela ou rota repete a lista à mão.

## Fontes definidas

| Dado | Fonte única | Quem lê |
| --- | --- | --- |
| Lista de agentes e tipos | cadastro de executores (`server/executors.py`: tipos; tabela `executors`: agentes ligados) | rotas e telas, pelo `GET /api/executors` |
| Limite e uso de cada agente | tabela `quotas` (um coletor por provedor, um limite por provedor) | Quotas, Agentes, ícone de agentes, alertas |
| Faixas de aviso e perigo | `settings/thresholds` (do usuário) | todas as telas |
| Docs de conhecimento dos projetos e PRDs | arquivos `.docs/` de cada repositório, indexados pelo `zk` (PRD = doc com a tag `prd`) | tela Conhecimento, tela PRDs, contexto dos agentes, busca |
| Saúde e status do servidor | coletores gravando no banco do cockpit | Hoje, Infra, alertas |

## Estado do levantamento (09/12/2026)

**Resolvido (código e testes prontos; falta instalar a API e publicar a tela, com o "sim" do Hil):**
- **Lista de agentes:** só `server/executors.py` (`TYPES`) a escreve, com os campos `on_request`, `direct`, `provider`, `quota_prefixes` e `ask_first`. `jobs_core`, rotinas, alertas e o wrapper derivam dali; as telas leem o cadastro por `GET /api/executors` (listas vazias até a resposta, sem lista de fábrica). Testes: `tests/blue/test_single_source_agents_blue.py` e `web/app/test/single-source.test.js` (barram qualquer lista escrita à mão).
- **Limite da MALICE:** ela usa as contas OpenRouter do 9router. A fonte é `quotas` (`openrouter-<conta>:requests`, limite do cadastro `quota_contas`); o cadastro de agentes diz que esses prefixos são dela. O "0 de 2000" fixo saiu da tela de Quotas: sem dado aparece "sem medição".
- **Estado do 9router:** vem do coletor `ninerouter`, não de uma palavra fixa.
- **Coletor `ninerouter`:** exportador instalado no host e timer ligado em 09/12/2026 (ver `deploy/README.md`).

**Resolvido: PRDs.** Havia dois caminhos (a tabela `project_docs`, com 0 linhas, e os `.docs/prd*.md`). Fonte única: o `.docs/` do projeto. Um PRD é um doc com a tag `prd` no cabeçalho (`server/api_prds.py`; `GET /api/projects/{slug}/prds`); a tela PRDs, o Portfólio e o campo `prds` do contexto do agente leem dali. A tabela e as rotas de versão foram removidas (a tabela sai sozinha na migração se estiver vazia; com dado, fica).

**Ainda não levantado:** saúde e status do servidor (se algum dado chega à tela por dois caminhos) e a régua de aviso/perigo.

**Teto padrão do OpenRouter:** `DEFAULT_LIMITS` (1000 por conta) em `server/collectors/ninerouter.py` é o valor que o Hil cadastrou para contas fora de `quota_contas`; fica como o único lugar dele.
