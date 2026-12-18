---
id: cockpit.conhecimento.graphify
title: Grafo local com Graphify
summary: "Como instalar, gerar, atualizar, consultar e remover o grafo local de código e documentação do z-cockpit."
kind: guide
tags: [conhecimento, docs, agentes]
parent: cockpit.conhecimento
status: stable
updated: 2026-12-18
---

# Grafo local com Graphify

## Contexto

O Graphify liga código, documentação e prompts versionados para ajudar a navegar pelo projeto e investigar o impacto de mudanças. O grafo é um artefato local gerado a partir de um commit. O [zk](ferramentas.md) continua sendo a entrada para buscar e ler o conhecimento do cockpit.

## Instalação

Na raiz do repositório, com Python 3.11.5 a 3.14 e `uv`:

```sh
export UV_CACHE_DIR="$PWD/graphify-out/uv-cache"
uv venv --python "$(command -v python3)" .venv-graphify
uv pip install --python .venv-graphify/bin/python -r tools/graphify/requirements.txt
.venv-graphify/bin/graphify install --project --platform agents
```

O pacote oficial é `graphifyy`. A última linha reproduz a skill compartilhada em `.agents/skills/graphify/`, que já vem versionada e é descoberta pelo Codex. A instalação usa o modo de projeto da [documentação oficial do Graphify](https://github.com/Graphify-Labs/graphify/blob/v8/README.md#install).

## Gerar, atualizar e consultar

```sh
.venv-graphify/bin/python tools/graphify/build.py
.venv-graphify/bin/graphify query "Onde os prompts de despacho são montados?" --seed server/api_prompts.py
.venv-graphify/bin/graphify explain "server/api_prompts.py"
.venv-graphify/bin/graphify section "Citar tarefa e documento"
```

Rode o primeiro comando novamente após atualizar a branch ou gravar um commit. Ele reconstrói `graphify-out/graph.json` a partir de `HEAD` e aplica o `.graphifyignore` da cópia de trabalho. Os caminhos no grafo são relativos ao repositório e o campo `built_at_commit` identifica o commit analisado. Use o script também quando a skill sugerir gerar ou atualizar o grafo.

Uma relação `EXTRACTED` aponta para evidência direta, como um link Markdown ou uma chamada identificada no código. Uma relação `INFERRED` registra uma resolução heurística, como atribuir uma leitura de propriedade a uma classe. Confira `source_file` e `source_location` antes de usar uma inferência para decidir o impacto de uma mudança.

## Cobertura

A extração é estrutural e local. Inclui Python, JavaScript, TypeScript, Svelte, shell, SQL, configurações JSON reconhecidas e Markdown, inclusive títulos e referências de `.docs/`. O repositório atualmente usa JavaScript e Svelte no frontend. A cobertura de TypeScript e de configuração JSON em diretório oculto é verificada com arquivos de teste.

A cópia temporária contém somente arquivos regulares do commit. O detector aplica `.gitignore`, `.graphifyignore` e seus filtros internos. Ficam fora ambientes virtuais, dependências vendorizadas, fontes, caches, builds, bancos, segredos, resultados de benchmark, índice gerado pelo zk e o próprio grafo.

HTML, texto livre, mídia, configuração de ambiente, unidades systemd e configuração nginx ficam fora deste fluxo. CSS e JSON genérico podem passar pela detecção sem produzir nós. Alguns testes JavaScript escritos só com código no topo do arquivo também ficam sem símbolos. A extração semântica por modelo não é executada.

## Remover

Apague `graphify-out/` para remover o grafo e o cache local. Para remover também a instalação da cópia de trabalho, rode `.venv-graphify/bin/graphify uninstall --project --platform agents` e apague `.venv-graphify/`. O comando de desinstalação remove a skill versionada da cópia de trabalho.
