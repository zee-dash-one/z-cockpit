# Orientações para agentes — z-cockpit

Este repositório é o cockpit pessoal de portfólio e operações do Hil. Leia este arquivo antes de mexer em qualquer coisa.

## Regra única

1. Faça o que o Hil pedir acima de tudo.
2. Documentação em português. Código e commits em inglês.
3. Este projeto **documenta e constrói** o cockpit. Ele não é autorização para alterar o host, o nginx ou outros projetos.
4. Trabalhar na `main`, sem branch por tarefa, salvo pedido explícito. Commits por escopo, com motivo, alteração e validação.
5. Nunca imprimir senha, token, chave ou conteúdo de `.env` em log, commit ou resposta.

## Ordem de leitura

[`README.md`](README.md) → este arquivo → [`.docs/README.md`](.docs/README.md) → documento do assunto.

## O que é o produto

Um cockpit com cinco visões (Hoje, Portfólio, Agentes, Infra & Quotas, Conhecimento) sobre uma base SQLite. As decisões de produto estão em [.docs/visoes.md](.docs/visoes.md); as técnicas, em [.docs/arquitetura.md](.docs/arquitetura.md).

## Limites de segurança (não negociáveis)

- O serviço escuta **somente** `127.0.0.1:9090`. Nada de `0.0.0.0`.
- Nenhum handler HTTP executa comando. Execução só pelo runner, a partir de `jobs` com `state=approved`.
- A allowlist de jobs é fechada: `run_agent`, `deploy`, `restart_service`, `backup`. Payload é fixado na criação, nunca digitado na UI; a UI só cria job escolhendo o id de um modelo fixo do servidor.
- Só `melchior` aprova jobs e revela segredos. MALICE e SIX só leem. O mecanismo de autenticação ainda está pendente.
- Sem segredo no banco. Só nomes e referências.
- Reiniciar container, servidor ou unidade exige o "sim" do Hil.

## Onde documentar

| O quê | Onde |
| --- | --- |
| Visão de produto e regras | `.docs/visoes.md` |
| Componentes e fluxo | `.docs/arquitetura.md` |
| Schema | `db/schema.sql` e `.docs/modelo-dados.md` |
| Contrato da API | `.docs/api.md` |
| Tarefas abertas | `.todo/README.md` |

Documento antigo não reabre decisão já substituída. Separe, no texto, o que foi **verificado**, a **decisão** e a **pendência**.
