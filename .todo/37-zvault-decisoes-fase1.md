# 37 — z-vault: registrar a premissa e as decisões da fase 1 nos documentos do z-vault

Onda 1. **Modelo: haiku.** Dependências: nenhuma. Repositório: **`/data/git/z-one/z-vault`** (git próprio; não é o z-cockpit).

## Regras desta tarefa

- Leia antes: `/data/git/z-one/z-vault/AGENTS.md`, `README.md`, `.docs/cofre.md`, `.todo/01-componente.md`, `.todo/02-broker.md`; e no cockpit `/data/git/z-one/z-cockpit/.docs/plano-ui-v2.md` seção 6 (fonte das decisões).
- Edite **só** os arquivos do z-vault listados. **Não** crie código. **Não commite** (a orquestradora commita no repo do z-vault; o push depende do Hil criar o remoto).
- Nunca escreva senha, chave ou valor de exemplo que pareça real.
- Termine com: o que mudou, o que foi verificado, o que falta; ou `ESCALAR: <motivo>`.

## Contexto

O z-vault tem só documentação (1 commit local). O remoto `git@github.com:zee-dash-one/z-vault.git` **não existe** ainda. O desenho atual (Fernet, duas chaves, tokens HMAC, rotação só na CLI, prod nunca no navegador) segue válido, com pendências na fase 1 ("onde a CLI obtém as chaves"). O planejador decidiu e justificou no `plano-ui-v2.md` (seção 6): AES-256-GCM com AAD, chaves cifradas por scrypt da senha do Hil, Python e `python3-cryptography` do sistema, fingerprint por HMAC, auditoria encadeada, CLI só com TTY. Os documentos citam o caminho errado `/data/git/z-one/zvault` (a pasta é `z-vault`).

## Arquivos (no repo z-vault)

- `.docs/cofre.md`
- `.todo/01-componente.md`
- `README.md`

## Passos

1. `.docs/cofre.md`:
   - nova seção no topo **"Premissa de segurança (herdada do CUBU)"** com a tabela P1–P10 do plano (premissa → como o z-vault atende), citando as fontes (`z-bots/core/thalamus/docs/adr/0007` e `0008`, `z-bots/docs/cofre-de-segredos.md`).
   - nova seção **"Decisões da fase 1 (04/12/2026)"**: AES-256-GCM com AAD `zvault:v1|ns|env|key` (substitui Fernet: impede trocar cifrado entre linhas); `keys.enc` com as duas chaves cifradas por KEK `hashlib.scrypt(n=2^17, r=8, p=1, salt 16 B, maxmem 256 MiB)` + AES-GCM (AAD `zvault-keys:v1`); senha só por `getpass` em TTY (sem env, argumento ou arquivo); runtime `/usr/bin/python3` + `python3-cryptography` da distro (sem pip/venv; justificar: AEAD não existe na stdlib); fingerprint `HMAC-SHA256(admin, "fp|"+valor)[:8]` (substitui "4 primeiros caracteres + hash"); auditoria com `prev_hash`/`row_hash`; `get` só escreve em TTY; `prod` pede digitar o nome da chave em `get`/`delete`; arquivos em `/opt/data/z-vault/` (dir 0700, arquivos 0600, dono `melchior` na fase 1; usuário de sistema `zvault` fica para o broker da fase 2).
   - marque como **substituídas** (riscado ou nota) as linhas antigas que conflitam (Fernet, fingerprint de 4 caracteres) — documento antigo não reabre decisão.
   - corrija `/data/git/z-one/zvault` → `/data/git/z-one/z-vault`.
2. `.todo/01-componente.md`: marque a decisão pendente como resolvida (link para a seção nova), ajuste o escopo (AES-GCM, `keys.enc`, `init`, `passwd`, `audit verify`, `delete`) e acrescente à verificação os testes red listados na tarefa 38 do cockpit.
3. `README.md`: caminho correto e "Situação: fase 1 desenhada; remoto GitHub pendente (o Hil cria `zee-dash-one/z-vault`)".

## Critérios de aceite

- [ ] `grep -rn "z-one/zvault" /data/git/z-one/z-vault` vazio
- [ ] Premissa P1–P10 e decisões da fase 1 no `cofre.md`
- [ ] Nenhum valor de segredo de exemplo realista

## Testes

Não há código. `git -C /data/git/z-one/z-vault diff --stat` para o relatório.
