---
id: cockpit.cofre
title: Cofre de segredos de projeto
summary: "Índice do cofre de segredos de projeto (dev, homol, prod) no cockpit: integração com o zvault no ar e o desenho original. Leia ao mexer em segredos, reveal ou coletor vault."
kind: index
tags: [cofre, segredos, zvault, mapa]
parent: cockpit
status: stable
updated: 2026-12-06
---

# Cofre de segredos de projeto

## Contexto

Cofre para credenciais de **projeto** (`dev`, `homol` e `prod`), separado do cofre de login do CUBU. A fonte do desenho do cofre é o repositório `zvault`: <https://github.com/zee-dash-one/z-vault> (local: `/data/git/z-one/z-vault/.docs/cofre.md`); aqui fica a integração com o cockpit. **No ar desde 05/12/2026** (broker instalado, token entregue, coletor verde). O cockpit guarda só metadados; o valor nunca entra no banco nem no navegador em `prod`.

## Mapa

| Nó | O que tem | Quando ler |
| --- | --- | --- |
| [integracao.md](cofre/integracao.md) | peças no ar, regras do espelho, estados, reveal, pendências | antes de mexer em segredos no cockpit (vale sobre o desenho) |
| [desenho.md](cofre/desenho.md) | fronteira Anima/zvault/cockpit, componente e tokens, modelo, política, saúde, rotação, o que não fazer | para entender limites e o porquê |

Fases e MVP do cockpit em [plano.md](plano.md); segurança geral em [seguranca.md](seguranca.md).
