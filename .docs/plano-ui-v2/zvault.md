---
id: cockpit.design.plano.zvault
title: "Plano UI v2: z-vault (premissas, ameaça e fase 1)"
summary: "Frente E: premissas de segurança herdadas de Thalamus e Anima, modelo de ameaça (agentes leem tudo do usuário melchior) e as decisões da fase 1 do z-vault. Leia para entender o porquê do cofre."
kind: decision
tags: [design, zvault, seguranca, plano]
parent: cockpit.design.plano
status: stable
updated: 2026-12-06
---

# Plano UI v2: z-vault (premissas, ameaça e fase 1)

## Contexto

Frente E do plano (04/12/2026): premissas de segurança, modelo de ameaça e a fase 1 implementável (AES-GCM, chaves cifradas pela senha do Hil, repositório próprio). É o contexto da decisão; o estado atual do cofre no cockpit (no ar desde 05/12/2026) está em [cofre](../cofre.md) e prevalece sobre este plano.

## 6. z-vault (E)

### Premissa de segurança encontrada (CUBU: Thalamus e Anima)

Fontes: `z-bots/core/thalamus/docs/adr/0007-chave-propria.md`, `adr/0008-poder-dentro-da-caixa.md`, `z-bots/docs/cofre-de-segredos.md`, `core/anima/src/anima/keys/secrets.py`, memórias `seguranca/gate-rotacao-chaves`, `anima/licao-tokens-cubu`, `seguranca/credencial/licao-segredo-no-chat`, e o desenho já existente em `z-vault/.docs/cofre.md`.

| # | Premissa | Como o z-vault atende |
| --- | --- | --- |
| P1 | **Segredo nunca chega ao agente/modelo.** O agente pede o uso, não recebe o valor (ADR 0008 inv. 9). | Agentes não têm rota de leitura; o cockpit só guarda nome e `ref` (`z-vault://proj/env/KEY`); `get` da CLI só escreve num TTY. |
| P2 | **Cifrado em repouso, chave fora do banco e do Git; falha fechada** (`VaultDisabled`). | AES-256-GCM por valor; chaves só no arquivo de chaves cifrado pela senha; sem chave, todas as operações levantam `VaultLocked`. |
| P3 | **Separação de poderes por tokens derivados (HMAC)**: quem guarda/lista não lê; quem lê não escreve. | `admin_token`/`consumer_token` derivados da chave admin (desenho existente); broker (fase 2) só recebe chave de dados + `consumer_token`. |
| P4 | **Listagem só metadados; nada de valor em erro, log ou resposta**; `no-store`. | `list` devolve chave, ambiente, sensibilidade, datas; exceções nunca carregam valor (teste red). |
| P5 | **Auditoria sem valor** (ator, ação, resultado, hora). | Tabela `audit` com encadeamento de hash (adulteração detectável); sem valor nem fingerprint completo. |
| P6 | **Regras de segurança em código, fora do modelo; aprovação humana para o irreversível, imposta por quem guarda.** | Escrita, rotação e apagar só pela CLI local com a senha do Hil; nenhuma rota/botão/job de escrita no cockpit. |
| P7 | **Rotação por sistema fora das LLMs, rodado pelo Hil com confirmação digitada; agentes não executam nem leem a saída.** | `rotate` e `passwd` exigem TTY + senha; testes de agente usam banco temporário e senha sintética; nenhum agente toca `/opt/data/z-vault`. |
| P8 | **Identidade imposta pela infraestrutura, não declarada pelo chamador** (`X-Cubu-Tenant` do relay). | Fase 2: socket UNIX com checagem de `SO_PEERCRED` (uid) além do `consumer_token`. |
| P9 | **Raio de explosão mínimo**: banco, processo, chave e token próprios; não reutilizar `ANIMA_KEYS_SECRET`. | Repositório, banco (`/opt/data/z-vault/vault.db`), arquivo de chaves e processo próprios. |
| P10 | **Segredo colado no chat = queimado.** | Documentado no `AGENTS.md` do z-vault: valor que passou por chat/log é rotacionado. |

### Modelo de ameaça

1. **Agentes rodam como `melchior`** (Claude Code, Codex, OpenCode, runner de agentes) e leem qualquer arquivo desse usuário, inclusive `/opt/data/z-vault/*` se o dono for `melchior`. Por isso os arquivos em repouso só abrem com a senha do Hil.
2. **Qualquer cliente da LAN/Tailscale alcança o cockpit** (e, no modo `stub`, é o dono). Por isso o cockpit nunca recebe valor nem chave, só referência e metadados.
3. **Exfiltração do banco, do WAL ou de backup**: cifrado por valor, com AAD; o arquivo de chaves exige a senha (scrypt torna força bruta cara).
4. **Processo do broker comprometido (fase 2)**: tem a chave de dados e lê o que decifra; não tem a chave admin, então não escreve nem rotaciona. Auto-lock reduz a janela.
5. **Injeção de prompt** levando um agente a pedir valores: não há rota de leitura para agente; a CLI só entrega valor num TTY; segredo que passou por chat/log é tratado como queimado (P10).
6. **Adulteração da auditoria**: encadeamento de hash torna a alteração detectável (`audit verify`).

**Quem decifra:** na fase 1, só o processo da CLI, durante um comando, com a senha digitada pelo Hil (as chaves saem da memória ao terminar). Na fase 2, também o broker, com a chave de dados entregue por `unlock`, **nunca** com a chave admin. O cockpit e os agentes nunca decifram.

## Fase 1 implementável (decisões tomadas)

- **Onde vive**: `/data/git/z-one/z-vault` (já existe, git próprio, como o zui). Pacote `zvault/`, testes em `tests/blue` e `tests/red`.
- **Runtime e dependências**: Python do sistema (`/usr/bin/python3`, 3.14) + `python3-cryptography` 46 **do pacote da distro, já instalado** (atualizado pelo apt, sem pip, sem venv). Justificativa: AES-GCM e Fernet não existem na stdlib; `hashlib.scrypt` existe. Nada novo é instalado.
- **Cifra**: **AES-256-GCM** (`cryptography...AESGCM`), nonce aleatório de 12 bytes por valor, **AAD = `zvault:v1|<namespace>|<env>|<key>`**. Substitui o Fernet do desenho antigo: com Fernet, quem tem escrita no banco pode trocar o cifrado de uma linha por outro e o cofre decifra sem perceber; com AAD a troca falha.
- **Chaves**: duas chaves aleatórias de 32 bytes (dados e admin), geradas no `init`, guardadas **só** em `/opt/data/z-vault/keys.enc` (0600, diretório 0700), cifradas com uma KEK derivada da **senha do Hil** por `hashlib.scrypt` (n=2^17, r=8, p=1, sal de 16 bytes, `maxmem` 256 MiB) e AES-GCM (AAD `zvault-keys:v1`). Motivo: os agentes rodam como `melchior`; com a senha só na cabeça do Hil, ler os arquivos não basta.
- **Destravar**: a senha **só** por `getpass` num TTY (`sys.stdin.isatty()` obrigatório; sem variável de ambiente, sem argumento, sem arquivo). Fase 1 = cada comando pede a senha e descarta as chaves ao terminar. Fase 2 = `unlock` entrega a chave de dados ao broker.
- **Fingerprint**: `HMAC-SHA256(chave_admin, "fp|" + valor)[:8]` em hex. Substitui "4 primeiros caracteres + hash" do desenho antigo, que vaza parte do segredo.
- **Armazenamento**: SQLite `vault.db` (0600): `entries(namespace, env, key, nonce, value_enc, sensitivity, created_at, updated_at, rotated_at, last_used_at, rotate_days)`, `audit(id, ts, actor, action, namespace, env, key, result, prev_hash, row_hash)`, `meta(schema_version)`. Migração idempotente.
- **CLI mínima**: `zvault init | set <ns> <env> <KEY> | get <ns> <env> <KEY> | list [ns] [env] | rotate <ns> <env> <KEY> | delete | passwd | audit verify`. `set` lê o valor por `getpass` (nunca argumento). `get` recusa se a saída não for um TTY. `rotate` gera `secrets.token_urlsafe(32)` e mostra só o fingerprint. `prod` exige digitar o nome da chave para confirmar em `get`/`delete`.
- **Integração com o cockpit**: só referência por nome (`z-vault://<ns>/<env>/<KEY>`), presença e datas (fase 3, já planejada em `.todo/07-cofre.md` e `z-vault/.todo/03`). Nunca valor na API ou na UI.
- **O que o Hil precisa criar**: (1) o repositório vazio `zee-dash-one/z-vault` no GitHub (privado) e então `git push -u origin main` na pasta; (2) rodar `zvault init` uma vez, no terminal dele, escolhendo a senha; (3) guardar a senha no Bitwarden dele (item `z-vault (Hil)`).
