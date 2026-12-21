---
id: cockpit.web.gestao-agentes
title: "App web: gestão de agentes (tipos, modelo e esforço)"
summary: "Adicionar e gerenciar agentes pela tela Agentes: tipos fechados no código, modelo e esforço configuráveis. Leia ao mexer em executors ou agent_wrapper."
kind: reference
tags: [web, app, agentes, executores]
parent: cockpit.web
status: stable
updated: 2026-12-21
---

# App web: gestão de agentes

## Contexto

O Hil adiciona e gerencia agentes pela tela **Agentes**, sem pedir mudança de código a cada um.

## Caminhos considerados

| Caminho | Ganho e custo |
|---|---|
| Tipos conhecidos (**escolhido pelo Hil em 08/12/2026**) | Seguro: a tela nunca define comando. Programa novo exige código. |
| Comando livre pela tela | Flexível, mas quem entrar no cockpit roda qualquer coisa no servidor. |
| Só identidade e acesso | Simples, mas não cria agente que executa. |

## Como funciona

- **Tipo** fica no código: OpenCode, Claude, Codex, Gemini, Antigravity, Grok Build, MALICE. Ele define o comando.
- **Agente** é um cadastro: nome, identificador, tipo, modelo (opcional), ligado ou desligado, ordem.
- Os sete agentes de hoje entram no cadastro sozinhos, com os mesmos identificadores: o histórico continua.
- Na tela: **Adicionar agente** (tipo, nome, modelo) e, em cada cartão, editar, desligar e religar.
- Exemplo: "Grok Opus" é o tipo Grok Build com o modelo `claude-opus-5-5-high`.
- O cadastro alimenta o painel, a janela "Pedir a um agente", a atribuição de tarefa e a execução.
- Modelo e esforço são configuráveis em todos os tipos que aceitam (aprovado pelo Hil em 08/12/2026). Vazio = como era.

## Modelo e esforço por tipo

| Tipo | Modelo vai como | Esforço aceito |
|---|---|---|
| OpenCode | `-m provedor/modelo#esforço`; vários separados por vírgula = reservas | low, medium, high |
| Grok Build | `-m` | low, medium, high, xhigh |
| MALICE | `-m` | none, minimal, low, medium, high, xhigh, max, ultra |
| Claude | `--model` | low, medium, high, xhigh, max |
| Antigravity | `--model` | low, medium, high, xhigh, max |
| Codex | `-m` | low, medium, high, xhigh (`-c model_reasoning_effort=`) |
| Gemini | `-m` | não tem |

- Nos modelos gratuitos do OpenCode (testado em 08/12/2026): DeepSeek aceita low e high; Hy4, só high. O esforço vai só
  para o primeiro modelo; a reserva roda no padrão. Se o primeiro recusar o esforço, a reserva assume.
- OpenCode sem modelo usa DeepSeek com reserva Hy4. Com modelo preenchido, usa só os que você escrever.
- Claude, Codex, Gemini e Antigravity sem modelo nem esforço seguem pelo `agent-fallback.sh`. Com um deles
  preenchido, o programa roda direto, com a mesma checagem de cota, **sem trocar para outro agente**.
- MALICE sem nível gravado usa esforço `low`, `medium` e `high` em júnior, padrão e sênior. O modelo continua o
  do perfil do Hermes, salvo se o cadastro mandar outro. O comando leva `--reasoning <esforço>`.
- Pendência conhecida: pelo script, o `claude` não está no PATH do executor (sai 127) e o pedido cai no `agy`.

## Regras

- Só o Hil, com sessão local, adiciona ou altera.
- Desligar tira das listas e recusa execução. Não há apagar: o histórico fica.
- Agente novo só executa quando o Hil pede. Rotina e permissão automática seguem com os cinco atuais.
- O modelo é validado e vai como argumento separado, sem shell.
- Token para gravar tarefas continua sendo um passo à parte, em **Acessos**.

## Fora

Comando livre, instalar programas pela tela, medição de quota de agentes novos.

## Para publicar

Um reinício do `z-cockpit.service`, com autorização na hora.
