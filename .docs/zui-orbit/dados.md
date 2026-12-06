---
id: cockpit.zui.orbit.dados
title: "z-orbit: dados, animação, acessibilidade e largura mínima"
summary: "Formato do JSON do z-orbit, modo básico e dados parciais, animação, acessibilidade e largura mínima. Leia ao alimentar o orbit ou mexer em movimento e leitor de tela."
kind: reference
tags: [zui, orbit, dados, acessibilidade]
parent: cockpit.zui.orbit
status: stable
updated: 2026-12-06
---

# z-orbit: dados, animação, acessibilidade e largura mínima

## Contexto

Entrada do z-orbit (três formas, ordem de prioridade), formato do JSON proposto, comportamento com dados parciais, animação, acessibilidade (SVG fora da árvore, região viva) e largura mínima. Leia ao ligar uma nova fonte de dados ou mexer em animação e a11y. Mapa de dados do cockpit em [../app-web/endpoints.md](../app-web/endpoints.md).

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
