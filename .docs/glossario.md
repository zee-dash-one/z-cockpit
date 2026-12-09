---
id: cockpit.glossario
title: "Glossário do cockpit"
summary: "Termos oficiais usados nas regras dos agentes e na tela: concessão, proposta, ajuste pequeno, registro de mudança, PRD, nó, níveis. Leia quando um termo das regras for ambíguo."
kind: reference
tags: [glossario, termos, agentes]
parent: cockpit
status: stable
updated: 2026-12-06
---

# Glossário do cockpit

## Contexto

Termos usados nas regras dos agentes e na tela; quando um termo aparecer nas regras, o sentido é o deste arquivo. Doc pequeno: leia a tabela inteira ou só a linha que precisa. Para localizar um termo: `python3 zk find --q "concessão"`.

## Como ler só uma parte

```sh
python3 zk show cockpit.glossario --toc
python3 zk show cockpit.glossario#termos
```

## Termos

Termos usados nas regras dos agentes e na tela. Quando um termo aparecer nas regras, o sentido é o deste arquivo.

| Termo | Significado |
| --- | --- |
| **Cockpit** | o cérebro compartilhado: tarefas, decisões, memória dos projetos, saúde do servidor e agendamentos. |
| **Hil** | dono de tudo. Toda permissão é dele primeiro. |
| **hil / melchior** | a mesma pessoa em dois lugares: `hil` é o usuário humano no cockpit (login, sessão local, aprovação); `melchior` é o usuário do sistema operacional (dono dos repositórios). "Só o `melchior` aprova jobs" nas regras quer dizer: só o `hil`, com sessão local própria no cockpit. |
| **Agente** | um agente cadastrado, com token próprio e chave SSH própria. |
| **Concessão** | permissão dada pelo Hil a um agente. Pode ser por projeto, para todos os projetos ou para o servidor. Pode ser revogada. |
| **Ação** | o que a concessão libera: **criar**, **concluir** ou **editar** tarefas. |
| **Tarefa de servidor** | tarefa genérica do host (ex.: rotacionar backup, renovar certificado). Não pertence a um projeto. |
| **Tarefa de projeto** | tarefa dentro de um projeto. Fica no escopo dele. |
| **Proposta** | tarefa sugerida por um agente sem a ação de criar. Vira tarefa só depois da aprovação do Hil. |
| **Ajuste pequeno** | mudança que não mexe em segurança, dados, funcionamento de serviços nem acessos (ex.: CSS, texto, planos, testes). Não exige tarefa. |
| **Registro de mudança** | entrada na memória do projeto, feita depois de merge na `main`, push relevante, homologação ou produção. |
| **Resumo** | condensação dos registros mais antigos, feita pelo agente que concluiu a tarefa, quando o projeto passa de 30 registros completos. |
| **PRD** | documento de produto: um doc do `.docs/` com a tag `prd`. O histórico é o do git; o estado, o `status` do cabeçalho. |
| **`.docs/`** | documentação técnica versionada de cada repo, organizada em níveis; é a fonte da verdade do conhecimento (o cockpit só indexa). Não é PRD. Ver [conhecimento.md](conhecimento.md). |
| **Nó** | um arquivo de `.docs/` com front matter (`id`, `summary`, `parent`...). Começa por `## Contexto`. |
| **Níveis (L0–L4)** | `AGENTS.md` → `.docs/INDEX.md` → índice da área → nó → seção. Cada nível diz o que há abaixo e quando ler. |
| **Decisão (ADR)** | decisão técnica registrada, com projeto e data. |
| **Agendamento** | execução periódica, sempre pelo cockpit, executada pelo z-cron. |
| **Alerta** | aviso de falha de agendamento, mostrado no sininho do portal. |
| **Saúde do servidor** | estado dos serviços, containers, certificados, backups, quotas e bancos, lido pelos coletores. |
