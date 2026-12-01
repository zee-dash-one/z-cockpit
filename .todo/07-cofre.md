# 07 — Cofre de segredos por projeto e ambiente

**Objetivo:** segredos de `dev`, `homol` e `prod` num componente separado, sem tocar no cofre de login do CUBU.

## Escopo

- Pacote `zvault` standalone (sem importar nada do cockpit): crypto, store, tokens, auditoria, api
- SQLite `/opt/data/z-vault/vault.db` (`0600`); chave em `ZVAULT_SECRET` via credencial do systemd
- Tabelas `entries` (valor Fernet) e `audit`, namespace por projeto + `env`
- Tokens `admin` e `consumer` derivados por HMAC
- CLI: `zvault set|get|list|rotate|lock`
- Broker em socket UNIX com `consumer_token` e auto-lock por ociosidade
- `sensitivity` (`secret|config|public`) para não tratar URL pública como segredo
- Espelho `secrets` + `secret_access` no cockpit e coletor de metadados
- Aba "Segredos" no projeto, por ambiente; reveal em `dev`/`homol`; `prod` só CLI/CUBU
- Rotação como `job` (`rotate_secret`), com fingerprint e "pendente de deploy"

## Fora

- reutilizar `ANIMA_KEYS_SECRET`, `user_secrets` ou o processo da Anima
- 2FA de projeto
- escrever valor de volta em `.env`
- revelar `prod` no navegador por padrão

## Verificação

- [ ] `SELECT` no `vault.db` não mostra o valor (cifrado)
- [ ] nenhuma listagem ou log traz valor ou fingerprint completo
- [ ] sem `ZVAULT_SECRET` o cofre falha fechado e a tela mostra "trancado"
- [ ] `consumer_token` não escreve; `admin_token` não chega ao broker
- [ ] reveal em `dev`/`homol` funciona; `prod` retorna 403 com instrução de CLI
- [ ] rotação gera job, grava auditoria e devolve só fingerprint
- [ ] `cockpit.db` não contém valor de segredo nenhum
