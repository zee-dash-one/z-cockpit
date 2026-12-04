# 35 — Coletor de uso do OpenCode (retrato do host + `quotas.py`)

Onda 1b (depois da 34). **Modelo: sonnet.** Dependências: 34 (pode começar com o contexto abaixo se a 34 atrasar; ajuste a doc depois).

## Regras desta tarefa

- Leia antes: `/data/git/z-one/z-cockpit/AGENTS.md`, `.docs/seguranca.md` ("Usuário e permissões de arquivo"), `.docs/plano-ui-v2.md` (seção 5), `.docs/opencode-quotas.md` (tarefa 34), `deploy/bin/host-snapshot.sh`, `server/collectors/quotas.py`, `server/collectors/_util.py` (`read_snapshot`), `tests/red/test_host_snapshot.py`.
- Edite **só** os arquivos listados. **Não** instale nada em `/opt/z-cockpit`, não rode o `host-snapshot.sh` como root, não reinicie serviço. O que o Hil precisa fazer vai no relatório.
- **Segurança (não negociável):** o `opencode.db` tem as tabelas `account` (access/refresh token) e `credential` (valor). O script **nunca** as lê, nunca faz `SELECT *`, nunca imprime linha do banco. O `zcockpit` **não** ganha ACL nesse arquivo.
- **Não commite.** Nunca imprima token.
- Termine com: o que mudou, o que foi verificado, o que falta (comandos do Hil); ou `ESCALAR: <motivo>`.

## Contexto

- `host-snapshot.sh` roda como root por timer, grava em `/opt/data/z-cockpit/host/` arquivos não sensíveis (atômico via `write()`), e roda os scripts do usuário com `runuser -u melchior --`. Os coletores (`zcockpit`) leem esses arquivos com `read_snapshot` (sem symlink, ≤ 256 KB, recente).
- `quotas.py` grava em `quotas(provider, window, ts, used, lim)`; provider = `<agente>:<unidade>`. Hoje o `agent-control` já traz `opencode:tokens`/`opencode:requests` **só semanal e só o que passou pelo `agent-fallback.sh`**; o `rate-limiter` traz 1m/30m.
- O banco local (`/home/melchior/.local/share/opencode/opencode.db`, SQLite WAL) tem `session_message(time_created ms, type, data JSON)`. Grátis = provedor `opencode` ou `opencode-go` e id terminado em `-free`.
- "Sem limite": o front trata `lim = 999999999` como sem teto (`noCeiling` em `web/app/lib/quota-view.js`).

## Arquivos

- criar `deploy/bin/opencode-usage.py`
- `deploy/bin/host-snapshot.sh` (uma linha `write opencode-usage.json runuser -u melchior -- env OPENCODE_DB=/home/melchior/.local/share/opencode/opencode.db /usr/bin/python3 -I /opt/z-cockpit/bin/opencode-usage.py`; caminho explícito, sem depender de `~` sob `runuser`)
- `server/collectors/quotas.py`
- `server/config.py` (só se precisar do caminho do banco por variável `COCKPIT_OPENCODE_DB` para testes do script)
- criar `tests/blue/test_opencode_usage_blue.py` e `tests/red/test_opencode_usage_attack.py`
- `tests/red/test_host_snapshot.py` (só se o teste existente checar a lista de arquivos do retrato)
- `.docs/opencode-quotas.md` (seção "Como o cockpit mede", se a 34 já criou o arquivo; senão crie com essa seção)

## Passos

1. `opencode-usage.py` (stdlib, `python3 -I`):
   - caminho do banco: `$OPENCODE_DB` ou `~/.local/share/opencode/opencode.db`; recusar symlink; abrir `file:<path>?mode=ro` com `uri=True`, `PRAGMA query_only=ON`, `timeout=5`.
   - **uma** consulta fixa (constante no código), só `session_message`, colunas explícitas: `time_created`, `json_extract(data,'$.model.providerID')`, `json_extract(data,'$.model.id')`, `json_extract(data,'$.tokens.input')`, `...output`, `...reasoning`, `json_extract(data,'$.cost')`, `json_extract(data,'$.error.type')`, `json_extract(data,'$.error.retryAfterMs')`, com `WHERE type='assistant' AND time_created >= ?` (início do mês local ou 7 dias atrás, o que vier antes).
   - agregar por janela local (`daily` desde 00:00, `weekly` desde segunda 00:00, `monthly` desde dia 1): `requests`, `tokens_in`, `tokens_out` (output + reasoning), `free_requests`, `paid_requests`, `free_limit_hits` (`error.type == 'provider.free-limit'`), `last_free_limit_at` (ISO), `retry_after_ms_max`, `cost_usd` (2 casas), `top_models` (até 5: `provider`, `model`, `requests`; ids validados por `^[A-Za-z0-9._:/-]{1,80}$`, inválidos viram `"outro"`).
   - imprimir **só** o JSON `{ "v": 1, "generated_at": ..., "windows": { ... } }` em stdout; qualquer erro → sair ≠ 0 sem stdout (o `write()` do retrato mantém o arquivo anterior, que envelhece).
2. `quotas.py`: terceira fonte `("opencode-usage", sources.get("quotas_opencode") or <leitor do retrato "opencode-usage.json">, parse_opencode_usage)`:
   - `parse_opencode_usage(text)` valida estrito (`v == 1`, janelas conhecidas, inteiros ≥ 0 e ≤ `MAX_NUM`); formato estranho → `BadFormat` (sem dado é melhor que dado trocado).
   - grava `opencode:requests` e `opencode:tokens` (tokens_in + tokens_out) em `daily|weekly|monthly` com `lim = 999999999`, e `opencode:free_hits` em `daily` com `lim = 999999999`.
   - se o retrato do OpenCode foi lido com sucesso neste ciclo, **descarta** as linhas `opencode:*` do `agent-control` (evita duas fontes para o mesmo provider/janela); se falhou, mantém as do `agent-control`.
   - a falha de uma fonte não derruba as outras (padrão atual); `status=unavailable` só se todas falharem.
3. Testes **blue**: banco SQLite sintético criado no teste com as tabelas `session_message`, `account` e `credential` (valores falsos tipo `SYNTH-TOKEN-123`), roda o script com `OPENCODE_DB` apontando para ele e confere o JSON (janelas, grátis vs pago, hits, top_models); coletor grava as linhas esperadas; descarte das linhas do `agent-control`.
   Testes **red**: a saída do script **não contém** `SYNTH-TOKEN-123` nem o conteúdo das mensagens; a constante SQL não cita `account`, `credential`, `content`, `title`, `directory`; banco como symlink → falha sem stdout; JSON com campo a mais/negativo/gigante/`v: 2` → `BadFormat`; id de modelo hostil (`<script>`, 500 caracteres) vira `"outro"`; retrato velho → fonte indisponível e `agent-control` mantido; banco + `-wal` + `-shm` copiados para um diretório `chmod 0555` (a unidade do retrato tem `ProtectHome=read-only`) → o script lê **ou** falha sem stdout, nunca saída parcial; o mesmo com o `-shm` ausente.
4. Doc: "Como o cockpit mede" em `.docs/opencode-quotas.md`.

## Critérios de aceite

- [ ] `.venv/bin/python -m pytest -q tests` passa inteiro
- [ ] Nenhuma leitura de `account`/`credential` (teste red)
- [ ] Rodar o script contra o banco real **como melchior** imprime só o agregado (o executor pode rodar uma vez: `/usr/bin/python3 -I deploy/bin/opencode-usage.py | head -c 400`, e confere que não há nada além de números, datas e ids de modelo)

## O que o Hil roda depois (o executor só lista)

```sh
sudo install -m 755 -o root -g root deploy/bin/opencode-usage.py /opt/z-cockpit/bin/opencode-usage.py
sudo install -m 755 -o root -g root deploy/bin/host-snapshot.sh /opt/z-cockpit/bin/host-snapshot.sh
# conferir sob a unidade real (ProtectHome=read-only):
sudo systemctl start z-cockpit-host-snapshot.service
ls -l --time-style=+%H:%M /opt/data/z-cockpit/host/opencode-usage.json   # existe e com horário de agora
# atualizar /opt/z-cockpit/app com o commit e reiniciar z-cockpit.service e z-cockpit-collect (com o "sim" do Hil)
```

## Testes

```sh
cd /data/git/z-one/z-cockpit && .venv/bin/python -m pytest -q tests
```
