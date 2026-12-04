# 38 — z-vault fase 1: componente e CLI (crypto, store, auditoria) com testes red/blue

Onda 1b (depois da 37). **Modelo: opus.** Repositório: **`/data/git/z-one/z-vault`**.

## Regras desta tarefa (não negociáveis)

- Leia antes: `/data/git/z-one/z-vault/AGENTS.md`, `.docs/cofre.md` (com as decisões da tarefa 37), `.todo/01-componente.md`.
- **Nunca** toque `/opt/data/z-vault` nem crie o cofre real. **Nunca** rode `zvault init`/`set`/`rotate`/`passwd` fora de diretório temporário de teste. Senhas e valores **sintéticos** (ex.: `test-pass-123`, `SYNTH-VALUE-abc`).
- Agentes não executam rotação real nem leem saída de cofre real (memória `gate-rotacao-chaves`). O primeiro `init` real é do Hil, no terminal dele.
- Nada de dependência nova: stdlib + `cryptography` do sistema (`/usr/bin/python3`, pacote `python3-cryptography`). Rode com `/usr/bin/python3 -I` quando possível.
- **Não commite.** Nunca imprima senha, chave, token ou valor.
- Termine com: o que mudou, o que foi verificado, o que falta; ou `ESCALAR: <motivo>`.

## Desenho (resumo; detalhe em `.docs/cofre.md`)

- `zvault/crypto.py`: `derive_kek(passphrase, salt)` (scrypt n=2^17, r=8, p=1, dklen 32, maxmem 256 MiB); `seal(key, plaintext, aad) -> nonce||ct` e `open_(key, blob, aad)` com AES-256-GCM (`cryptography.hazmat.primitives.ciphers.aead.AESGCM`), nonce `os.urandom(12)`; `fingerprint(admin_key, value)` = HMAC-SHA256 `"fp|"+value`, 8 hex; `admin_token`/`consumer_token` = HMAC(admin_key, `"zvault-admin-v1"`/`"zvault-consumer-v1"`).
- `zvault/keys.py`: `init(path, passphrase)` gera duas chaves de 32 B, grava `keys.enc` (JSON com `v`, `salt`, `nonce`, `ct` em base64; AAD `zvault-keys:v1`) atômico, 0600, diretório 0700, recusa sobrescrever; `unlock(path, passphrase) -> Keys` (falha genérica `VaultLocked("senha incorreta ou arquivo inválido")`); `passwd(path, old, new)` re-cifra só o `keys.enc`. Recusa symlink e permissão mais aberta que 0600.
- `zvault/store.py`: SQLite (0600, `journal_mode=WAL`), tabelas `meta`, `entries(namespace, env, key, nonce_ct BLOB, sensitivity, created_at, updated_at, rotated_at, last_used_at, rotate_days, PRIMARY KEY(namespace, env, key))`, `audit(id, ts, actor, action, namespace, env, key, result, prev_hash, row_hash)`; migração idempotente; validação: `namespace` slug, `env ∈ {dev, homol, prod}`, `key` `^[A-Z][A-Z0-9_]{0,63}$`, valor ≤ 8 KiB, `sensitivity ∈ {secret, config, public}`.
- `zvault/api.py`: `Vault(db_path, keys)` com `put`, `get`, `list` (só metadados), `rotate` (gera `secrets.token_urlsafe(32)`, devolve só fingerprint), `delete`, `audit_verify`; AAD de cada valor `zvault:v1|ns|env|key`; toda operação grava auditoria (ator = `getpass.getuser()` na CLI) **sem valor**; sem chaves → `VaultLocked` em tudo.
- `zvault/cli.py` (`python3 -m zvault ...`): `init | set | get | list | rotate | delete | passwd | audit verify`. Senha e valor só por `getpass` e só com `sys.stdin.isatty()`; `get` recusa (código 2) se `sys.stdout.isatty()` for falso; `prod` em `get`/`delete` pede digitar o nome da chave. Variáveis `ZVAULT_DIR` (padrão `/opt/data/z-vault`) só para apontar o diretório; **nenhuma** variável de senha.
- Exceções e `repr` nunca contêm valor, senha ou chave.

## Arquivos (no repo z-vault)

- criar `zvault/__init__.py`, `crypto.py`, `keys.py`, `store.py`, `api.py`, `cli.py`, `__main__.py`
- criar `tests/conftest.py`, `tests/blue/test_vault_blue.py`, `tests/red/test_vault_red.py`
- `.gitignore` (garantir `*.db`, `keys.enc`, `__pycache__/`)
- `.todo/01-componente.md` (marcar `[x]` só o que foi verificado)

## Testes

**Blue:** init + unlock; put/get ida e volta nos três ambientes; list só metadados; rotate devolve fingerprint de 8 hex e o novo valor é lido; delete; passwd troca a senha e os valores continuam legíveis; migração idempotente (rodar 2x); `audit verify` OK numa cadeia íntegra.

**Red:**
- os bytes do `vault.db`, do `-wal` e do `keys.enc` **não contêm** o valor sintético nem a senha;
- trocar `nonce_ct` entre duas linhas → `get` falha (AAD);
- senha errada → `VaultLocked` com mensagem genérica, sem distinguir "arquivo" de "senha";
- `keys.enc` 0644 ou symlink → recusa;
- CLI sem TTY no stdin → recusa sem pedir senha; `get` com stdout em pipe → código 2 e nada impresso;
- `ZVAULT_PASSPHRASE`/`ZVAULT_PASSWORD` no ambiente são ignorados;
- auditoria não contém valor; alterar uma linha da auditoria → `audit verify` acusa;
- `str()`/`repr()` de toda exceção levantada nos testes não contém valor nem senha;
- `key` com `../`, minúsculas, 65 caracteres; `env=staging`; valor > 8 KiB → erro de validação;
- nenhuma linha de log/print com valor (capturar stdout/stderr em todos os testes e procurar o valor sintético).

```sh
cd /data/git/z-one/z-vault && /usr/bin/python3 -m pytest -q tests
```

## Critérios de aceite

- [ ] Testes blue e red passam
- [ ] Nenhuma dependência nova
- [ ] Nada criado fora de diretórios temporários

## O que o Hil faz depois

1. Criar o repositório privado vazio `zee-dash-one/z-vault` no GitHub; a orquestradora (ou ele) faz `git push -u origin main`.
2. No terminal dele: `cd /data/git/z-one/z-vault && /usr/bin/python3 -m zvault init` (escolhe a senha; guarda no Bitwarden como `z-vault (Hil)`).
3. Fases 2 (broker) e 3 (cockpit) seguem `z-vault/.todo/02` e `03` e `z-cockpit/.todo/07-cofre.md`.
