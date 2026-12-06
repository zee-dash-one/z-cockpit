---
id: cockpit.cofre.integracao
title: "Cofre: integração implementada (fase 3 do zvault)"
summary: "O que está no ar desde 05/12/2026: cliente do broker, token, coletor vault, espelho de metadados, estados, reveal e pendências. Leia antes de mexer em segredos no cockpit."
kind: reference
tags: [cofre, segredos, zvault, reveal]
parent: cockpit.cofre
status: stable
updated: 2026-12-06
---

# Cofre: integração implementada (fase 3 do zvault, 05/12/2026)

## Contexto

Como o cockpit fala com o `zvault` hoje: só metadados no banco, reveal só para o `hil` com sessão local, `prod` nunca no navegador. Onde diverge do [desenho](desenho.md), vale este nó. A fonte do desenho do cofre é o repositório `z-vault`.

## Peças

**No ar desde 05/12/2026** (broker instalado, token entregue, coletor verde). **Tutorial passo a passo para criar o cofre, instalar o broker, destrancar e ligar o cockpit: `z-vault/.docs/tutorial.md`** (<https://github.com/zee-dash-one/z-vault/blob/main/.docs/tutorial.md>). Decisões em `z-vault/.docs/cofre.md` ("Implementação da fase 3"). Onde o [desenho](desenho.md) diverge, vale este documento: a cifra é AES-256-GCM (não Fernet), o fingerprint é HMAC de 8 hex e quem revela é o dono humano `hil`.

| Peça | Onde | O que faz |
| --- | --- | --- |
| Cliente do broker | `server/vault_client.py` | protocolo do broker sem importar o `zvault`; antes de mandar o token confere socket real, diretório fechado e dono do processo (`SO_PEERCRED`) |
| Token | `COCKPIT_ZVAULT_TOKEN_FILE` | arquivo 0400 do `zcockpit`, base64 de 32 bytes, relido a cada uso; ausente = cofre "não configurado"; aberto, symlink ou inválido = falha fechada (mensagem fixa, nada enviado ao broker) |
| Socket | `COCKPIT_ZVAULT_SOCKET` | padrão `/run/z-vault/broker.sock` |
| Coletor `vault` | `server/collectors/vault.py`, a cada 15 min | operação `meta` do broker; grava só metadados em `secrets`; estado em `collector_runs.detail.vault` (`open`, `locked`, `not_configured`) |
| Sinal `secrets` | `server/derive.py` | entra na Operação do projeto (RAG) |
| Aba Segredos | `#/portfolio/<slug>/segredos` (`web/app/lib/secrets-view.js`) | por ambiente: status (ícone + cor + palavras), idade do valor, último uso, prazo; prod mostra o comando `zvault get`; acessos recentes |
| Cofre em Infra & Quotas | item `cofre` do resumo (faixa "Em alerta"), cartão "Cofre: pendências" e aba `#/infra/cofre` | estado do cofre, chaves obrigatórias ausentes, rotação vencida e perto do prazo |
| Hoje | `GET /api/today` → `secret_alerts` | alerta "Segredo crítico" |
| Reveal | `POST /api/projects/{slug}/secrets/{id}/reveal` | ver abaixo |

## Regras do espelho

- `present=1`: a chave está no cofre na última leitura aberta. `last_rotated_at` = última troca do valor (`updated_at` do zvault: `set` ou `rotate`); `last_used_at` = último `get` no cofre; `last_seen_at` = última leitura do coletor.
- **Chave obrigatória:** nome de variável em `.env.example` do repositório do projeto (`project_access.local_path`) **que já está no cofre em pelo menos um ambiente do projeto**. Só o nome é lido; o valor de exemplo nunca vai para o banco. Ela passa a ser esperada em todo ambiente em que o projeto tem alguma chave no cofre; faltar num deles = linha com `present=0`, `required=1` (vermelho). Nome do `.env.example` que não está em ambiente nenhum do cofre (por exemplo `PORT`, caminhos, CIDRs) não gera linha: o cockpit não distingue configuração de segredo pelo nome.
- Chave que saiu do cofre e não é obrigatória: `present=0`, `required=0` (sem dado, nunca verde).
- Cofre trancado: o espelho não muda (última leitura aberta) e o estado vira aviso; o sinal do projeto fica no mínimo amarelo.
- Listagem que muda de tamanho no meio da paginação: execução com falha e nada é marcado como ausente.
- Projeto cujo slug não é namespace válido do zvault (tem `.` ou `_`): ignorado e contado em `detail.skipped_projects`.
- **Crítico** (para o Hoje): chave obrigatória, ou `secret` de `prod`. Alerta quando vermelho (ausente ou rotação vencida).
- Rotação só para `sensitivity=secret`: `idade / rotate_days` contra a régua `secrets_rotation` (padrão aviso 80%, perigo 100%; vencida = acima do perigo). `config` e `public` não têm prazo.

## Estado do cofre

| Situação | Estado | Tela |
| --- | --- | --- |
| sem `COCKPIT_ZVAULT_TOKEN_FILE` | `na` | "cofre não configurado", neutro |
| coletor nunca rodou | `unknown` | "sem dado" |
| broker ausente, socket inseguro, token inválido ou recusado | `failed` | falha (×) |
| trancado | `ok` + amarelo | "cofre trancado" (△), nunca verde |
| aberto | `ok` + pior nível dos segredos | verde só sem pendência |

## Reveal

- Só o dono humano `hil`, com sessão do provedor `local`. Recusado (403) no modo `stub`, com token de agente, outro usuário humano e sessão emprestada (`grant-session`). Escrita com cookie passa pela checagem de `Origin`.
- `dev`: direto. `homol`: corpo `{ "confirm": "<CHAVE>" }` com o nome exato da chave; sem ele, 409. `prod`: sempre 403 com `zvault get <slug> prod <CHAVE>`, antes de qualquer conversa com o broker.
- Só para linha presente no espelho; cofre trancado = 423; broker indisponível = 503; chave sumiu = 404. Mensagens fixas, nunca o valor.
- Resposta com `Cache-Control: no-store`. A tela põe o valor **só** na área de transferência e **tenta** limpá-la depois de 30 s (`writeText("")`; o navegador pode recusar se a aba não estiver em foco, e aí o valor fica até ser sobrescrito); nunca no DOM, `sessionStorage`, `localStorage` ou console. Sem API de área de transferência: erro, sem alternativa.
- Limite conhecido: a cópia acontece depois do `fetch` (e, em homol, do diálogo). Navegadores que exigem a escrita dentro do gesto do usuário (Safari/iOS, não verificado) podem recusar; o caminho de correção é `navigator.clipboard.write([new ClipboardItem({"text/plain": promessa})])` iniciado de forma síncrona no clique.
- Todo pedido que chega a um segredo grava `secret_access` (`reveal`, `ok`/`denied`/`error`, ator `human:hil`), sem valor. A confirmação que faltou em homol (409) não grava.

## Pendências

- Deploy: decisões da fase 2 do zvault (usuário do broker, `/run/z-vault`, unidade systemd), arquivo do token e `cockpit.env`; as unidades `z-cockpit` e `z-cockpit-collect` precisam do grupo `zcockpit` no socket. Reiniciar exige o "sim" do Hil.
- O reveal depende do nginx repassar cookie e `Origin` (pendência de [seguranca.md](../seguranca.md)).
- A unidade HTTP (`z-cockpit.service`) não está em `deploy/systemd/` deste repositório: conferir no host se ela permite `AF_UNIX` e leitura de `/etc/z-cockpit/` (o `z-cockpit-collect.service` já tem `RestrictAddressFamilies=... AF_UNIX`).
- Retenção de `secret_access` (90 dias / 180 dias / 1 ano por ambiente, como na tabela de política) não está implementada.
- Clipboard em navegador móvel (ver Reveal).
