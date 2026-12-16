---
id: cockpit.cerebro
title: "Cérebro de tarefas e decisões"
summary: "Registro central de tarefas, decisões, permissões de agentes, memória de mudanças e acesso aos projetos. Leia antes de mexer em tarefas, concessões de agente ou na regra do AGENTS.md dos projetos."
kind: decision
tags: [cerebro, tarefas, agentes, permissoes, decisoes]
parent: cockpit
status: stable
updated: 2026-12-16
---

# Cérebro de tarefas e decisões

## Contexto

O z-cockpit vira o registro central de tarefas dos projetos e o cérebro compartilhado dos agentes. Antes de implementar algo diretamente numa pasta de projeto, o agente consulta o cockpit.

Decisões tomadas pelo Hil em 01/12/2026. Itens marcados **pendente** ainda não têm desenho fechado.

**TL;DR:** o cockpit é a fonte única de tarefas; agentes consultam antes de editar e só escrevem com concessão do Hil. Detalhe: [princípios](#princípios), [permissões](#permissões-de-escrita), [fluxo](#fluxo-de-escrita), [migração dos `.todo/`](#migração-dos-todo-existentes), [memória de mudanças](#memória-de-mudanças-por-projeto), [acesso](#acesso-dos-agentes-aos-projetos), [regra dos projetos](#regra-que-vai-no-agentsmd-de-cada-projeto).

## Princípios

Para desenvolvimento e revisão, consulte o [padrão de engenharia dos agentes](engenharia-agentes.md).

- **O cockpit manda.** A fonte das tarefas é o banco. Não existe outra fonte.
- **Consultar antes de implementar.** Cada `AGENTS.md` de projeto manda o agente consultar o cockpit antes de editar a pasta. É instrução obrigatória, não sugestão.
- **Quem escreve é o Hil.** Agentes escrevem só com permissão concedida, e a permissão pode ser por projeto ou para todos os projetos.

## O que o cérebro guarda

| Parte | Conteúdo | Quem escreve |
| --- | --- | --- |
| Tarefas | título, projeto, status, prioridade, dependências, checklist | Hil; agente com permissão |
| Decisões / ADRs | decisão, contexto, projeto, data, substituída por | Hil; agente com permissão |

| Saúde do servidor | estado dos serviços, containers, certificados, backups, quotas e bancos dos projetos | coletores do cockpit (o Hil não edita) |

Decisão de 01/12/2026: a saúde do próprio servidor **entra** no cérebro. O cockpit é o cérebro do servidor e dos projetos, então os agentes consultam o estado do host antes de agir sobre ele. Os `.docs/` dos repos continuam auxiliares e não entram.

## Consulta pelo agente

- API de leitura com **token próprio por agente**, revogável. O token fica fora do repo.
- Endpoints de leitura: listar tarefas por projeto e status, ler uma tarefa, ler decisões do projeto.
- Sem token, nada é lido. Os tokens entram no mesmo mecanismo de autenticação ainda pendente (ver [seguranca.md](seguranca.md)).

## Permissões de escrita

Dois níveis, ambos existem:

1. **Agente por projeto**: pode criar e alterar tarefas só de um projeto.
2. **Agente para todos os projetos**: pode criar e alterar tarefas em qualquer projeto.

Concessão e revogação são feitas pela tela. Qualquer escrita de agente sem concessão é recusada.

**Regra geral (decidida pelo Hil em 01/12/2026):** todas as permissões são do Hil, primeiro. Agentes só recebem concessão e podem perder a concessão, a qualquer momento, por decisão do Hil.

**Ações separadas.** Cada concessão diz quais ações libera: **criar**, **concluir** e **editar**. Um agente pode, por exemplo, concluir tarefas sem poder criar outras.

**Padrão:** agente nasce **sem** permissão de criar. Você pode conceder depois, por projeto ou para todos.

**No banco (`agent_grants`):** `scope` = `projetos` (com `project_id` de um projeto, ou vazio para todos) ou `servidor`; `actions` = lista JSON com `criar`, `concluir` e `editar`. Conceder para todos os projetos não dá acesso ao servidor. O agente consulta as próprias ações em `GET /api/agent/context`.

## Fluxo de escrita

- Escrita do Hil: vale na hora.
- Escrita de agente com permissão: entra como **proposta** e só vira tarefa depois da aprovação do Hil. Usa o mesmo fluxo de aprovação de jobs.

**Criar tarefa (corrige a decisão anterior de 01/12/2026):** agente sem a ação de criar só gera **proposta**. Agente com a ação de criar pode criar a tarefa **automaticamente**, sem aprovação prévia. Concluir e editar seguem a concessão.

## Migração dos `.todo/` existentes

Antes de importar, o padrão é fixado e a base é limpa.

- **Tabula rasa:** só entra arquivo criado nos **últimos 4 dias**, em qualquer projeto. Tudo o mais fica de fora. A data de criação é o primeiro commit do arquivo no git (sem git, a mtime).
- **Projeto devotio:** fora da importação. O Hil ignora as pendências antigas dele.
- **Arquivos sem linha de status:** o importador propõe o status de cada um, lendo o arquivo, e o Hil confirma a lista antes de gravar.
- **Arquivos que não são tarefa** (ex.: `34-policy-anterior.hujson`, uma política): saem do `.todo/` e não entram no banco.
- **Registros de execução** (ex.: `execucoes-*.md` do z-server-01, logs de dias de trabalho): ficam como histórico, não como tarefa aberta.

- **Padrão:** cada tarefa tem id, projeto, título, status, prioridade, dependências e checklist, no banco.
- **Status:** `proposta`, `aberta`, `em andamento`, `feita`, `descartada`.
- **Feitas:** entram como `feita`, fora da lista ativa, como histórico.
- **Obsoletas:** são **apagadas** do banco e dos arquivos `.todo/` dos projetos, em commit no repo de cada um. Recuperáveis só pelo histórico do git. Antes de apagar, o Hil confirma a lista.
- **Normalização:** os formatos atuais (linha `Status:`, checklist `- [ ]`, sequência com dependências) viram o padrão acima. O importador não copia formato antigo.
- **Fim dos arquivos:** depois da importação, cada projeto troca o `.todo/` por um link para a tela de tarefas do projeto. Esse passo muda o repo do projeto, então é feito projeto a projeto, cada um com commit e aprovação do Hil.

Projetos com `.todo/` hoje: devotio, dev-tycoon-life, rastreio-gado, z-bots, z-cockpit, z-lab e z-server-01.

## Regra nos projetos

Cada `AGENTS.md` de projeto ganha a regra:

> Antes de editar qualquer arquivo deste projeto, consulte as tarefas e decisões no z-cockpit. Se a tarefa não existir, proponha uma. Não implemente sem tarefa aprovada.

**Ajuste pequeno (decidido em 01/12/2026):** não exige tarefa. Ajuste pequeno é o que **não** mexe em segurança, dados, funcionamento de serviços nem acessos. Exemplos: CSS, texto, arquivos de plano, testes, documentação auxiliar.

## Relação com outros documentos

- Decisões técnicas do próprio cockpit continuam em [arquitetura.md](arquitetura.md) e [modelo-dados.md](modelo-dados.md).
- O modelo de dados ganha as tabelas de agentes, concessões, tarefas e eventos de tarefa.
- Tipos de tarefa (simples, complexa com subtarefas em sequência, recorrente ligada a uma rotina): [cerebro-tipos-de-tarefa.md](cerebro-tipos-de-tarefa.md).
- Prompts de despacho (o texto que o agente recebe com a tarefa, editável; a aba Prompts de Tarefas lista os de todos os projetos): [prompts-despacho.md](prompts-despacho.md).

## Memória de mudanças por projeto

Cada projeto guarda o que mudou nele, para que o próximo agente saiba o que já foi feito antes de editar.

Decisões de 01/12/2026:

- **Gatilho:** regra no `AGENTS.md` de cada projeto. Depois de merge na `main`, push relevante, ou publicação em homol ou prod, o agente registra a mudança no cockpit.
- **Formato:** campos fixos: data, ambiente (`repo`, `homol`, `prod`), tipo (`merge`, `push`, `deploy`, `outro`), referência (commit ou tag), o que mudou, por quê, arquivos principais, como foi verificado, e o que ficou pendente. Quem registrou também fica salvo.
- **Resumo rolante:** quando um projeto passa de 30 registros completos, o **agente que concluiu a tarefa** que causou a mudança gera o resumo dos mais antigos. Os recentes continuam completos. O resumo guarda o período e a quantidade de registros cobertos.
- **Onde fica:** só no cockpit, na tabela `project_changes` e na `project_memory_summaries`. Nada vai para os repos, porque o repo `z-cockpit` é público e os projetos podem não ser.

Limite de **30 registros completos** confirmado pelo Hil.

A API de leitura dessa memória faz parte da mesma API de consulta do agente (token por agente).

## Acesso dos agentes aos projetos

Cada projeto guarda onde está e como acessar o repositório. A chave pertence ao agente, não ao projeto.

Decisões de 01/12/2026:

- **Projeto (`project_access`):** caminho local no servidor, URL do `origin` (vazio quando não há remote), branch de referência (`default_branch`, padrão `main`, não a branch atual) e se é git. Projetos sem remote ou que não são git são registrados assim.
- **Chave (`agents.ssh_key_ref`):** uma chave por agente. As chaves já existem em `~/.ssh` (`claude`, `codex`, `gemini`, `opencode`, `malice`). A permissão de uso em cada projeto vem da concessão do agente.
- **Banco:** guarda só o **nome** da chave. O material continua no `ssh-agent` do usuário. Quando o cofre existir (fase 2), o nome passa a apontar para o segredo lá.
- **Uso:** o agente roda no usuário que já tem a chave carregada. A API entrega caminho, remote e nome da chave. Nunca o material.


## Documentos de produto

- **PRD e especificações** são docs do `.docs/` de cada projeto, com a tag `prd` no cabeçalho (fonte única, decisão de 09/12/2026). O histórico é o do git; o estado é o `status` do cabeçalho. A tabela `project_docs` foi descartada.
- Ler e editar na tela Conhecimento; a tela PRDs lista os PRDs de cada projeto e o contexto do agente traz `prds`.

## Regra que vai no AGENTS.md de cada projeto

Texto proposto, para aprovação antes de qualquer commit em cada repo:

> ## Cérebro (z-cockpit)
>
> Antes de editar qualquer arquivo deste projeto:
>
> 1. Consulte o z-cockpit: tarefas abertas, decisões e o PRD vigente deste projeto.
> 2. Confira a sua concessão para este projeto: se pode criar, concluir ou editar tarefas.
> 3. Se a mudança mexe em segurança, dados, funcionamento de serviços ou acessos, precisa de tarefa. Se tem a ação de criar, crie a tarefa; se não tem, proponha.
> 4. Ajuste pequeno (estilo, texto, planos, testes, documentação auxiliar) não precisa de tarefa.
> 5. Depois de uma mudança relevante (merge na main, push, homologação ou produção), registre no z-cockpit. Se o projeto passar de 30 registros completos, resuma os mais antigos.
>
> Sem consulta ao z-cockpit, não edite.

## Escopo das tarefas

- **Tarefa de servidor:** genérica do host, sem projeto. Ex.: rotacionar backup, renovar certificado.
- **Tarefa de projeto:** dentro do escopo de um projeto. Só aparece no contexto daquele projeto.

A separação serve para organizar e para mostrar onde o trabalho está acontecendo. Termos definidos em [glossario.md](glossario.md).
