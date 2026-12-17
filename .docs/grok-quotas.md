---
id: cockpit.grok-quotas
title: "Grok Build: limite do plano na aba Quotas"
summary: "Como o retrato do host grava o plano do Grok e o coletor insere grok:plan. Leia ao mexer na medição ou na unidade do retrato."
kind: reference
tags: [grok, quotas, coletores]
parent: cockpit
status: stable
updated: 2026-12-17
---

# Grok Build: limite do plano na aba Quotas

## Contexto

O percentual do plano do Grok Build entra na aba Quotas pela linha `grok:plan`. A conta e o comando ficam no z-server-01 (`scripts/grok-usage-report.py`); este nó diz só o que o cockpit faz com a saída. Leia [retrato](#retrato) e [linhas](#linhas).

## Retrato

O timer `z-cockpit-host-snapshot` roda como root e chama o script como `melchior`:

```bash
runuser -u melchior -- /usr/bin/python3 -I /data/git/z-one/z-server-01/scripts/grok-usage-report.py --json
```

A saída vai para `/opt/data/z-cockpit/host/grok-usage.json`. O script não imprime o JSON bruto do `grok usage`. Se ele sai com erro, o arquivo anterior permanece e envelhece (5 min).

O pedido do cockpit ao Grok usa `--sandbox disabled`. Com `--sandbox enabled` (perfil `workspace`), um comando da tarefa não grava `~/.grok/agent-host`, e o `grok usage` não consegue abrir o socket. O retrato mede fora do job; o pedido desligado é para a tarefa também conseguir medir.

`grok usage` grava sqlite e um socket em `/home/melchior/.grok` e uma política em `/home/melchior/.cursor`. A unidade mantém `ProtectHome=read-only` e libera escrita só nessas duas pastas (`ReadWritePaths`). Sem isso o comando falha com sistema de arquivos só leitura e a linha não nasce.

## Linhas

O coletor (`server/collectors/quotas.py`, fonte `grok-usage`) exige o JSON `v: 1` com as chaves do script. Fora disso, `BadFormat`: nada é gravado.

Para `kind: plan`, cada janela vira uma linha:

| Campo | Exemplo medido em 17/12/2026 |
| --- | --- |
| provider | `grok:plan` |
| window | `monthly` (também `weekly`, se o script mandar) |
| used | 5286 (52,863% em centésimos) |
| lim | 10000 |
| reset_at | `2026-12-26T22:27:54Z` (campo `resets_at` da janela; vazio nas outras fontes) |

A tela mostra o percentual com uma casa (`52,9%`) e o rótulo "Plano". Não mostra os centésimos como se fossem tokens. No card do agente, a janela mensal do plano ganha a frase "Ciclo mensal reinicia em" com essa data; sem `reset_at` a frase diz que não há data, e não se inventa uma. `kind` `team` ou `no_billing` grava zero linhas: não se inventa teto. Com o retrato fresco, uma linha `grok:plan` de outra fonte é descartada.
