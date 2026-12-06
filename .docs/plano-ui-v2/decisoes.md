---
id: cockpit.design.plano.decisoes
title: "Plano UI v2: decisões tomadas, decisões do Hil e pendências"
summary: "Treze decisões que o planejador tomou pelo Hil e por quê, as cinco que ainda exigiam o sim do Hil e as pendências fora das tarefas. Leia antes de reabrir uma decisão do plano."
kind: decision
tags: [design, decisoes, plano]
parent: cockpit.design.plano
status: stable
updated: 2026-12-06
---

# Plano UI v2: decisões tomadas, decisões do Hil e pendências

## Contexto

Fecho do plano: o que foi decidido em nome do Hil (componente único de status, rotas com abas, cartões por agente, atribuição antes do despacho, executores não commitam), o que realmente exigia o "sim" dele (despacho 3b, repositório z-vault, senha do cockpit) e as pendências de indexação. Reabra uma decisão só com motivo novo.

## 10. Decisões que tomei pelo Hil (e por quê)

1. **Um componente de status** (`lib/status-ui.js`) no lugar de chips de estado/idade, com "em dia" = "ok". Pedido explícito; evita 109 variações.
2. **Rotas de detalhe**: `#/portfolio/<slug>/<aba>`, `#/agentes/<aba>`, `#/agentes/agente/<agente>`, `#/conhecimento/<aba>`. Segue o desenho de `#/infra/<aba>/<item>`.
3. **Cartões por agente executável** (`claude, codex, gemini, opencode, agy`) na tela Agentes; identidades com token ficam na aba Acessos. É o que tem quota e execução.
4. **`assigned_to` aceita agente executável ou slug de agente ativo**, sem chave estrangeira: cobre quem executa e quem só lê o contexto.
5. **Atribuição (3a) antes do despacho (3b)**: entrega valor sem mexer em regra de segurança.
6. **Modelos de tarefa no cliente** (texto de tarefa é dado, não payload).
7. **Menu de ação em `<details>` nativo**: o zui não tem menu; `<details>` é acessível e sem dependência.
8. **CSS só nas tarefas 17 e 29**: as views da onda 2 usam classes existentes; o que faltar vai numa lista para a 29.
9. **OpenCode lido como `melchior` no retrato do host**, não pelo `zcockpit`: o banco tem tokens.
10. **OpenCode sem teto**: "sem limite" até haver limite publicado ou o Hil definir um.
11. **z-vault com AES-GCM + AAD**, chaves cifradas por scrypt da senha do Hil, Python e `cryptography` do sistema; fingerprint por HMAC. Fecha as pendências da fase 1 do próprio z-vault e corrige o risco de troca de cifrados do Fernet.
12. **Executores não commitam**; a orquestradora commita em série.
13. **Commits com o trailer do modelo real** (Opus 5.5 neste plano), não o que foi pedido por engano no prompt.

## 11. Decisões que realmente exigem o Hil

1. **Despacho (3b)**: "sim" para ampliar a regra de jobs da UI (id de tarefa + agente, prompt montado pelo servidor, `cwd` do projeto) e atualizar o `AGENTS.md`.
2. **Criar o repositório `zee-dash-one/z-vault`** no GitHub e escolher a senha do cofre.
3. **Senha do cockpit**: parar os timers do runner durante o stub; confirmar o retorno ao `local`.
4. (Opcional) Teto de uso diário do OpenCode como faixa do usuário.
5. Publicar e reiniciar ao fim de cada onda (`deploy/publish-web.sh`; `z-cockpit.service` só nas tarefas 30, 32, 35).

## 12. Pendências fora das tarefas

- Indexar os arquivos novos (`principios-ui.md`, `plano-ui-v2.md`, `.todo/16..38`) em `.docs/README.md`, `AGENTS.md` e `.todo/README.md` (donos: Hil/outro agente).
- Corrigir no z-vault o caminho `/data/git/z-one/zvault` → `z-vault` (tarefa 37).
