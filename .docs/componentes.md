---
id: cockpit.design.modularizacao
title: "Modularização e reuso de componentes"
summary: "Como o cockpit reaproveita padrão, não estado: princípios, componentes do ecossistema, caso zvault, contrato mínimo e quando extrair. Leia ao criar ou extrair um componente reutilizável."
kind: guide
tags: [design, componentes, modularizacao, zvault]
parent: cockpit.design
status: stable
updated: 2026-12-06
---

# Modularização e reuso

## Contexto

O cockpit é o primeiro consumidor de componentes que servem ao resto do ecossistema. A regra é **reaproveitar padrão, não estado**.

Cinco princípios, a lista de componentes do ecossistema (`zvault`, `znotify`, `agentquota`, `sqlitehealth`, `httpcheck`), o caso `zvault`, o contrato mínimo e quando extrair. Leia ao criar um componente reutilizável ou decidir se ele sai do cockpit. Estado dos componentes é o da época da escrita (o `zvault` aparece como "a construir"): confira o cofre em [cofre.md](cofre.md).

## Princípios

1. **Fronteira de explosão.** Componente que guarda segredo não compartilha chave, banco, processo nem token com outro.
2. **Pacote antes de repositório.** Primeiro um pacote com interface limpa e testes; vira repositório quando aparece o segundo consumidor.
3. **Contrato estável.** API pequena, CLI, testes, falha fechada, auditoria e nenhum segredo em log.
4. **Sem import cruzado.** Componente não importa código do cockpit; o cockpit importa o componente.
5. **Extração sem reescrita.** Se o pacote já não importa nada do hospedeiro, mover para outro repositório é `git mv`.

## Componentes

| Componente | Estado | Consumidores | Extrai para |
| --- | --- | --- | --- |
| `zvault` | a construir | cockpit, `z-cron`, agentes | `z-vault` |
| `znotify` (notificações) | existe em `opencode-notify-api` | portal, agente, cockpit | `z-notify` |
| `agentquota` (cota + rate limit) | existe em `agent-control.sh` / `rate-limiter.sh` | cron, cockpit | `z-agentquota` |
| `sqlitehealth` (métricas de banco) | a construir | cockpit, qualquer projeto | embutido no cockpit no início |
| `httpcheck` | a construir | cockpit, uptime | embutido no cockpit no início |

## O caso `zvault`

O cofre de login do CUBU (`core/anima/src/anima/keys`) já provou o padrão: Fernet com segredo fora do banco, falha fechada, token derivado, listagem só de metadados, auditoria sem valor. O `zvault` nasce com esse desenho, mas:

- escopo por **projeto + ambiente**, não por usuário;
- banco, chave e processo **próprios**;
- consumidor é **processo local** (broker), não IP de cérebro;
- sem limite de 50 itens nem 512 caracteres.

O que se copia é o desenho e os testes de garantia. O que não se copia é a tabela, a chave e a allowlist.

## Contrato mínimo de um componente

- Uma API Python (ou CLI) com poucas funções e erros nomeados.
- Testes que provam as garantias de segurança, não só o caminho feliz.
- Estado em caminho próprio (`/opt/data/<componente>/`), nunca no banco do hospedeiro.
- Configuração por variável de ambiente ou credencial do systemd; nunca em arquivo versionado.
- Falha fechada: sem configuração, recusa em vez de operar inseguro.
- Auditoria de acesso e de mudança.

## Quando extrair

Extraia quando **dois** consumidores reais precisarem do componente, ou quando o deploy do hospedeiro ficar acoplado ao do componente. Antes disso, pacote dentro do repositório atual é mais barato de manter.

## Próximos candidatos

- `zvault` (primeiro, porque segurança pede isolamento desde o início).
- `sqlitehealth`: hoje é regra do cockpit; se outro projeto quiser medir banco, vira pacote.
- `httpcheck` com histerese de 3 falhas: serve uptime e cockpit.
- `znotify`: o `notifications.db` já é usado por mais de um serviço; falta um cliente único.
