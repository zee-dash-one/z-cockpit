# z-orbit — herói do Hoje (desenho)

Estado: **aprovado pelo Hil em 03/12/2026**. Plano em [`.todo/12-zui-orbit.md`](../.todo/12-zui-orbit.md).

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

## Anatomia

Numeração do detalhe do círculo.

```
 ┌─ z-orbit ─────────────────────────────────────────────────────────┐
 │        (10) anel externo: infra                                    │
 │      (8) meio-esquerda: ativos   (9) meio-direita: inativos        │
 │           ┌────── (7) miolo ──────┐                                │
 │           │ (1) PROJETO (FOCO)    │       Projetos ativos (3/3)  UZStore
 │           │ (2) UZStore           │  ╱─────────────────────────────── (conector 1)
 │           │ (3) ● Estágio: …      │(6)──┐ ┌[UZStore      op|prog]┐  (conector 2, ativo)
 │           │ (4) Operacional ▮▮▮ % │  ╲  └─┤                       │
 │           │     Progresso   ▮▮▯ % │   ╲   [z-cockpit    op|prog]   (conector inativo)
 │           │ (5) [→ próxima ação]  │    ╲  [Homelab      op|prog]   (conector inativo)
 │           └───────────────────────┘                                │
 └────────────────────────────────────────────────────────────────────┘
```

### Miolo (7)

- Círculo de borda fina na cor inativa (`--z-line`).
- **Imagem de fundo** opcional, cortada no círculo, com uma camada de filtro por cima (gradiente escuro e leve desfoque) para dar leitura ao texto. Sem imagem: fundo liso.
- **Conteúdo, de cima para baixo:**
  - (1) título do círculo ("Projeto (foco)");
  - (2) título do item selecionado;
  - (3) linha de estado: um ponto, um rótulo e um valor ("● Estágio: Em movimento");
  - (4) até 3 grupos, cada um com rótulo, barra segmentada (o `z-meter` atual) e valor em `%` ou `x/y`;
  - (5) ação: um botão, que é o próximo passo sugerido ou a ação em execução. Em execução, o botão fica ocupado (`aria-busy`).
- **Sem item selecionado:** o estado vazio do shell ("sem foco", traços no lugar dos valores).

### Ponto de convergência (6)

Ponto fixo na borda do miolo, às 3 horas (0° da direita). Todos os conectores saem dele.

### Anel do meio (8 e 9)

- Borda semitransparente e fundo transparente, partida verticalmente em duas metades.
- **Esquerda (8): projetos ativos.**
  - Até 3 barras finas sobre o arco, uma por projeto ativo.
  - **Comprimento total:** `L = A × (Σp / 300)^1,3`, onde `A` é o arco útil da metade esquerda (descontados os respiros) e `p` é o progresso de cada projeto (0–100). Com Σ=300 o arco fecha; com Σ=150, ocupa cerca de 41%.
  - Cada barra recebe a sua parte de `L` proporcional a `p`.
  - Há um mínimo visível por barra (`--z-orbit-min`, por exemplo 4°) e um respiro mínimo entre barras (`--z-orbit-gap`, por exemplo 6°), que nunca some, nem com 300.
- **Direita (9): projetos inativos.**
  - As barras são mais finas que as da esquerda e ficam num raio um pouco menor (mais perto do miolo).
  - Uma barra por projeto inativo, de um risco (mínimo visível) até 1/20 do arco da metade direita.
  - **O comprimento é o tempo de inatividade** (decisão do Hil): quanto mais tempo parado, menor a barra. A escala é relativa:
    - o inativo atualizado mais recentemente ganha 1/20;
    - o mais antigo vira um risco;
    - os demais ficam entre os dois, de forma linear pela data da última atualização.
  - Com um só inativo, ou todos com a mesma data, todos ganham 1/20.
  - O espaçamento é irregular, derivado da semente.

### Anel externo (10): saúde da infra

- Borda semitransparente.
- Uma barra por recurso: CPU, memória, cada partição (inclusive a do NAS), rede e internet.
- **O comprimento é o uso** (decisão do Hil: maior é pior). Cada recurso tem uma fatia máxima igual (o arco útil do anel dividido pelo número de recursos, descontados os respiros), e a barra ocupa `valor%` dessa fatia, nunca menos que o mínimo visível.
- **Cor pelo valor** (decisão do Hil): abaixo de 60%, cor normal; de 60% a 89%, atenção (`--z-warn`); a partir de 90%, perigo (`--z-fail`). O estado vem desses limites, não de um campo do JSON.
- O padrão de espaçamento e de distribuição é o mesmo do anel do meio.
- O estado também aparece em texto no resumo acessível, nunca só na cor.

### Distribuição angular (anéis do meio e externo)

- Ângulos medidos no sentido horário a partir das 12 horas.
- **Zona preferida:** tudo, menos o quadrante de baixo à direita. Ou seja, a esquerda e o topo: das 6h, passando pelas 9h e pelas 12h, até as 3h (180° → 90°, no sentido horário através do 0°).
- **Regra testável:** no máximo 30% do comprimento desenhado de cada anel cai no quadrante de baixo à direita (90°–180°, das 3h às 6h).
  - *Revisão de 03/12/2026, durante a construção:* a primeira versão usava o semicírculo das 7h30 às 1h30. Ela é impossível de cumprir, porque os inativos moram na metade direita e só caberiam 3 barras entre 0° e 45°.
  - A leitura "esquerda e topo" é a das palavras do Hil: "até 30% pode chegar na parte inferior e na direita".
- As posições vêm de um gerador pseudoaleatório com semente. A semente é `data-z-seed`, combinada com o `id` de cada barra. Os mesmos dados sempre produzem o mesmo desenho, e uma barra nova não embaralha as outras.

### Lista (direita)

- **Título** com contagem ("Projetos ativos (3/7)": ativos sobre o total de projetos mantidos, ativos e inativos; decisão do Hil em 03/12/2026) e, à direita, o nome do item selecionado. Uma linha horizontal sai do título; é nela que chega o conector 1.
- **Itens** no formato chevron do shell (canto cortado em cima à esquerda e embaixo à direita, seguindo a forma dos cantos). Cada item tem um ícone num quadro à esquerda, o nome, um mini medidor de 4 segmentos e "op x% | prog y%".
- **Item selecionado:** destaque com o brilho interno, igual ao `z-btn` pressionado, e os detalhes.
- **Seleção:**
  - por clique ou teclado (setas, Home e End; um único ponto de tabulação, padrão de grupo de rádio com `aria-checked`);
  - troca o miolo e reencaminha os conectores;
  - dispara o evento `z-orbit:select` com o `id` do item.

### Conectores

- **Conector 1 (ativo):** sai de (6), sobe em diagonal até o início da linha do título e segue por ela.
- **Conector 2 (ativo):** sai de (6) e, com uma dobra, chega ao meio da borda esquerda do item selecionado, onde termina num ponto.
- **Conectores inativos:** um para cada outro item, mais apagados, com o mesmo desenho de dobra.
- O SVG dos conectores cobre o componente inteiro, é recalculado quando o tamanho muda (`ResizeObserver`) e fica fora da acessibilidade (`aria-hidden`).
- Ao trocar a seleção, o conector ativo migra com animação: o antigo apaga e o novo acende.

## Dados

### Entrada

Três formas, em ordem de prioridade:

1. `zui` chama `update(el, data)` (função exportada pelo módulo `orbit`) com um objeto.
2. `data-z-src="url-ou-arquivo.json"`: o módulo busca na inicialização e, com `data-z-refresh="60"` (segundos), de novo a cada intervalo. Uma falha de busca mantém o último desenho e marca `data-state="stale"` (o componente mostra discretamente que os dados estão velhos).
3. `<script type="application/json" class="z-orbit__data">` dentro do componente.

### Formato (proposta)

```json
{
  "title": "Projeto (foco)",
  "listTitle": "Projetos ativos",
  "selected": "uzstore",
  "items": [
    {
      "id": "uzstore", "name": "UZStore", "icon": "box",
      "active": true, "progress": 68,
      "image": "/capturas/uzstore.webp",
      "status": { "label": "Estágio", "value": "Em movimento", "state": "ok" },
      "groups": [
        { "label": "Operacional", "value": 100, "unit": "%" },
        { "label": "Progresso", "value": 68, "unit": "%" }
      ],
      "action": { "label": "definir melhoria no checkout", "href": "#", "running": false },
      "summary": "op 100% | prog 68%"
    },
    { "id": "z-arquivo", "name": "z-arquivo", "active": false, "updated": "2026-10-14T09:30:00-03:00" }
  ],
  "infra": [
    { "id": "cpu", "label": "CPU", "value": 34 },
    { "id": "mem", "label": "Memória", "value": 71 },
    { "id": "disk-root", "label": "Partição /", "value": 55 },
    { "id": "nas", "label": "NAS", "value": 82 },
    { "id": "net", "label": "Rede", "value": 12 },
    { "id": "wan", "label": "Internet", "value": 30 }
  ]
}
```

- Os itens ativos alimentam a lista e a metade esquerda do anel do meio.
- Os inativos alimentam a metade direita. `updated` (data ISO da última atualização) define o comprimento; um inativo sem `updated` conta como o mais antigo.
- `infra[].value` é o uso, de 0 a 100. Em rede e internet, o coletor já entrega o uso da banda em %.
- `groups.unit` é `%` (valor 0–100) ou `x/y` (com `value` e `max`).

### Modo básico e dados parciais

| Falta | Comportamento |
| --- | --- |
| `infra` | anel externo com barras decorativas da semente, `aria-hidden` |
| itens inativos, ou nenhum com `updated` | metade direita decorativa |
| `progress` dos ativos | metade esquerda decorativa |
| `image` | miolo só tipográfico |
| tudo exceto itens e seleção | o modo básico: tudo em volta decorativo |

Barras decorativas usam a mesma geometria e a mesma regra dos 70%, com valores fixos derivados da semente.

## Animação

- Cada barra é descrita pelo ângulo de início e de fim. Numa atualização, o módulo calcula o novo desenho inteiro e interpola, para cada barra, do ângulo antigo para o novo. Assim, quando uma barra cresce, as vizinhas deslizam para manter os respiros.
- **Barra nova:** nasce do comprimento zero no seu centro. **Barra removida:** encolhe até zero e sai.
- **Duração lenta:** o token `--z-dur-slow`, que já existe (1600ms; zera com movimento reduzido), com `--z-ease`, por `requestAnimationFrame`. O CSS não transiciona caminhos de SVG de modo confiável.
- **Números do miolo** (os valores dos grupos): trocam com um fade curto (`--z-dur-fast`). A barra segmentada anima pelo próprio `z-meter`.
- **`prefers-reduced-motion`:** salta direto para o estado final.
- **Fora da tela ou aba escondida:** não anima, aplica o estado final.

## Acessibilidade

- O SVG fica fora da árvore de acessibilidade (`aria-hidden`).
- **Miolo contido (ajuste de 03/12/2026):** o texto do miolo fica no quadrado inscrito no círculo (`z-orbit__body`, recuo de 14,65% por lado), ancorado no topo. Trocar de item não muda a posição do título, e nada sai do círculo. Linha que não cabe é cortada com reticências (título, rótulo, estágio, ação, nome na lista); ao passar o mouse ou focar, um popover (`z-orbit__tip`) mostra o texto inteiro. O leitor de tela já lê o texto completo.
- **Lista (ajuste de 03/12/2026):** a barrinha de cada item tem 10 linhas finas, uma acesa a cada 10% concluído, perto do canto superior direito; o texto "op | prog" fica embaixo, com folga. O quadro do ícone segue o chanfro do canto superior esquerdo. O ponto de convergência fica 12px para dentro da borda do miolo, e o conector ativo tem 2px.
- Um resumo visualmente oculto (`z-orbit__readout`) lista em texto os dados reais: projetos ativos com progresso, inativos e cada recurso de infra com valor e estado. As barras decorativas não entram nele.
- A lista é um grupo de rádio com nome. Um elemento à parte, visualmente oculto (`z-orbit__live`), é a região viva educada (`role="status"`, `aria-live="polite"`) e anuncia só a troca de seleção; o miolo não é região viva, porque seu texto também muda a cada atualização de dados.
- Um ícone (svg) escrito à mão dentro de um item é regenerado pelo componente: depois de `destroy` e `init`, o item mostra as iniciais, a menos que o dado traga `icon`.

## Largura mínima

Abaixo da largura em que círculo e lista cabem lado a lado (ficará num token, por exemplo 880px), o componente põe a lista abaixo do círculo e esconde os conectores. Isso é só para não quebrar; o layout de celular de verdade fica para depois.

## Decisões de construção (do Claude, para o Hil conferir)

Respostas às dúvidas da revisão de construção. Cada uma é uma escolha minha, não do Hil.

1. **Metade esquerda.**
   - As barras começam ancoradas no topo (12h) e descem no sentido anti-horário em direção às 6h, na ordem dos itens da lista.
   - Quando os mínimos e os respiros não cabem na proporção exata, eles vencem: as barras deixam de somar exatamente `L`, e "fecha com 300" é aproximado (a menos do último respiro).
   - Ancorar no topo também cumpre a regra dos 70% sem sorteio.
2. **Regra dos 70%.**
   - Vale por anel inteiro: o do meio, somando as duas metades, e o externo.
   - A colocação é determinística, com variação da semente nas posições e nos respiros, e corte (clamp) para nunca sair da regra; não há "sortear de novo até caber".
   - Na metade direita, as barras inativas se concentram a partir das 12h descendo no sentido horário.
3. **Quantidade de barras decorativas:** de 3 a 7 por metade ou anel, tirada da semente, com ids `decor-0`, `decor-1` e assim por diante.
4. **Mais de 3 ativos.**
   - O anel usa os 3 primeiros da lista; a lista mostra todos.
   - A regra dos três é do produto (`.docs/visoes.md`), não do componente.
   - Com 0 ativos, a lista fica vazia, o miolo mostra "sem foco" e a metade esquerda fica decorativa.
5. **Conectores.**
   - Cruzam por cima das metades direitas dos anéis, como na referência, numa camada acima dos anéis e abaixo do texto.
   - São medidos a partir das posições reais dos itens e refeitos no `ResizeObserver` e ao fim de cada animação.
   - A lista não rola; com itens demais, o componente cresce em altura.
6. **Animação.**
   - Uma barra que troca de metade (um ativo que fica inativo) encolhe onde estava e nasce no novo lugar.
   - Uma atualização que chega no meio de uma animação recomeça a partir do estado interpolado atual.
7. **Medidor da lista:** o `z-meter` ganha uma variante com o número de segmentos configurável (4 na lista). O destaque do item selecionado reaproveita o brilho interno do `z-btn` pressionado.
8. **Ícones.**
   - O zui não tem um conjunto de ícones. O item aceita um `<svg>` na própria marcação.
   - No JSON, `icon` é o nome de um conjunto mínimo que vem com o componente: `box`, `layers`, `server`, `globe`, `db`.
   - Sem ícone, entram as iniciais do nome.
9. **Contrato.**
   - `update()` e `data-z-src` convivem: vale o dado mais recente.
   - `action.href` vira link; sem `href`, vira botão e dispara `z-orbit:action`.
   - A região viva só anuncia a troca de foco, nunca as atualizações de dados.

## O que fica para quem constrói

- A curva exata da distribuição angular, desde que cumpra a regra dos 70% testável.
- O gerador pseudoaleatório (qualquer PRNG pequeno e determinístico, por exemplo mulberry32 sobre um hash de `seed + id`).
- Raios, espessuras e brilho dos anéis, em tokens, guiados pelas imagens de referência.
- Os nomes internos de classes e partes, dentro do padrão `z-orbit__*`.
- A divisão do trabalho em tarefas.
