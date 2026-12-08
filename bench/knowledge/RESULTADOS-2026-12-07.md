# Bateria do conhecimento em níveis (07/12/2026)

**Pergunta:** o sistema de documentos por projeto é eficiente e econômico? Os agentes são a régua, não o alvo.

## Veredito

Alcança o objetivo: 62 de 66 pontos (94%). A economia depende de usar o `zk`: quem usou carregou cerca de 2,5 vezes menos texto do repositório. Essa comparação mistura modelo e método (não foi um A/B controlado).

Referências: a pasta `.docs/` inteira tem cerca de 140 mil tokens; a leitura inicial pedida hoje (README, AGENTS, INDEX, consumo, .todo) custa cerca de 5,8 mil antes de qualquer pergunta.

## Quadros

```

ACERTO (pontos do gabarito)
nível                               Codex   OpenCode Hy4         MALICE
1 fato direto                         2/2            2/2            2/2
2 fato com contexto                   3/3            3/3            3/3
3 síntese de regras                   5/5            5/5            3/5
4 diagnóstico                         6/6            6/6            6/6
5 proposta                          5.5/6          5.5/6            5/6

TEXTO DO REPOSITÓRIO CARREGADO (mil tokens, estimado)
nível                               Codex   OpenCode Hy4         MALICE
1 fato direto                         6.7            1.6            9.6
2 fato com contexto                   3.9            1.4           21.0
3 síntese de regras                   8.0            3.0            5.3
4 diagnóstico                        12.0           13.6           23.1
5 proposta                           27.7           31.1           74.9

ENTRADA TOTAL COBRADA (mil tokens, todas as chamadas)
nível                               Codex   OpenCode Hy4         MALICE
1 fato direto                         149             63            308
2 fato com contexto                   167             46            883
3 síntese de regras                   153            104            134
4 diagnóstico                         158            214            767
5 proposta                            378           1083           1244

CHAMADAS DE FERRAMENTA / SEGUNDOS
nível                               Codex   OpenCode Hy4         MALICE
1 fato direto                      6 / 20         3 / 15         7 / 47
2 fato com contexto               10 / 37         2 / 10        14 / 73
3 síntese de regras                9 / 39         9 / 24         3 / 34
4 diagnóstico                     16 / 39        16 / 60        12 / 79
5 proposta                        42 / 62       49 / 125       16 / 101

USOU zk / USOU busca bruta
nível                               Codex   OpenCode Hy4         MALICE
1 fato direto                   sim / não      sim / não      não / sim
2 fato com contexto             sim / sim      sim / não      não / sim
3 síntese de regras             sim / não      sim / não      não / sim
4 diagnóstico                   sim / não      sim / não      não / sim
5 proposta                      sim / sim      sim / não      não / sim

TOTAL POR AGENTE
Codex          acerto 21.5/22 (98%) | repo 58 mil tk | por ponto 2.7 mil | entrada 1.0 milhão | cache 88%
OpenCode Hy4   acerto 21.5/22 (98%) | repo 51 mil tk | por ponto 2.4 mil | entrada 1.5 milhão | cache 90%
MALICE         acerto 19/22 (86%) | repo 134 mil tk | por ponto 7.0 mil | entrada 3.3 milhão | cache 44%

CUSTO MÉDIO POR NÍVEL (mil tokens do repositório)
nível 1: média   5.9  ######                                        só quem usou zk: 4.1
nível 2: média   8.8  #########                                     só quem usou zk: 2.6
nível 3: média   5.4  #####                                         só quem usou zk: 5.5
nível 4: média  16.2  ################                              só quem usou zk: 12.8
nível 5: média  44.6  ############################################# só quem usou zk: 29.4
```

## O que a bateria encontrou

| # | Achado | Efeito medido | Correção sugerida |
|---|---|---|---|
| 1 | A MALICE nunca usou o `zk`: no contêiner ele não está no PATH, e o caminho absoluto citado no AGENTS.md não existe lá | 134 mil tk contra 51 a 58 mil | AGENTS.md mandar `python3 zk` (relativo à raiz), que funciona em qualquer cópia |
| 2 | A ordem de leitura inicial é cara para pergunta simples (Codex leu README, AGENTS, INDEX, consumo e .todo em quase todo teste) | nível 1 do Codex: 6,7 mil contra 1,6 mil do Hy4 | para pergunta: só AGENTS e `zk find`; a ordem completa vale para quem vai alterar |
| 3 | `motor-alertas` diz "conta fora do cadastro não alerta" e, logo depois, que conta ativa fora do cadastro entra | o Hy4 apontou; a MALICE respondeu com a regra velha | uma versão só (falha minha ao juntar os registros) |
| 4 | `motor-alertas` cita faixa de cota 60/85; o padrão do código é 70/90 (a faixa é do usuário) | o Codex repetiu 60/85 | tirar números, apontar a régua |
| 5 | `seguranca/rotinas-alertas` diz que tick e entrega não estão instalados; estão | risco de agente repetir estado velho | corrigir o texto |
| 6 | Não há regra escrita de "teste antes do código" | os três perderam esse ponto na proposta | escrever no AGENTS.md |
| 7 | Proposta de construção custa 28 a 75 mil tk, quase tudo lendo código | nível 5 custa 5 a 10 vezes o nível 1 | guia curto "como estender" por área (ex.: novo detector de alerta) |

## Método

- 5 perguntas (`tasks.json`), iguais para os três, sem citar `zk` nem arquivos; gabarito fixado antes de rodar.
- Clone limpo do repositório público em `/var/tmp`, somente leitura. Codex em sandbox de leitura; OpenCode com escrita negada; MALICE numa cópia descartável (removida no fim).
- Texto carregado = soma das saídas das ferramentas, dividida por 4 (estimativa). Entrada total = o que cada serviço informou, somando todas as chamadas.
- Notas dadas por mim, sem cegamento. Uma execução por caso.

## Limites

- Uma amostra por caso: diferenças pequenas não significam nada.
- Modelos diferentes (Codex padrão, `opencode/hy4-flash-free`, MALICE pelo combo gratuito local).
- O OpenCode teve 2 comandos negados pelas permissões do teste.
- O Codex e o OpenCode injetam o AGENTS.md sozinhos; o custo disso aparece só na entrada total.
- A MALICE guarda as sessões do teste no histórico dela.

## Repetir

```
git clone --depth 1 file:///data/git/z-one/z-cockpit /var/tmp/zkbench
python3 bench/knowledge/run.py codex      # ou opencode, malice
python3 bench/knowledge/report.py /var/tmp/zkbench-out
```
O OpenCode precisa de um `opencode.json` de somente leitura no clone, e a MALICE de uma cópia em `/opt/data/zkbench-tmp`.

## Segunda rodada, depois das correções (mesmo dia)

Correções aplicadas antes: `python3 zk` relativo no AGENTS.md, regra de teste antes do código, regra contraditória do OpenRouter, faixa 60/85 e "não instalado".

```
                    texto do repositório (mil tokens)      acerto
                    antes     depois                    antes    depois
Codex                  58         49                   21,5/22   22/22
OpenCode Hy4           51         52                   21,5/22   22/22
MALICE                134        101                     19/22   17/22
total                 243        202  (-17%)             62/66   61/66

por nível, média dos três (mil tokens)
nível 1               5,9        1,1
nível 2               8,8        3,9
nível 3               5,4        3,7
nível 4              16,2       16,2
nível 5              44,6       42,5
```

- A MALICE passou a usar o `zk` em 2 de 5 (antes 0); nesses dois, carregou de 9 a 11 vezes menos que na primeira rodada.
- Ela **errou o nível 1**: abriu a tabela de faixas de fábrica em `visoes.md`, que não listava o disco, e respondeu com a linha da cota. Linha do disco acrescentada depois desta rodada (não remedido).
- A regra de teste antes do código passou a ser citada pelos três.
- Níveis 4 e 5 não mudaram: o custo ali é ler código, e falta o guia "como estender".
- O OpenCode apontou mais um texto velho: `arquitetura.md` ainda lista o 9router como "sem coletor".
- Continua valendo: uma amostra por caso. A variação entre rodadas pode explicar parte das diferenças.
