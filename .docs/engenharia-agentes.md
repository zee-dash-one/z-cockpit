---
id: cockpit.engenharia
title: "Padrão de engenharia dos agentes"
summary: "Como planejar, programar, revisar e entregar por serviço. Inclui a instalação do padrão por agente e o piloto de adoção."
kind: decision
tags: [agentes, engenharia, git, testes, arquitetura]
parent: cockpit.cerebro
status: stable
updated: 2026-12-16
---

# Padrão de engenharia dos agentes

## Contexto

Esta é a referência comum para quem entrega software pelo cockpit. Vale para trabalho novo e para o trecho que uma correção exigir tocar.
O [despacho](prompts-despacho.md) aponta para este documento. Cada executor registra a mesma referência na configuração que realmente lê.
Consulte o [fluxo](#entrega), o [desenho do código](#arquitetura) e a [adoção](#adoção). A implantação por agente depende de execução e evidência.

## Entrega

1. Leia o pedido, a decisão vigente e o AGENTS.md do projeto. Descreva o resultado observável em uma frase. Identifique o serviço responsável, o caminho usado hoje pelo consumidor e a menor mudança que entrega esse resultado. Registre dúvidas apenas quando afetarem o comportamento ou a autorização.
2. Para defeitos, reproduza o erro com o menor caso possível. Para funcionalidades, escreva o primeiro exemplo de uso. Faça um teste falhar pelo motivo esperado, implemente o mínimo para passar e simplifique o código. Repita por comportamento. Use o teste de integração quando o risco estiver na comunicação entre serviços.
3. Prepare PRs pequenos por serviço. Cada PR deve entregar um comportamento verificável com os testes correspondentes. Mantenha juntos os arquivos necessários a esse comportamento. Separe mudanças independentes, formatação geral e migrações de outros serviços. Para contratos compartilhados, entregue primeiro a versão compatível do fornecedor, depois os consumidores e só então retire o contrato antigo.
4. Escolha explicitamente a branch, inclusive em worktrees. Use assunto curto em kebab-case, com `feature/` para funcionalidade, `fix/` ou `bug-fix/` para correção e `update/` para atualização. Outros tipos seguem o projeto. O prefixo `codex/` é proibido.
5. Confira o diff, permissões, dados antigos, falhas parciais e repetição da operação conforme o risco. Execute os testes do serviço e valide o fluxo normal. Na descrição do PR inclua tarefa, efeito esperado, como verificar, resultados, dependências, riscos e reversão quando aplicável. Registre o link do PR e o estado real da revisão no cockpit.
6. Onde a política vigente exige trabalho direto na main, preserve esse fluxo até a migração autorizada do projeto. Use um commit por mudança revisável e registre a exceção. Em fluxo de PR, a main recebe o trabalho pelo merge autorizado. A abertura do PR, o merge e a publicação têm estados distintos. A regra de engenharia preserva as permissões de cada ação.

Ao investigar erros, rastrear fluxos ou avaliar o impacto de uma mudança, consulte o grafo do repositório quando disponível. Comece pelo arquivo ou símbolo conhecido e confirme as conexões nas fontes. Para o z-cockpit, siga o [guia do Graphify](conhecimento/graphify.md).

## Arquitetura

- **Código semântico e Clean Code.** Use o vocabulário do domínio. Prefira `registrarLeituraAtiva` a `processarDados`. Explicite unidades, entradas, erros e invariantes. Remova duplicação de regras e mantenha uma razão clara para cada módulo mudar.
- **Clean Architecture.** A apresentação traduz a entrada, o caso de uso coordena a operação, o domínio aplica as regras e a infraestrutura trata armazenamento e integrações. Dependências apontam para as regras. Uma função pode cumprir um papel inteiro. Crie arquivos, camadas ou interfaces adicionais quando houver complexidade concreta para isolar.
- **Construtor por padrão.** Salvo pedido de outro padrão, receba no construtor de cada instância suas dependências obrigatórias e valide o estado inicial. Mantenha efeitos externos em operações explícitas. Para transformações sem estado, use funções puras. Exemplo em TypeScript, um serviço de leitura recebe o repositório e o relógio no construtor. A função que soma os intervalos ativos recebe somente intervalos.
- **Módulos profundos.** Ofereça poucas operações públicas que escondam detalhes relevantes. Se remover uma abstração só eliminar chamadas de repasse, simplifique. Se espalhar as mesmas decisões por vários consumidores, mantenha a regra centralizada. Introduza adaptadores para variações reais. Teste pelo contrato público, inclusive erros, e evite acoplar testes à ordem de métodos privados.
- **Em TypeScript.** Valide dados externos na entrada, modele estados incompatíveis com uniões discriminadas e aproveite a inferência local. Evite contornar erros de tipos com coerções.

As escolhas sobre branches, PRs e construtores são convenções do Hil. A orientação sobre interfaces, vocabulário e testes segue [Codebase Design](https://github.com/mattpocock/skills/blob/main/docs/engineering/codebase-design.md) e [as práticas de engenharia de Matt Pocock](https://github.com/mattpocock/skills).

## Adoção

1. **Instalação individual.** O executor identifica o usuário, ambiente e arquivo persistente efetivamente lido no modo do runner. Verifica precedência, preserva preferências e insere uma única vez o trecho abaixo. Se o arquivo for compartilhado, primeiro confirme o alcance e evite sobrescrever outro agente. Limite a edição às instruções próprias. Se faltar permissão ou persistência, registre o bloqueio.

   > Para tarefas de engenharia, leia cockpit.engenharia antes de planejar. No servidor execute `python3 /data/git/z-one/z-cockpit/zk show cockpit.engenharia` a partir de /data/git/z-one/z-cockpit. Respeite as permissões e o AGENTS.md do projeto.

2. **Verificação.** Em nova sessão pelo mesmo caminho de execução, peça o plano para corrigir contagem duplicada de leitura e expor o resultado em outro serviço. Confirme qual executor rodou, a referência carregada, a branch, a separação dos PRs, a compatibilidade e um teste de regressão. Uma resposta de um agente substituto valida apenas o substituto. Registre evidências sem expor credenciais. Para desfazer, retire apenas o trecho adicionado.
3. **Piloto.** Compare a entrega anterior de cada serviço com uma mudança real de porte semelhante. Registre tempo até revisão, pedidos de retrabalho, falhas após integração e quantos serviços cada PR toca. Use o mesmo período de observação. Se faltar histórico, registre a primeira medição como base. O número de linhas auxilia a revisão e não define aprovação.
4. **Expansão.** Apresente ao Hil os agentes validados, as exceções de main e os resultados do piloto. Migre as regras de cada projeto em mudanças pequenas após autorização. Evite refatorar código antigo em massa. Ao habilitar outro executor, crie sua tarefa de instalação e repita a verificação.
