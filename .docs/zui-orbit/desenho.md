---
id: cockpit.zui.orbit.desenho
title: "z-orbit: intenção, metas e abordagens"
summary: "Intenção, metas, fora do escopo, antimetas, restrições do zui e abordagens do z-orbit (painel central do Hoje). Leia antes de mudar o que o componente se propõe a fazer."
kind: guide
tags: [zui, orbit, intencao]
parent: cockpit.zui.orbit
status: stable
updated: 2026-12-06
---

# z-orbit: intenção, metas e abordagens

## Contexto

O z-orbit é o painel central do Hoje: um círculo com o item em foco e o estado de projetos e infra em volta, mais uma lista de itens em chevron. Aprovado pelo Hil em 03/12/2026. Este nó traz o porquê (intenção, metas, antimetas, abordagens). A anatomia está em [anatomia.md](anatomia.md).

## Intenção

O z-orbit é o painel central do Hoje no z-cockpit. Ele tem duas metades ligadas por conectores:

- um **círculo** que mostra o item em foco e, em volta dele, o estado de todos os projetos e da infra;
- uma **lista de itens** em forma de chevron.

Ele nasce para o caso do Hil (o server dele, com todos os dados), mas é um componente do zui. Outros dashboards podem usá-lo no **modo básico**: itens, um selecionado, detalhes no círculo e barras só decorativas.

Referências visuais (imagens enviadas na conversa de 02–03/12/2026): "Detalhe_Circulos_Lista", "detalhes dos conectores" e o detalhe do círculo numerado de 1 a 10.

## Metas

1. Desenhar os três anéis, as barras, o miolo e os conectores conforme as regras abaixo.
2. Ler os dados de um JSON (arquivo ou URL) e se atualizar.
3. Animar devagar cada mudança: um projeto que vai de 50% a 100% faz a barra crescer, e as outras se reacomodam.
4. Funcionar com dados parciais. O que falta vira decoração, nunca dado inventado.

## Fora do escopo

- Layout para celular (decisão do Hil: outra abordagem, depois). Abaixo de uma largura mínima o componente simplesmente não se desenha lado a lado; ver "Largura mínima".
- Coletar os dados: CPU, partições e afins vêm dos coletores (tarefa 02) e da API do cockpit. O z-orbit só lê o JSON.
- Mudar prioridade, ativar ou executar algo ao selecionar. Selecionar só troca o foco (regra de `.docs/visoes.md`).

## Antimetas

- **Barras que pulam a cada atualização.** Toda posição "aleatória" vem de uma semente estável.
- **Decoração apresentada como dado.** As barras decorativas ficam fora da árvore de acessibilidade, e o leitor de tela nunca as lê como valores.
- **Imagem inventada.** Sem captura, o miolo usa só tipografia (`.docs/visoes.md`).
- **Animação contínua.** O componente só anima quando o dado muda; parado, não consome CPU.

## Restrições (do zui)

- Zero dependências.
- CSS em `@layer zui.components`, com nomes `z-orbit…`.
- Cores, espaços e tempos só por tokens; o lint precisa ficar vazio.
- Estado por ARIA ou atributo, nunca por classe.
- JS em módulo `data-z="orbit"`, com `init`/`destroy`.
- Testes com `node --test` e o DOM falso.
- Seção nas docs (`packages/zui/docs/index.html`).
- Docs em português; código em inglês.
- Sem JS: o miolo e a lista aparecem e funcionam (a lista é HTML com links ou botões); só faltam anéis e conectores.

## Abordagens consideradas

| | Como | Troca |
| --- | --- | --- |
| **A (escolhida)** | Anéis, barras e conectores num `<svg>` montado por JS a partir dos dados; miolo e lista em HTML com os componentes do zui | Arcos precisos com pontas, brilho e espessura por anel; tokens e tema funcionam; texto continua texto. Custa um módulo JS de geometria |
| B | Anéis com `conic-gradient` e SVG só para os conectores | Menos JS, mas sem pontas arredondadas, sem brilho por barra e sem animação boa; ainda precisa de JS para calcular |
| C | Canvas | Texto e acessibilidade ruins, sem tokens, borrado sem cuidado manual |

O Hil escolheu A e pediu que ela leia JSON e anime as mudanças.
