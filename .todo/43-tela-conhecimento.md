# 43: Tela de Conhecimento que ajuda a decidir (z-cockpit como piloto)

**Status:** aprovado em 07/12/2026; as quatro etapas publicadas; falta o uso do Hil.

## Para quê

Hoje a tela mostra muito texto e pouca informação prática. Ao abrir, o Hil quer bater o olho, ver a hierarquia, decidir e saber de onde partir. O z-cockpit é o piloto: o que der certo vira padrão de tarefas e de documentação.

**Regra geral:** à vista só o essencial; o resto a um clique, no `⋯`. Controle total continua disponível.

**Fracasso, mesmo funcionando:** mais texto na tela; informação vencida apresentada como atual; perder o estado da lista ao fechar um documento.

## Etapas (o Hil testa cada uma antes da seguinte)

### 1. Lista

```
▾ VISÕES: O PRODUTO                              ⋯
    As cinco visões, o layout do Hoje e as
    regras de sinal.
  ▸ Alertas                         rascunho     ⋯
```

- Título em destaque, resumo em até 2 linhas, recuo claro por nível, quantidade de filhos.
- Tipo (referência, decisão etc.), tags, tokens e caminho saem da linha e vão para o `⋯`, junto com mover e excluir. O filtro por tipo vai para o `⋯` do filtro.
- Fica visível só o que pede atenção: "rascunho", "obsoleto", problema de validação.
- Pronto quando: o Hil acha um assunto sem ler resumos inteiros.

### 2. Janela do documento

```
┌ Visões: o produto ──────────── [Salvar] [Fechar] [⋯] ┐
│ Contexto · [Hoje] · Sinais · KPIs        <- fixo     │
├──────────────────────────────────────────────────────┤
│  texto em largura total, só esta parte rola          │
└──────────────────────────────────────────────────────┘
```

- Ocupa a janela toda, por cima do filtro. Menu horizontal das seções, sempre visível.
- Fechar volta à lista com filtro, expansão e rolagem como estavam. Com alteração não salva, pergunta antes de descartar.
- **Salvar:** um botão e uma confirmação com o que mudou e os avisos. Por trás continuam o pedido e a aprovação do `hil` com sessão local (a regra de segurança não muda). Mostra "gravando…" até o executor terminar (cerca de 1 minuto) e então atualiza. Se falhar, mantém o texto digitado e mostra o motivo.
- Repositórios sem gravação liberada: sem botão Salvar.

### 3. Uma versão só dos docs, e tarefas revisadas

- **Docs:** fica só o texto que representa o sistema hoje; o histórico fica no git. Candidatos conferidos: `.docs/README.md` (obsoleto), `plano.md` (cronograma do MVP), `agendamento/fase1`, `fase2` e `lacunas`, `app-web/ajustes` (registros de implementação). Antes de apagar, o que ainda vale vai para o nó do assunto, conferido contra o código. Decisão que explica o presente continua, junto do assunto.
- **Tarefas:** o cockpit tem 10 registradas e `.todo/` tem 44 arquivos. Cruzar os dois com o que está feito e propor a lista atualizada para o Hil aprovar.
- **Como escrever uma tarefa (proposta a testar):** título dizendo o resultado; uma linha de "próximo passo"; de quem é a vez (Hil ou agente); link para o documento.

### 4. "De onde partir agora"

Resumo no topo do projeto, a partir das tarefas revisadas: o que espera o Hil, o que está em andamento e o próximo passo, cada item com link para o documento. Poucas linhas; o resto no `⋯`.

## Caminhos considerados

1. **Reformar a tela atual em etapas (escolhido pelo Hil):** testa cedo e reaproveita a gravação já comprovada; a tela fica meio nova por alguns dias.
2. Tela nova ao lado: sem estado intermediário, mas resultado só no fim e código em dobro.

## Limites

- Só o front (`web/app`) nas etapas 1 e 2; a API atual basta. Se a etapa 4 precisar de campo novo, volta a ser decidido.
- Sem biblioteca nova. Testes antes do código. Funciona em tela estreita.

## Fica a critério de quem constrói

Tipografia, espaçamento, animação, teclado (Esc fecha) e a ordem dos itens no `⋯`.
