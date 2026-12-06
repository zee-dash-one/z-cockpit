---
id: cockpit.zui.desenho
title: "zui: intenção, metas e restrições"
summary: "Por que o zui existe: intenção, metas, fora do escopo, antiobjetivos, restrições e abordagens consideradas. Leia antes de propor algo que mude o rumo do framework."
kind: guide
tags: [zui, design-system, intencao]
parent: cockpit.zui
status: stable
updated: 2026-12-06
---

# zui: intenção, metas e restrições

## Contexto

Desenho aprovado em 02/12/2026 do zui, o framework de interface genérico extraído do design system do cockpit (o cockpit é o primeiro cliente). Este nó traz o porquê: intenção, metas, o que fica fora, antiobjetivos e as abordagens avaliadas. Leia antes de propor mudança de rumo. As escolhas concretas estão em [decisoes.md](decisoes.md).

## Intenção

Transformar o design system do cockpit num framework **genérico**, que qualquer projeto web que gere HTML e CSS possa importar. O cockpit vira o primeiro cliente, não o dono. A identidade visual continua a mesma (terminal moderno, chanfros, lavanda, bordas de 1px em degradê, mono). O que muda é a organização:

- **Um componente por uso.** O que parece botão é botão; o que parece painel é painel; o que parece lista é lista. Acabam as variantes paralelas que fazem a mesma coisa com marcação própria.
- **Nomes semânticos.** A classe diz o que a coisa é (`z-panel__head`), não uma abreviação (`lcap`, `tn`, `crw`).
- **Espaçamento padronizado** por escala de tokens, sem valor solto.
- **Grid**, que hoje não existe.
- **Arquivos separados:** CSS, JS, componentes e documentação, em vez de um HTML de 320 KB.

## Metas

1. Importar com uma linha de CSS e, se quiser comportamento, uma de JS. Sem build no projeto que consome.
2. Mesma aparência da página Design system atual, nas quatro formas de canto, salvo as normalizações descritas aqui.
3. Todo componente documentado numa página viva que consome o próprio `dist/`.
4. Acessível (WCAG AA): contraste, foco visível, ARIA correto, teclado, movimento reduzido.
5. Trocar tema de forma dos cantos com um atributo no `<html>`, como hoje.

## Fora do escopo (agora)

- Tema claro.
- Web Components e wrappers por framework (Svelte, React).
- Publicação em npm e repositório próprio (vem quando houver o segundo projeto, regra do `.docs/componentes.md`).
- Migrar a SPA em Svelte (`web/src/`); ela adota o zui depois.
- Navegadores antigos.

## Antiobjetivos (falha mesmo que funcione)

- Exigir build, Node ou bundler de quem importa.
- Componente que não renderiza sem JS. O JS só melhora; sem ele o HTML continua legível e usável.
- Coisa específica do cockpit dentro do zui (cards do Hoje, lista de projetos, agentes). Isso fica no CSS do app, montado com peças do zui.
- Regressão visual não intencional.
- CSS do zui que só se vence com `!important`.

## Restrições

- Navegadores atuais (Chrome, Edge, Firefox, Safari recentes): `@layer`, `@property`, `:has()`, `clip-path`, nesting nativo.
- Zero dependência em runtime. O script de build do próprio zui é Node puro, sem pacote.
- Código, nomes de classe e comentários do zui em inglês (regra do `AGENTS.md`); documentação em português.
- Nenhum segredo, chamada de rede ou estado global além do que o componente precisa.

## Abordagens consideradas

| Abordagem | Troca | Decisão |
| --- | --- | --- |
| **A. CSS nativo + JS de melhoria progressiva** | Importa com `<link>` e `<script type="module">` em qualquer stack; reaproveita quase tudo. Exige seguir a marcação documentada. | **Escolhida pelo Hil.** |
| B. Web Components | Encapsula, mas o shadow DOM prende o CSS (tema e forma dos cantos por fora ficam difíceis) e obriga reescrever quase tudo. | Descartada. |
| C. Sass/PostCSS com build | Mixins, mas o CSS nativo já cobre variáveis, nesting e camadas; cria dependência de ferramenta para editar. | Descartada. |
