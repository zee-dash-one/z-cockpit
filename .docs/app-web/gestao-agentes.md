---
id: cockpit.web.gestao-agentes
title: "App web: gestão de agentes (desenho, aguardando aprovação)"
summary: "Desenho para adicionar e gerenciar agentes pela tela Agentes usando só tipos conhecidos no código. Ainda não construído."
kind: reference
tags: [web, app, agentes, desenho]
parent: cockpit.web
status: draft
updated: 2026-12-08
---

# App web: gestão de agentes (desenho)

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
- Modelo só nos tipos que aceitam (propostos: OpenCode, com reserva, e Grok Build).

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
