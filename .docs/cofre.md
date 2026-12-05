# Cofre de segredos de projeto

> **Nota:** a fonte do desenho do cofre é o repositório `zvault`: <https://github.com/zee-dash-one/z-vault> (local: `/data/git/z-one/z-vault/.docs/cofre.md`). Este documento fica como referência da integração com o cockpit.

> **Fase 2 — fora do MVP.** O MVP do cockpit é o plano dos dias 1–8 mais a publicação ([plano.md](plano.md)). Este documento descreve a fase seguinte.

## Integração implementada (fase 3 do zvault, 05/12/2026)

**No ar desde 05/12/2026** (broker instalado, token entregue, coletor verde). **Tutorial passo a passo para criar o cofre, instalar o broker, destrancar e ligar o cockpit: `z-vault/.docs/tutorial.md`** (<https://github.com/zee-dash-one/z-vault/blob/main/.docs/tutorial.md>). Decisões em `z-vault/.docs/cofre.md` ("Implementação da fase 3"). Onde este documento (mais abaixo) diverge, vale esta seção: a cifra é AES-256-GCM (não Fernet), o fingerprint é HMAC de 8 hex e quem revela é o dono humano `hil`.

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

### Regras do espelho

- `present=1`: a chave está no cofre na última leitura aberta. `last_rotated_at` = última troca do valor (`updated_at` do zvault: `set` ou `rotate`); `last_used_at` = último `get` no cofre; `last_seen_at` = última leitura do coletor.
- **Chave obrigatória:** nome de variável em `.env.example` do repositório do projeto (`project_access.local_path`) **que já está no cofre em pelo menos um ambiente do projeto**. Só o nome é lido; o valor de exemplo nunca vai para o banco. Ela passa a ser esperada em todo ambiente em que o projeto tem alguma chave no cofre; faltar num deles = linha com `present=0`, `required=1` (vermelho). Nome do `.env.example` que não está em ambiente nenhum do cofre (por exemplo `PORT`, caminhos, CIDRs) não gera linha: o cockpit não distingue configuração de segredo pelo nome.
- Chave que saiu do cofre e não é obrigatória: `present=0`, `required=0` (sem dado, nunca verde).
- Cofre trancado: o espelho não muda (última leitura aberta) e o estado vira aviso; o sinal do projeto fica no mínimo amarelo.
- Listagem que muda de tamanho no meio da paginação: execução com falha e nada é marcado como ausente.
- Projeto cujo slug não é namespace válido do zvault (tem `.` ou `_`): ignorado e contado em `detail.skipped_projects`.
- **Crítico** (para o Hoje): chave obrigatória, ou `secret` de `prod`. Alerta quando vermelho (ausente ou rotação vencida).
- Rotação só para `sensitivity=secret`: `idade / rotate_days` contra a régua `secrets_rotation` (padrão aviso 80%, perigo 100%; vencida = acima do perigo). `config` e `public` não têm prazo.

### Estado do cofre

| Situação | Estado | Tela |
| --- | --- | --- |
| sem `COCKPIT_ZVAULT_TOKEN_FILE` | `na` | "cofre não configurado", neutro |
| coletor nunca rodou | `unknown` | "sem dado" |
| broker ausente, socket inseguro, token inválido ou recusado | `failed` | falha (×) |
| trancado | `ok` + amarelo | "cofre trancado" (△), nunca verde |
| aberto | `ok` + pior nível dos segredos | verde só sem pendência |

### Reveal

- Só o dono humano `hil`, com sessão do provedor `local`. Recusado (403) no modo `stub`, com token de agente, outro usuário humano e sessão emprestada (`grant-session`). Escrita com cookie passa pela checagem de `Origin`.
- `dev`: direto. `homol`: corpo `{ "confirm": "<CHAVE>" }` com o nome exato da chave; sem ele, 409. `prod`: sempre 403 com `zvault get <slug> prod <CHAVE>`, antes de qualquer conversa com o broker.
- Só para linha presente no espelho; cofre trancado = 423; broker indisponível = 503; chave sumiu = 404. Mensagens fixas, nunca o valor.
- Resposta com `Cache-Control: no-store`. A tela põe o valor **só** na área de transferência e **tenta** limpá-la depois de 30 s (`writeText("")`; o navegador pode recusar se a aba não estiver em foco, e aí o valor fica até ser sobrescrito); nunca no DOM, `sessionStorage`, `localStorage` ou console. Sem API de área de transferência: erro, sem alternativa.
- Limite conhecido: a cópia acontece depois do `fetch` (e, em homol, do diálogo). Navegadores que exigem a escrita dentro do gesto do usuário (Safari/iOS, não verificado) podem recusar; o caminho de correção é `navigator.clipboard.write([new ClipboardItem({"text/plain": promessa})])` iniciado de forma síncrona no clique.
- Todo pedido que chega a um segredo grava `secret_access` (`reveal`, `ok`/`denied`/`error`, ator `human:hil`), sem valor. A confirmação que faltou em homol (409) não grava.

### Pendências

- Deploy: decisões da fase 2 do zvault (usuário do broker, `/run/z-vault`, unidade systemd), arquivo do token e `cockpit.env`; as unidades `z-cockpit` e `z-cockpit-collect` precisam do grupo `zcockpit` no socket. Reiniciar exige o "sim" do Hil.
- O reveal depende do nginx repassar cookie e `Origin` (pendência de [seguranca.md](seguranca.md)).
- A unidade HTTP (`z-cockpit.service`) não está em `deploy/systemd/` deste repositório: conferir no host se ela permite `AF_UNIX` e leitura de `/etc/z-cockpit/` (o `z-cockpit-collect.service` já tem `RestrictAddressFamilies=... AF_UNIX`).
- Retenção de `secret_access` (90 dias / 180 dias / 1 ano por ambiente, como na tabela de política) não está implementada.
- Clipboard em navegador móvel (ver Reveal).

Cofre para credenciais de **projeto** — `dev`, `homol` e `prod` — separado do cofre de login do CUBU.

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
