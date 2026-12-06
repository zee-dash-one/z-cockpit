---
id: cockpit.seguranca.base
title: "Segurança: superfície, arquivos, papéis e escrita da UI"
summary: "Superfície exposta, usuário e permissões de arquivo, papéis (quem pode o quê) e regras da escrita vinda da UI. Leia para entender limites básicos antes de qualquer mudança."
kind: reference
tags: [seguranca, papeis, permissoes]
parent: cockpit.seguranca
status: stable
updated: 2026-12-06
---

# Segurança: base

## Contexto

Base de segurança do cockpit: o que o serviço expõe, o usuário `zcockpit` e suas permissões de arquivo, os papéis e a escrita vinda da UI. Valores estão no código e no `.env`, nunca aqui. Autenticação em [autenticacao.md](autenticacao.md); jobs em [execucao.md](execucao.md).

## Superfície

| Camada | Regra |
| --- | --- |
| Processo | escuta **só** `127.0.0.1:9090`; nunca `0.0.0.0` |
| nginx | `location /cockpit/` no bloco `:443` existente; serve a casca da SPA e `snapshot.json` (estático) e faz proxy de `/cockpit/api/` |
| Rede | `allow ${COCKPIT_LAN_CIDR}; allow ${COCKPIT_TAILNET_CIDR}; deny all;` |
| TLS | certificado `${COCKPIT_HOST}` já instalado |
| systemd | usuário de sistema dedicado `zcockpit` (sem login); `ProtectSystem=strict`, `ReadWritePaths=/opt/data/z-cockpit` |
| Unidades | `z-cockpit.service` (HTTP): `IPAddressDeny=any`, `IPAddressAllow=localhost`. `z-cockpit-collect` (coletores): saída liberada para http/tls. `z-cockpit-runner`: jobs aprovados |
| Banco | arquivo `0600`, dono `zcockpit`, fora do Git |

## Usuário e permissões de arquivo

Os três serviços rodam como o usuário de sistema `zcockpit`. Ele é dono de `/opt/data/z-cockpit/` e recebe **ACL de leitura** (`setfacl -m u:zcockpit:rX`), nunca escrita, só nos caminhos que os coletores precisam:

- repositórios em `/data/git/z-one/*` (git, `.todo/`, `.docs/`, `docs/adr/`)
- arquivos SQLite registrados em `databases` (e o diretório deles, para ler `-wal`/`-shm`)
- `${COCKPIT_BACKUP_DIR}` (idade dos backups)
- `~/.config/opencode/cron/notifications.db` e demais bancos de infra registrados

MALICE e SIX são pessoas/agentes, **não usuários Linux**: acessam pela aplicação e não recebem permissão de arquivo nenhuma.

**Leitura de docs no pedido (06/12/2026):** as rotas `GET /api/knowledge/doc` são as únicas da API que leem arquivo durante a requisição (só leitura; nenhuma escreve). O caminho vem só do índice gravado pelo coletor, nunca do cliente; é recusado se absoluto, com `..` ou fora do projeto depois de resolvido; arquivo regular, UTF-8, até 256 KB. O banco guarda só metadados e títulos de seção redigidos, nunca o corpo. A escrita de docs pela tela (gestão, fase 2) não passa pelo processo HTTP: o handler só guarda o pedido e o executor `docs_write` grava ([conhecimento/gestao.md](../conhecimento/gestao.md)). As rotas da gestão também leem os arquivos de `.docs/` no pedido, para validar.

Pendências de implementação (não decididas):

- coletor `docker`: `docker ps` exige o grupo `docker`, que equivale a root. Não dar esse grupo ao `zcockpit` sem decisão do Hil.
- `cli/proj` roda como `melchior` e precisa escrever no `cockpit.db`, que é `0600` do `zcockpit`: definir se a CLI escreve pela API local ou por outro caminho.

## Papéis

| Quem | Tipo | Pode |
| --- | --- | --- |
| `hil` (Hil) | humano | tudo: ler, editar, aprovar/rejeitar jobs e propostas, administrar agentes e concessões |
| outro usuário humano (`users`) | humano | só ler e pedir `/api/sync`. Sem poder de dono: o único humano com poder é o id `hil` |
| MALICE, SIX, claude, codex, gemini, opencode | agente | o que as concessões do agente permitem (abaixo); nunca as ações só-humano |

## Escrita vinda da UI

- Cookie de sessão `SameSite=Strict` e validação de `Origin`/`Referer` contra o host do pedido (implementado em `server/auth/csrf.py`).
- Rate limit de escrita: 60/min por IP.
- Métodos permitidos no nginx: `GET POST PATCH`; todo o resto `deny`.
- `client_max_body_size 16k` — payload de escrita é pequeno.
