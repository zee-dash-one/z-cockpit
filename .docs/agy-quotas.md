---
id: cockpit.agy-quotas
title: "Antigravity (AGY): consumo da conta na aba Quotas"
summary: "Como o retrato do host grava o consumo da conta AGY, o que o coletor insere e o que falta implantar. Leia ao mexer na medição ou na unidade do retrato."
kind: reference
tags: [agy, quotas, coletores]
parent: cockpit
status: stable
updated: 2026-12-18
---

# Antigravity (AGY): consumo da conta na aba Quotas

## Contexto

O consumo real da conta Google Antigravity entra na aba Quotas pelas linhas `agy:gemini` e `agy:3p`. A conta e o comando ficam no z-server-01 (`z-server-01.agy-quotas`, `scripts/agy-usage-report.py`); este nó diz o que o cockpit faz com a saída. Leia [retrato](#retrato), [linhas](#linhas) e [implantação](#implantação).

## Retrato

O timer `z-cockpit-host-snapshot` roda como root e chama o script como `melchior`:

```bash
runuser -u melchior -- /usr/bin/python3 -I /data/git/z-one/z-server-01/scripts/agy-usage-report.py --json
```

A saída vai para `/opt/data/z-cockpit/host/agy-usage.json`. Se o script sai com erro, o arquivo anterior permanece e envelhece. A unidade mantém `ProtectHome=read-only` e libera escrita em `/home/melchior/.gemini/antigravity-cli`, onde o `agy` pode renovar cache e token.

Medido em 18/12/2026 com `bwrap` e `/home` somente leitura (fora essa pasta, `~/.grok` e `~/.cursor`): o script saiu com 0 em 2 s. O `agy` tenta gravar em `~/.npm` e `~/.local/bin`; a falha não afeta a medição.

## Linhas

O coletor (`server/collectors/quotas.py`, fonte `agy-usage`) exige o JSON `v: 1` com as chaves do script. Fora disso, `BadFormat`: nada é gravado dessa fonte.

| Campo | Valor |
| --- | --- |
| provider | `agy:gemini` (Gemini) ou `agy:3p` (Claude/GPT) |
| window | `5h` ou `weekly` (também `daily` e `monthly`, se o script mandar) |
| used | percentual usado em centésimos |
| lim | 10000 |
| reset_at | data ISO UTC, ou vazio quando a janela ainda não começou |

Com o retrato lido, `agy:tokens` e `agy:requests` do `agent-control` são descartados; os limites de taxa `1m`/`30m` continuam. As linhas locais de cota já gravadas no banco recebem uma linha "encerrada" (sem uso) e saem das telas. A tela mostra só o percentual.

A janela `5h` entra na aba Quotas e no sinal de cota do Hoje (`quota_overview`). Ela não dispara o alerta `cota.agente` nem aparece no resumo de execuções (`/overview`), que olham só `daily`, `weekly` e `monthly`.

## Implantação

Verificado em 18/12/2026: o código está na `main`, mas o host ainda roda a versão anterior (script do retrato, unidade, coletor e front). Implantar exige o "sim" do Hil, porque troca a unidade do systemd e reinicia `z-cockpit.service`:

1. Copiar `deploy/bin/host-snapshot.sh` para `/opt/z-cockpit/bin/`.
2. Copiar `deploy/systemd/z-cockpit-host-snapshot.service` para `/etc/systemd/system/` e rodar `systemctl daemon-reload`.
3. Atualizar `/opt/z-cockpit/app` com o commit e reiniciar `z-cockpit.service`.
4. Publicar o front com `deploy/publish-web.sh`.

Depois, conferir se `agy-usage.json` nasceu e se a aba Quotas mostra as quatro linhas.
