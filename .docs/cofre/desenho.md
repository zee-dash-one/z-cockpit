---
id: cockpit.cofre.desenho
title: "Cofre: desenho do zvault (fronteira, modelo, política)"
summary: "Fronteira entre Anima, zvault e cockpit, o componente zvault e seus tokens, modelo, política por ambiente, saúde, rotação, reuso da Anima, fases e o que não fazer."
kind: reference
tags: [cofre, segredos, zvault, desenho]
parent: cockpit.cofre
status: stable
updated: 2026-12-06
---

# Cofre: desenho do zvault

## Contexto

Desenho original (fase 2) do cofre de segredos de projeto, mantido como referência da fronteira e das regras. Detalhes superados pela implementação (cifra AES-256-GCM em vez de Fernet, fingerprint HMAC de 8 hex, reveal pelo dono humano `hil`) valem como em [integracao.md](integracao.md).

## Fronteira (o que fica onde)

| Cofre | Guarda | Escopo | Quem lê |
| --- | --- | --- | --- |
| Anima (`user_secrets`) | login de pessoa: e-mail, senha, 2FA | por usuário | chat e injetor |
| **zvault** (novo) | segredo de projeto: API key, DB URL, admin password | por projeto + ambiente | CLI e broker do cockpit |
| Cockpit | **só metadados** e auditoria | por projeto + ambiente | a tela |

**Não compartilham** chave, banco, processo, token nem allowlist. Reaproveitam apenas o padrão. O cofre do CUBU é de usuário, limitado a 50 segredos de 512 caracteres e restrito a IPs de cérebro; misturar segredo de produção ali aumentaria o raio de explosão de um componente de chat.

## O componente: `zvault`

Pacote Python independente, sem importar nada do cockpit. Primeiro consumidor é o cockpit; depois pode servir `z-cron` e agentes.

```
zvault/
  crypto.py     # Fernet; segredo fora do banco
  store.py      # SQLite, schema, migração idempotente
  tokens.py     # derivação admin/consumer (HMAC)
  audit.py      # registra acesso sem valor
  api.py        # put/get/list/rotate/delete
  broker.py     # UNIX socket: /run/z-vault/broker.sock
  cli.py        # zvault set|get|list|rotate|lock|unlock
  tests/
```

Regras do componente:

- **Duas chaves separadas**, nunca no banco nem no Git:
  - **chave de dados** (`ZVAULT_SECRET`): cifra e decifra os valores (Fernet);
  - **chave admin**: só deriva o `admin_token`. O broker **nunca vê** esta chave.
- Sem chave de dados carregada, o cofre **falha fechado** (`VaultDisabled`), como na Anima.
- **Trancar** (`zvault lock`, ou auto-lock por ociosidade) = a chave de dados sai da memória do broker. O broker não a recarrega sozinho; só volta com `zvault unlock` pela CLI.
- Onde a CLI guarda e obtém as duas chaves (credencial do systemd, arquivo, digitação) é pendência de implementação.
- Banco próprio em `/opt/data/z-vault/vault.db`, `0600`.
- Listagem devolve **só metadados**; nenhuma rota de lista traz valor.
- Duas autoridades: `admin` (CLI local, escreve e rotaciona) e `consumer` (broker, lê um valor por vez).
- Toda leitura grava auditoria com ator, ação, resultado e hora — sem o valor.

### Tokens (separação de poderes)

Mesmo padrão da Anima, adaptado:

```
admin_token    = HMAC(chave_admin, "zvault-admin-v1")     # CLI, escreve e rotaciona
consumer_token = HMAC(chave_admin, "zvault-consumer-v1")  # entregue pronto ao broker, só lê
```

A chave admin é **separada** da chave de dados. O broker recebe a chave de dados (para decifrar) e o `consumer_token` já derivado; como nunca vê a chave admin, não consegue derivar o `admin_token`. O cockpit não consegue escrever nem rotacionar: rotação é só pela CLI com `admin_token`.

Limite conhecido: o broker tem a chave de dados, então um comprometimento do processo do broker expõe os valores que ele consegue decifrar. A separação impede escrita e rotação pela interface do broker, não a leitura.

## Modelo

No **zvault**:

```sql
entries(
  id, namespace, env, key, value_enc, sensitivity,
  created_at, updated_at, rotated_at, last_used_at, rotate_days
)
audit(id, ts, actor, action, namespace, env, key, result)
```

- `namespace` = slug do projeto (`devotio`, `custo-zero`…)
- `env` = `dev | homol | prod`
- `sensitivity` = `secret | config | public` (URL pública e anon key não são segredo)
- `value_enc` = Fernet; o valor nunca sai por listagem

No **cockpit**, espelho só de metadados (permite saúde e RAG com o cofre trancado):

```sql
secrets(
  id, project_id, env, key, provider, ref, sensitivity, required,
  rotate_days, last_rotated_at, last_seen_at, present, notes
)
secret_access(id, secret_id, ts, actor, action, result)
```

`ref` guarda o caminho lógico (`z-vault://devotio/prod/STRIPE_SECRET_KEY`), nunca o valor. `present` é `1`, `0` ou `NULL` (desconhecido).

## Ambientes e política

| Ambiente | Revelar na tela | Rotação padrão | Auditoria |
| --- | --- | --- | --- |
| `dev` | sim | 365 dias | 90 dias |
| `homol` | sim, com confirmação | 180 dias | 180 dias |
| `prod` | **não** por padrão; só CLI/CUBU | 90 dias | 1 ano |

Prod não é revelado no navegador: a tela mostra presença, idade e último uso; para obter o valor, `zvault get <projeto> prod <CHAVE>` no terminal. O padrão é configurável por item, mas o default é o seguro.

## Saúde

| Sinal | Verde | Amarelo | Vermelho |
| --- | --- | --- | --- |
| chave obrigatória (`.env.example`) | presente | — | ausente no cofre |
| cofre | destrancado e sincronizado | trancado | banco ausente/ilegível |
| rotação | dentro do prazo | 80–100% do prazo | vencida |
| acesso | auditoria gravando | — | falha ao auditar |

Drift de `.env` (chave só no `.env`, `.env` versionado) é **não monitorado**: não há coletor e fica fora do escopo até nova decisão.

O cofre trancado aparece como **aviso**, nunca como verde. O cockpit não inventa estado.

## Rotação

Rotação é **só na CLI** do `zvault`. O cockpit não tem rota, botão nem job de rotação.

1. `zvault rotate <projeto> <env> <CHAVE>` gera valor forte (`secrets.token_urlsafe(32)`).
2. Grava no cofre e devolve só um **fingerprint** (4 primeiros caracteres + hash), nunca o valor.
3. O cockpit apenas lê os metadados (`rotate_days`, `last_rotated_at`) e mostra **"rotação vencida"** quando o prazo passa.

## Onde aparece

- **Detalhe do projeto:** aba "Segredos", agrupada por ambiente, com status e idade. Sem valores.
- **Infra & Quotas:** bloco "Cofre": pendências de rotação, chaves ausentes, cofre trancado.
- **Hoje:** alerta quando um segredo crítico está ausente ou vencido.

## Reuso da Anima (o que copiar e o que não)

| Peça da Anima | Reaproveitar | Observação |
| --- | --- | --- |
| Fernet + segredo fora do banco | **sim** | padrão já testado |
| `VaultDisabled` (falha fechada) | **sim** | cofre sem chave não opera |
| `inject_token` derivado do base | **sim, adaptado** | vira `admin`/`consumer` |
| Listagem só de metadados | **sim** | nenhuma lista traz valor |
| Auditoria sem valor | **sim** | ator, ação, resultado |
| Testes "valor não aparece no banco nem na lista" | **sim** | reaproveitar a ideia |
| Tabela `user_secrets` | **não** | escopo por usuário |
| Limite 50/512 | **não** | limite por projeto/ambiente |
| `SECRET_USERS` por IP de cérebro | **não** | consumidor é processo local |
| Código 2FA de uso único | **não** | não existe 2FA de projeto |

## Fases

1. **Componente:** `zvault` com crypto, store, tokens, auditoria, CLI e testes. Sem cockpit.
2. **Broker:** socket UNIX, `consumer_token`, auto-lock por ociosidade, `lock`/`unlock` pela CLI.
3. **Cockpit:** espelho de metadados, aba Segredos, reveal para dev/homol (só o dono `hil`, sessão local), selo "rotação vencida". Feito em código e testes (05/12/2026), ver "Integração implementada".
4. **Extrair:** virar repositório `z-vault` quando `z-cron` ou um agente precisar do mesmo cofre.

## O que não fazer

- Guardar valor cifrado no banco do cockpit.
- Reutilizar `ANIMA_KEYS_SECRET` ou o `vault.db` da Anima.
- Deixar a UI compor chave ou valor.
- Revelar `prod` no navegador sem decisão explícita.
- Logar valor, fingerprint completo ou payload de rotação.
- Entregar a chave admin ao broker ou ao cockpit.
- Rotacionar pelo cockpit (rota, botão ou job).
