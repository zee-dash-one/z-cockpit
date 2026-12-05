# 07 — Cofre de segredos por projeto e ambiente

> **Nota:** o cofre virou o projeto próprio `zvault` em `/data/git/z-one/z-vault`. O plano detalhado (componente, broker e verificação por fase) está em `/data/git/z-one/z-vault/.todo/` (`01-componente.md`, `02-broker.md`, `03-integracao-cockpit.md`). Aqui fica só a integração com o cockpit (espelho `secrets`/`secret_access` e aba Segredos).

> **Integração feita em código e testes (05/12/2026), sem deploy.** Desenho e pendências em [`.docs/cofre.md`](../.docs/cofre.md) ("Integração implementada").

> **Fase 2 — fora do MVP.** Só começa depois de 01–06 publicados. Ver [`.docs/plano.md`](../.docs/plano.md).

**Objetivo:** segredos de `dev`, `homol` e `prod` num componente separado, sem tocar no cofre de login do CUBU.

## Escopo

- Pacote `zvault` standalone (sem importar nada do cockpit): crypto, store, tokens, auditoria, api
- SQLite `/opt/data/z-vault/vault.db` (`0600`); chave de dados (`ZVAULT_SECRET`) separada da chave admin
- Tabelas `entries` (valor Fernet) e `audit`, namespace por projeto + `env`
- Tokens `admin` e `consumer` derivados por HMAC da chave admin; o broker recebe só o `consumer_token` e a chave de dados
- CLI: `zvault set|get|list|rotate|lock|unlock`
- Broker em socket UNIX com `consumer_token` e auto-lock por ociosidade; trancado = chave de dados fora da memória até `unlock` pela CLI
- `sensitivity` (`secret|config|public`) para não tratar URL pública como segredo
- Espelho `secrets` + `secret_access` no cockpit e coletor de metadados
- Aba "Segredos" no projeto, por ambiente; reveal em `dev`/`homol` só pelo `melchior`; `prod` só CLI/CUBU
- Rotação só na CLI (`zvault rotate`), com fingerprint; o cockpit mostra "rotação vencida"

## Fora

- reutilizar `ANIMA_KEYS_SECRET`, `user_secrets` ou o processo da Anima
- 2FA de projeto
- escrever valor de volta em `.env`
- revelar `prod` no navegador por padrão
- rotação pelo cockpit (rota, botão ou job)

## Verificação

- [ ] `SELECT` no `vault.db` não mostra o valor (cifrado)
- [ ] nenhuma listagem ou log traz valor ou fingerprint completo
- [x] sem chave de dados o cofre falha fechado e a tela mostra "trancado" (aviso, nunca verde; em teste, sem deploy)
- [ ] `consumer_token` não escreve; nem a chave admin nem o `admin_token` chegam ao broker
- [ ] `zvault lock` tira a chave de dados da memória do broker; só `zvault unlock` a devolve
- [x] reveal em `dev`/`homol` funciona (só `hil`, sessão local); `prod` retorna 403 com instrução de CLI (em teste, sem deploy)
- [x] rotação pela CLI grava auditoria e devolve só fingerprint; o cockpit mostra "rotação vencida" quando o prazo passa (em teste, sem deploy)
- [x] `cockpit.db` não contém valor de segredo nenhum (em teste, sem deploy)
