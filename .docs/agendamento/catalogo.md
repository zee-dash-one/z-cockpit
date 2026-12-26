---
id: cockpit.agendamento.catalogo
title: "Catálogo de rotinas e scripts"
summary: "Consulta ao vivo por nome de rotina, script, projeto ou gatilho. Mostra caminho, chamadas, próximos passos e lacunas."
kind: reference
tags: [rotinas, scripts, catalogo, automacao]
parent: cockpit.agendamento
status: stable
updated: 2026-12-21
---

# Catálogo de rotinas e scripts

## Contexto

Use a consulta de conhecimento para descobrir qual script uma rotina dispara e seguir as chamadas registradas. A tela Rotinas (`#/rotinas`) mostra o resumo, a agenda configurada e os links para o catálogo de Scripts (`#/scripts`).

## Consultar

`GET /api/knowledge/automation?q=<termos>` segue as permissões de leitura do conhecimento. Sem `q`, lista o inventário inteiro. A busca combina termos do nome, caminho, descrição, projeto, gatilho, chamada e próximo passo. Exemplo: `package.json` encontra o script que esse arquivo dispara. A busca comum em `GET /api/knowledge/search?q=<termos>` encontra este documento quando o inventário ao vivo corresponde à consulta.

- `routines` traz nome, descrição, ação, alvo, projetos e os caminhos dos scripts da cadeia conhecida. Para ler a frequência vigente, abra a rotina ou consulte `GET /api/routines/{id}`.
- `scripts` traz nome, caminho, descrição, projeto, quem chama, o que chama, gatilhos e os próximos passos registrados. Caminho relativo parte do repositório do projeto. Caminho absoluto vem do alvo instalado ou da referência operacional no catálogo. A tela Scripts (`#/scripts`) mostra esses campos no detalhe e na busca.
- `gaps` sinaliza resumo ausente, alvo sem caminho na configuração do runner, descrição ou projeto ausente e chamadas internas sem documentação. A consulta inclui rotinas desligadas e scripts configurados sem rotina associada.

A configuração vigente fornece as rotinas e os alvos do runner. O catálogo fornece os metadados e as chamadas conhecidas. A leitura não abre nem executa scripts.

## Preparo Urbano

Pesquise `coleta-noticias`, `rotina_semanal.sh`, `rodar_coleta.sh` ou `Preparo Urbano`. A rotina `coleta-noticias` seleciona o alvo do runner, cujo script chama `rotina_semanal.sh`. A rotina semanal chama `rodar_coleta.sh` para coletar e, após sucesso, faz a poda. Abra `rodar_coleta.sh` no catálogo para consultar as chamadas da coleta e da triagem.
