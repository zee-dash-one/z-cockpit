# Deploy do z-cockpit

## Estado instalado (03/12/2026, com o "sim" do Hil)

| Unidade | Usuário | Papel |
| --- | --- | --- |
| `z-cockpit.service` | zcockpit | API em 127.0.0.1:9090 |
| `z-cockpit-host-snapshot.timer` (1 min) | root | grava `docker ps`, status de cotas (incluindo `grok-usage.json`), e o resumo reduzido do Tailscale (`tailscale.json`: só estado, contagens e hostname do próprio nó, via jq) em `/opt/data/z-cockpit/host/` (`deploy/bin/host-snapshot.sh`; os scripts de cota rodam como melchior; a unidade libera escrita só em `~/.grok` e `~/.cursor`) |
| `z-cockpit-collect.timer` (1 min) | zcockpit | coletores; docker e cotas vêm do retrato do host (`COCKPIT_HOST_SNAPSHOT_DIR`) |
| `z-cockpit-runner.timer` (1 min) | zcockpit | jobs `deploy`, `backup` e `restart_service` (`--kinds`); `deploy` só executa alvos da allowlist (`revision: true` para publicar/instalar um commit) |
| `z-cockpit-agent-runner@1..5.timer` (1 min cada) | melchior, grupo zcockpit | só jobs `run_agent`, com as credenciais dos agentes do melchior; cinco vagas, cada uma pega um job por vez (limite real: `max_agent_jobs`) |
| `z-cockpit-backup.timer` (diário 03:30) | zcockpit | `deploy/bin/backup-db.sh`, 7 cópias em `/opt/data/z-cockpit/backups` |

Permissões e arquivos:

- `zcockpit` no grupo `zdev` (leitura de `/data/git/z-one`; as unidades são `ProtectSystem=strict`, então não escrevem nos repos).
- `melchior` no grupo `zcockpit`. `/opt/data/z-cockpit` é `2775`, `cockpit.db` é `660` (o runner de agentes escreve no banco).
- `producer.token`: `640 zcockpit:zcockpit`, gerado no host, nunca impresso.
- `/etc/z-cockpit/job-targets.json` (cópia de `deploy/job-targets.json`): em 18/12/2026 tem `backup`, `restart_service` e `script`; `deploy` ainda não está na allowlist instalada (os scripts e alvos novos estão versionados, ver "Ações fixas do relatório").
- `/etc/polkit-1/rules.d/50-z-cockpit.rules` (cópia de `deploy/polkit/`): `zcockpit` só pode dar `restart` em `z-cockpit.service`. Mantenha igual à allowlist.
- `snapshot.json`: gravado ao fim de cada ciclo do `z-cockpit-collect.timer` em `COCKPIT_WWW` (padrão `/opt/data/z-cockpit/www`, já montado no nginx). É o mesmo conteúdo de `/api/today`, escrito de forma atômica; falha ali não derruba os coletores (o resumo do ciclo traz `snapshot: failed: ...`). A unidade `z-cockpit.service` está versionada em `deploy/systemd/`.
- Verificado: 11 coletores `ok`; job de backup, de restart (confirmação dupla + polkit) e de agente (codex, cota antes/depois) concluídos.

### Autenticação (03/12/2026)

- `COCKPIT_AUTH_MODE=local` e `COCKPIT_AUTH_READS=open` em `/etc/z-cockpit/cockpit.env`. Escrita sem sessão ou token dá 401.
- Senha do Hil (o próprio Hil digita; nunca passa por agente):
  `cd /opt/z-cockpit/app && sudo -u zcockpit env COCKPIT_DB=/opt/data/z-cockpit/cockpit.db /opt/z-cockpit/venv/bin/python -m server.auth.cli set-password hil`
- Login em `/cockpit/login/` (`web/login/`), cookie `zc_session` (`Secure`, `HttpOnly`, `SameSite=Strict`).
- nginx `/cockpit/api/`: repassa `Cookie` e `Authorization`; define `X-Real-IP $remote_addr`, `X-Forwarded-Host $host` e `X-Forwarded-Proto https`.
- Agentes `claude`, `codex`, `gemini`, `opencode` e `malice`, todos com concessão total (padrão provisório). Token em
  `/etc/z-cockpit/agent-tokens/<agente>.token` (`600 melchior`), usado como `Authorization: Bearer $(cat ...)`.

---

# Instalação dos coletores (exige o "sim" do Hil)

As unidades estão versionadas em `deploy/systemd/`. **Nada foi instalado nem habilitado.** Cada passo abaixo
muda o servidor e só roda com o "sim" explícito do Hil.

## Pré-requisitos

1. Código atualizado em `/opt/z-cockpit/app` e venv em `/opt/z-cockpit/venv` (como o `z-cockpit.service` já usa).
   **Desde 06/12/2026 a cópia precisa incluir a pasta `zk/`** (biblioteca do conhecimento em níveis): `server/app.py` e o coletor `knowledge` a importam; sem ela a API não sobe. Conferir: `cd /opt/z-cockpit/app && /opt/z-cockpit/venv/bin/python -c 'import zk, server.app'`.
   **Mudou algo em `zk/`?** `sudo python3 deploy/zk-sync.py --host` (confere e atualiza todas as cópias; ver `.docs/conhecimento/ferramentas.md`).
2. Acrescentar ao `/etc/z-cockpit/cockpit.env` (valores de exemplo, ajuste os caminhos reais):

   ```
   COCKPIT_BACKUP_DIR=/opt/data/z-cockpit/backups
   COCKPIT_NOTIFICATIONS_DB=/opt/data/MALICE/z-cron/db/notifications.db
   # COCKPIT_AGENT_CONTROL=/opt/data/MALICE/scripts/agent-control.sh   (padrão)
   # COCKPIT_RATE_LIMITER=/opt/data/MALICE/scripts/rate-limiter.sh     (padrão)
   # COCKPIT_DOCKER_MAP=z-cockpit=z-cockpit,devotio=devotio-app        (projeto=container)
   ```
3. `zcockpit` precisa ler `/data/git/z-one/*`, os scripts de cota e o `notifications.db`. Se o
   sistema de arquivos não permitir, ajuste as permissões ou o grupo (decisão do Hil).
4. Docker: o grupo `docker` equivale a root, então a unidade **não** o concede. Sem ele o coletor docker
   responde `unavailable`. Para ter o dado, prefira um proxy de socket somente leitura.

## Passos

1. `sudo cp deploy/systemd/z-cockpit-collect.{service,timer} /etc/systemd/system/`
2. `sudo systemctl daemon-reload`
3. Teste único, sem timer: `sudo systemctl start z-cockpit-collect.service` e
   `journalctl -u z-cockpit-collect.service -n 30` (a saída é um JSON de uma linha).
4. Habilitar: `sudo systemctl enable --now z-cockpit-collect.timer`
5. Conferir: `curl -s 127.0.0.1:9090/api/collect/status` (coletores `ok` depois do primeiro ciclo).

O banco recebe as tabelas novas (`git_state`, `todo_state`, `collector_runs` e a coluna
`project_links.internal`) quando a API sobe com o schema novo (`migrate()` na subida); isso exige reiniciar
`z-cockpit.service`, que também depende do "sim".

## Reverter

`sudo systemctl disable --now z-cockpit-collect.timer` e remover as duas unidades de `/etc/systemd/system/`.
As linhas coletadas ficam no banco (append-only) e envelhecem pela retenção.

## Marcar um link como interno

O coletor http recusa hosts que resolvem para loopback ou link-local. Para monitorar de propósito um
serviço local: `UPDATE project_links SET internal = 1 WHERE id = ?` (decisão do Hil, por link).

---

# Instalação do runner de jobs (exige o "sim" do Hil)

Unidades em `deploy/systemd/`: `z-cockpit-runner.service` (oneshot, usuário `zcockpit`) e `z-cockpit-runner.timer`
(a cada 1 min, um job por disparo). **Nada foi instalado nem habilitado.**

## Pré-requisitos

1. **Token de produtor** (gerado no host, nunca impresso nem commitado). Como `zcockpit`, com `umask 077`:

   ```
   sudo install -m 600 -o zcockpit -g zcockpit /dev/null /opt/data/z-cockpit/producer.token
   sudo -u zcockpit sh -c 'umask 077; openssl rand -hex 32 > /opt/data/z-cockpit/producer.token'
   ```

   O arquivo é lido a cada requisição: rotacionar é gerar outro e atualizar quem consome, sem reiniciar.
   Pendência: como os produtores (rodam como `melchior`) leem um arquivo `0600` do `zcockpit` (grupo ou cópia).
2. **Allowlist de alvos**: copiar `deploy/job-targets.example.json` para `/etc/z-cockpit/job-targets.json`
   (dono root, leitura para `zcockpit`) e ajustar os caminhos reais dos scripts. Sem o arquivo, `deploy`,
   `backup` e `restart_service` são recusados (422).
3. Acrescentar ao `/etc/z-cockpit/cockpit.env` (padrões entre parênteses):

   ```
   # COCKPIT_PRODUCER_TOKEN_FILE=/opt/data/z-cockpit/producer.token
   # COCKPIT_JOB_TARGETS_FILE=/etc/z-cockpit/job-targets.json
   # COCKPIT_JOB_LOG_DIR=/opt/data/z-cockpit/logs
   # COCKPIT_AGENT_FALLBACK=/opt/data/MALICE/scripts/agent-fallback.sh
   # COCKPIT_SYSTEMCTL=/usr/bin/systemctl
   # COCKPIT_JOB_TIMEOUT_<RUN_AGENT|DEPLOY|RESTART_SERVICE|BACKUP>=segundos
   ```
4. **Decisões do Hil antes de ligar o timer** (o código não resolve sozinho):
   - `restart_service` como `zcockpit` precisa de permissão (regra polkit só para as unidades da allowlist).
     A unidade usa `NoNewPrivileges`, então `sudo` não serve.
   - `run_agent` roda como `zcockpit`: as credenciais dos agentes (CLI do claude, codex etc.) e a escrita de
     `agent-fallback.sh` (`/opt/data/MALICE/logs`, estado de cota) precisam estar acessíveis a esse usuário.
   - O banco ganhou colunas e um trigger em `jobs` (`migrate()` na subida da API; reiniciar a API exige "sim").

## Passos

1. `sudo cp deploy/systemd/z-cockpit-runner.{service,timer} /etc/systemd/system/` e `sudo systemctl daemon-reload`
2. Teste sem timer: `sudo systemctl start z-cockpit-runner.service` e `journalctl -u z-cockpit-runner.service -n 30`
3. Habilitar: `sudo systemctl enable --now z-cockpit-runner.timer`

## Reverter

`sudo systemctl disable --now z-cockpit-runner.timer` e remover as unidades. Jobs `approved` ficam parados.

---

# Relógio das rotinas `z-cockpit-tick` (exige o "sim" do Hil)

Substitui o antigo `z-cockpit-task-cron` (unidades removidas do repo; nunca foram instaladas). Unidades em
`deploy/systemd/`: `z-cockpit-tick.service` (oneshot, usuário `zcockpit`, `python -m server.routines --tick`) e
`z-cockpit-tick.timer` (no segundo 0 de cada minuto). Uma volta só lê e grava o banco: rotinas vencidas, portão
(regras do Hil) e criação de jobs pelo caminho da permissão de cada agente. Quem executa continua sendo o runner.
**Nada foi instalado nem habilitado.** Sem rotina cadastrada, o tick não faz nada.

Contenção: `Nice=10`, `CPUQuota=25%`, `MemoryMax=192M`, `TasksMax=16`, `PrivateNetwork=yes` (sem rede),
`/run/z-vault` inacessível, escrita só em `/opt/data/z-cockpit`, leitura de `/data/git/z-one` (validação da pasta
do projeto no despacho). Medido: uma volta vazia leva ~1 ms dentro do processo e ~36 MB de memória.

Pré-requisito: código novo em `/opt/z-cockpit/app` e `migrate()` aplicado (a API faz isso ao subir; reiniciar
`z-cockpit.service` exige o "sim"). O `migrate()` cria `routines`, `routine_runs`, `gate_rules`, `routine_settings`,
`pipeline_events`, as colunas `jobs.routine_run_id` e `jobs.heartbeat_at`, e apaga `schedules` e `alerts`
antigas **só se estiverem vazias** (em 05/12/2026 tinham 0 linhas).

1. `sudo cp deploy/systemd/z-cockpit-tick.{service,timer} /etc/systemd/system/` e `sudo systemctl daemon-reload`
2. Teste sem timer: `sudo systemctl start z-cockpit-tick.service` e `journalctl -u z-cockpit-tick.service -n 5`
   (a saída é um JSON de uma linha com `fired`, `skipped`, `busy` e `elapsed_ms`)
3. Habilitar: `sudo systemctl enable --now z-cockpit-tick.timer`
4. Criar a primeira rotina (só o Hil, sessão local), por exemplo `despachar_tarefas` a cada 10 minutos:
   `POST /api/routines` com `{"name": "despachar-tarefas", "trigger": {"kind": "cron", "expr": "*/10 * * * *",
   "timezone": "America/Sao_Paulo"}, "action": {"kind": "despachar_tarefas", "params": {"max_jobs": 5}}}`

O runner também passou a respeitar a concorrência global (padrão: 1 job de agente e 2 scripts ao mesmo tempo,
nunca dois do mesmo agente) e a gravar `jobs.heartbeat_at`; isso vale assim que o código novo estiver em `/opt/z-cockpit/app`.

Reverter: `sudo systemctl disable --now z-cockpit-tick.timer` e remover as unidades. Rotinas, disparos e eventos
ficam no banco; jobs já criados ficam na fila.

---

# Entrega de alertas `z-cockpit-notify` (plano 09, fase 2; exige o "sim" do Hil)

Unidades em `deploy/systemd/`: `z-cockpit-notify.service` (oneshot, `python -m server.notify --deliver`) e
`z-cockpit-notify.timer` (no segundo 30 de cada minuto). É o **único** passo com rede de saída (Telegram, SMTP) e
acesso ao socket do cofre; o tick continua sem rede. Uma volta: checa o relógio (alerta `relogio.parado` se o
último tick gravado passou do prazo; não depende do tick), reserva até 20 entregas, busca o segredo de cada canal
no cofre **pela referência** e envia com timeout de 10 s (orçamento total 40 s). **Nada foi instalado.** Sem canal
externo ligado, a volta só checa o relógio.

Pré-requisitos: código novo e `migrate()` aplicado (cria `alerts`, `channels` com o sininho, `deliveries`,
`notify_rules`, `alert_settings`, `engine_state`, a coluna `deploys.env` e recria `routines` para aceitar a ação
`resumo_diario`, preservando ids); o segredo do canal gravado no cofre (`zvault set ...`) e o canal cadastrado pelo
Hil (nasce desligado; testar com `POST /api/alert-channels/{id}/test` e ligar com `PATCH`).

1. `sudo cp deploy/systemd/z-cockpit-notify.{service,timer} /etc/systemd/system/` e `sudo systemctl daemon-reload`
2. Teste: `sudo systemctl start z-cockpit-notify.service` e `journalctl -u z-cockpit-notify.service -n 5`
3. Habilitar: `sudo systemctl enable --now z-cockpit-notify.timer`

Reverter: `sudo systemctl disable --now z-cockpit-notify.timer`. Alertas e entregas ficam no banco (pendentes).

## Publicação registrada em `deploys` (06/12/2026; nada instalado)

O runner grava uma linha em `deploys` (projeto, ambiente, commit, resultado) ao concluir um job `deploy`. Para isso
o alvo precisa estar na **forma objeto** em `/etc/z-cockpit/job-targets.json` (a forma antiga, só o caminho, continua
executando, mas não registra):

```json
{"deploy": {"z-cockpit": {"script": "/opt/z-cockpit/bin/deploy.sh", "project": "z-cockpit", "env": "prod", "revision": true}}}
```

- `project` é o slug cadastrado no cockpit; `env` é `homol` ou `prod`. Nunca vêm do payload do job. `revision: true`
  (opcional, booleano) autoriza o payload do job a levar `commit` (sha hex minúsculo, 7 a 40); o runner passa o
  commit como último argumento do script. Sem `revision: true`, `commit` no payload dá 422 e o runner também recusa.
- O script imprime, em linha própria, `z-cockpit-deploy-commit: <sha>` (hex minúsculo, 7 a 40; a última linha vale).
  Sem a linha, o deploy é gravado com commit vazio e o alerta "main à frente de prod" não tem como comparar.
  O runner guarda só o **primeiro 1 MB** da saída (o resto é descartado): imprima a linha **no começo** do script
  (o commit é conhecido antes de publicar), não depois de um build verboso.
- `migrate()` acrescenta `deploys.commit_sha`, `deploys.job_id`, `git_state.main_commit` e o cursor
  `cursor:deploys_backup` (idempotente).

## Ações fixas do relatório (18/12/2026; nada instalado)

`server/delivery_actions.py` propõe ao fim de uma execução `run_agent` do `z-cockpit`, a partir dos commits e
arquivos conferidos pelo próprio servidor (nunca do texto do agente):

- `publish_front` (`deploy` no alvo `z-cockpit-front`, `revision: true`): commit toca `web/`; roda
  `deploy/bin/publish-front.sh <commit>`, que extrai só `git archive <commit>`, substitui `www/app`, `www/lib`,
  `www/login`, `www/config` e `www/revisao` (sem `test/`, removendo obsoletos) e não reinicia a API.
- `install_cockpit` (`deploy` no alvo `z-cockpit`, `revision: true`): commit toca backend e a cópia em
  `/opt/z-cockpit/app` difere do commit; roda `deploy/bin/deploy.sh <commit>`, que instala o código versionado
  (`server`, `db`, `zk`, `web` e arquivos raiz) e reinicia `z-cockpit.service`.
- `restart_cockpit` (`restart_service` em `z-cockpit`): commit de backend e cópia instalada já igual; só reinicia.

O botão da interface (`POST /api/jobs/{id}/actions/{action_id}`, só o `hil` com sessão) cria um job `requested`
normal; a aprovação usa o fluxo existente, com confirmação dupla em `deploy`/`restart_service`, e duplicata ativa ou
concluída é recusada (409). O alvo sem allowlist ou sem `revision: true` aparece indisponível com o motivo.

Instalação (cada passo muda o servidor; exige o "sim" do Hil e fica pendente até lá):

1. `sudo install -m 755 -o root -g root deploy/bin/publish-front.sh deploy/bin/deploy.sh /opt/z-cockpit/bin/`
   e `sudo install -d -m 755 /opt/z-cockpit/lib && sudo install -m 644 deploy/lib/promote-or-verify.sh deploy/lib/extract-tar.py /opt/z-cockpit/lib/` (padrão das rotinas de promoção por Git; `extract-tar.py` extrai o `git archive` sem o GNU tar, que falha com `RestrictSUIDSGID=yes`).
2. Acrescentar ao `/etc/z-cockpit/job-targets.json` (sem remover as chaves atuais):
   ```json
   "deploy": {
     "z-cockpit-front": {"script": "/opt/z-cockpit/bin/publish-front.sh", "project": "z-cockpit", "env": "prod", "revision": true},
     "z-cockpit": {"script": "/opt/z-cockpit/bin/deploy.sh", "project": "z-cockpit", "env": "prod", "revision": true}
   }
   ```
3. Copiar `deploy/systemd/z-cockpit-runner.service` para `/etc/systemd/system/` (`ReadWritePaths` agora inclui
   `/opt/z-cockpit/app`, para o `deploy.sh`, e isso sai de `ReadOnlyPaths`) e `sudo systemctl daemon-reload`.
4. Instalar o código novo em `/opt/z-cockpit/app` e reiniciar `z-cockpit.service` (o endpoint e a proposta das ações
   só existem depois disso). Depois publicar o front pelo novo caminho (ou uma vez por `deploy/publish-web.sh`).
5. Conferir no relatório de uma execução que tocou `web/` que a ação `Publicar front` aparece com alvo, commit e
   efeito e que o clique aprova e acompanha o job.

Reverter: retirar as chaves `deploy` da allowlist, restaurar a unidade anterior e `daemon-reload`; os jobs já criados
seguem o fluxo normal.

## Rotinas de exemplo (comando de operador; não rodado em produção)

`python -m server.routines_cli seed-examples` cria três rotinas `so_avisar` (`exemplo-info`, `exemplo-aviso`,
`exemplo-critico`), ligadas, com o primeiro disparo minutos depois de o relógio rodar e depois a cada 24 h;
`remove-examples` apaga só as criadas pelo seed. Roda no servidor com o banco de `COCKPIT_DB` (como `zcockpit`):

```
cd /opt/z-cockpit/app && sudo -u zcockpit env COCKPIT_DB=/opt/data/z-cockpit/cockpit.db \
    /opt/z-cockpit/venv/bin/python -m server.routines_cli seed-examples
```

---

# Uso do OpenRouter por conta: exportador `ninerouter` (06/12/2026; instalado e ligado em 09/12/2026)

O uso fica no 9router (contêiner `9router`, volume `9router-data`, banco `db/data.sqlite`, só o root lê). Duas peças:

- `deploy/bin/ninerouter-usage-export.py` + `z-cockpit-ninerouter-export.{service,timer}` (a cada 5 min, **root**, sem
  rede): abre o banco SÓ LEITURA, lê só nome da conta, `isActive` e contagens (hoje e 6 dias, dia UTC, status
  `ok`/`success`) e grava `/opt/data/z-cockpit/host/ninerouter-openrouter.json` (`0640 zcockpit`, atômico). Nunca lê
  `data`, e-mail ou chaves; nunca grava id de conexão.
- coletor `ninerouter` (5 min, dentro do `z-cockpit-collect`): lê o JSON e grava `openrouter-<conta>:requests`
  (janela `daily`) em `quotas`. Sem instalar nada além da unidade: o coletor já vem com o código da API.

Limite: 1000 requisições por conta por dia, editável em `quota_contas` (`/api/alerts/settings`, provedor
`openrouter`, unidade `requests`, `nome` = nome da conta em minúsculas, ex.: `openrouter_hz`). Conta ativa fora do
cadastro entra com 1000. A faixa 60/85 é a régua do usuário (`thresholds.quota`).

## Passos (cada um muda o servidor)

1. Copiar o exportador: `sudo install -m 755 -o root -g root deploy/bin/ninerouter-usage-export.py /opt/z-cockpit/bin/`
   (a pasta `/opt/data/z-cockpit/host` já existe, criada pelo `host-snapshot.sh`).
2. `sudo cp deploy/systemd/z-cockpit-ninerouter-export.{service,timer} /etc/systemd/system/` e
   `sudo systemctl daemon-reload`.
3. Teste único, sem timer: `sudo systemctl start z-cockpit-ninerouter-export.service`; conferir
   `journalctl -u z-cockpit-ninerouter-export.service -n 20` e `ls -l /opt/data/z-cockpit/host/ninerouter-openrouter.json`
   (esperado `-rw-r----- zcockpit zcockpit`). Se o `SystemCallFilter` ou as capabilities barrarem algo, o journal
   mostra; afrouxe só o necessário.
4. Habilitar: `sudo systemctl enable --now z-cockpit-ninerouter-export.timer`.
5. Atualizar o código da API em `/opt/z-cockpit/app` (o coletor novo e o detector de cota por conta; reiniciar a API
   e o schema só com o "sim"). Conferir `curl -s 127.0.0.1:9090/api/collect/status` (coletor `ninerouter` `ok`).

Endurecimento da unidade: `ProtectSystem=strict`, `ReadWritePaths` só em `/opt/data/z-cockpit/host`, `ReadOnlyPaths`
no volume do 9router, `PrivateNetwork`, `NoNewPrivileges`, `CapabilityBoundingSet=CAP_CHOWN CAP_DAC_READ_SEARCH`,
`MemoryMax=128M`, `CPUQuota=20%`, `Nice=10`, `ProtectHome`, `PrivateTmp`. O banco do 9router é aberto com
`mode=ro` (lê também o WAL); se o SQLite não conseguir num volume só leitura, cai para `immutable=1` (pode estar até o
último checkpoint atrás).

## Reverter

`sudo systemctl disable --now z-cockpit-ninerouter-export.timer`, remover as duas unidades e o exportador. O JSON
envelhece e o coletor passa a `unavailable` (selo stale); as linhas em `quotas` ficam (append-only).

---

# nginx: blocos `/cockpit/` sumiram duas vezes (05 e 06/12/2026)

O `nginx.conf` do contêiner `nginx` (`/opt/zlab/nginx/nginx.conf`) foi trocado por uma versão antiga e o painel passou a dar 404.
Não é regeneração por modelo: em 06/12 o arquivo foi gravado às 15:01 idêntico à cópia "antes do cockpit". Quem grava ainda não foi identificado.
Reaplicar (idempotente, com cópia, `nginx -t` e restauração se falhar): `bash deploy/nginx-cockpit.sh`. Blocos corretos em
`deploy/nginx/cockpit-locations.conf` (repassam `Cookie`, `Authorization` e `Origin`; a cópia antiga de 03/12 os removia e quebraria o login).

## Endereço do front e limites (12/12/2026)

- `/cockpit`, `/cockpit/` e `/cockpit/index.html` respondem 301 para `/cockpit/app/`; o front continua em `www/app/`
  (`www/index.html` antigo fica só como backup). O card do portal (`/opt/zlab/nginx/index.html`) aponta para `/cockpit/app/`.
- `/cockpit/` e `/cockpit/api/`: `client_max_body_size 16k` e `limit_except GET POST PUT PATCH DELETE` (a UI usa `PUT`
  e `DELETE`; `OPTIONS` e `TRACE` ficam barrados). `/cockpit/api/knowledge` mantém `64k` para o editor de docs.
- Aplicado no host em 12/12/2026 com backup (`nginx.conf.bak-cockpit-app-*`), `nginx -t` e `nginx -s reload`.
- Publicado no mesmo dia: código do commit `e9e6b08` em `/opt/z-cockpit/app`, front com `snapshot.js` em `www/app`,
  `snapshot.json` real gerado pelo coletor e smoke test com o serviço parado (nginx serve o app e o snapshot, API em 502).

---

# Gestão dos docs: executor `z-cockpit-docs-writer` (06/12/2026; INSTALADO e habilitado em 06/12, 21:27)

Grava as mudanças de `.docs/` aprovadas na tela (job `docs_write`): valida com o zk, grava, refaz o `_index.json` e
faz um commit só com esses caminhos (sem push). Desenho em `.docs/conhecimento/gestao.md`. Unidades em
`deploy/systemd/`: `z-cockpit-docs-writer.service` (oneshot, `zcockpit`, `UMask=0002`, sem rede, sem capacidades) e
`z-cockpit-docs-writer.timer` (a cada 1 min; sem mudança aprovada, não faz nada).

## Pré-requisitos (cada um muda o servidor)

1. **`melchior` no grupo `zdev`** (verificado em 06/12/2026: não está). O que o `zcockpit` cria nos repositórios
   (pasta de objeto em `.git/objects/xx`, pasta nova em `.docs/`, arquivo regravado) fica `zcockpit:zdev`, modo de
   grupo gravável; sem o grupo, o `melchior` perderia a escrita e o próximo commit dele falharia. O executor confere e
   **recusa** (job `failed`, `repositorio`) enquanto isso não estiver resolvido: `sudo usermod -aG zdev melchior`
   (vale no próximo login do melchior).
2. **Lista de repositórios graváveis**, igual nos dois lugares: `COCKPIT_DOCS_WRITE_REPOS=z-cockpit` em
   `/etc/z-cockpit/cockpit.env` (a API e o executor leem; sem a variável, nada é gravável e `POST /api/knowledge/changes`
   dá 422) e os `ReadWritePaths`/`ReadOnlyPaths` por repositório na unidade (hoje só `z-cockpit`). A pasta de cada
   projeto precisa estar direto em `COCKPIT_REPOS_BASE` (`/data/git/z-one`).
3. Código novo em `/opt/z-cockpit/app` (com `zk/`) e `migrate()` aplicado ao subir a API (reiniciar exige o "sim"):
   cria `knowledge_changes` e recria `jobs` com a CHECK que aceita `docs_write` (mesmos ids, índices e triggers).
4. nginx: textos acima de ~16 KB de JSON são cortados (`client_max_body_size 16k`). Para a tela gravar nós grandes,
   subir para `64k` só em `/cockpit/api/knowledge/` (decisão do Hil; `deploy/nginx/cockpit-locations.conf`).

## Passos

1. `sudo cp deploy/systemd/z-cockpit-docs-writer.{service,timer} /etc/systemd/system/` e `sudo systemctl daemon-reload`
2. Teste sem timer: `sudo systemctl start z-cockpit-docs-writer.service` e
   `journalctl -u z-cockpit-docs-writer.service -n 20` (saída: um JSON de uma linha, `{"ran": [...]}`). Se o
   `SystemCallFilter` barrar algo do git, o journal mostra; afrouxe só o necessário.
3. Habilitar: `sudo systemctl enable --now z-cockpit-docs-writer.timer`
4. Conferir uma mudança pequena pela API (sessão local do Hil): `POST /api/knowledge/changes`, `.../approve`, esperar
   1 min e `GET /api/knowledge/changes/{id}` (`applied`, `commit`); `git -C /data/git/z-one/z-cockpit log -1`.

Se a unidade morrer no meio (timeout, kill) entre gravar e mover a ref, `.docs/` fica com alteração não commitada e
os próximos jobs falham `sujo` até o Hil conferir (`git -C <repo> status -- .docs`); a mudança vira `failed`/`interno`.

## Reverter

`sudo systemctl disable --now z-cockpit-docs-writer.timer` e remover as unidades. Mudanças aprovadas ficam paradas
(o job continua `approved`); um commit gravado se desfaz com `git revert <commit>` (o evento `knowledge.change.applied`
e a nota do job dizem qual).

## Estado da instalação do executor (06/12/2026, 21:27)

Feito: `melchior` no grupo `zdev` (vale no próximo login); `COCKPIT_DOCS_WRITE_REPOS=z-cockpit` em `/etc/z-cockpit/cockpit.env` e na
cópia `cockpit.env.bak-auth-local` (que o `mcmds cockpit-senha` restaura: sem isso a variável se perderia); bloco
`location ^~ /cockpit/api/knowledge` com `client_max_body_size 64k` no nginx (sem barra final, senão `GET /cockpit/api/knowledge?...` recebe 301);
unidade e timer copiados para `/etc/systemd/system/` e habilitados; API reiniciada. Volta de teste sem mudanças: `{"ran": []}`.
`POST /api/knowledge/validate` responde `ok` para o `z-cockpit`; propor como não-dono dá 403.

**Verificado em 06/12/2026 (21:29), fora da produção:** uma cópia da unidade, com TODAS as restrições da real (`SystemCallFilter`, `ReadOnlyPaths` aninhados no `.git`, `PrivateNetwork`, `MemoryDenyWriteExecute`...), apontada para um banco e um repositório descartáveis (em `/opt/data`, porque `PrivateTmp` esconde `/var/tmp`), executou uma mudança aprovada de ponta a ponta: `done`/`applied`, arquivo criado como `zcockpit:zdev`, `_index.json` refeito, UM commit só com esses 2 caminhos, sem push, árvore limpa, `zk validate` sem erro. Ainda NÃO testado: uma mudança real do Hil pela tela (sessão local) no repositório de produção.
Para refazer o teste: um teste descartável em `tests/` que use `docskit` (propor e aprovar) com `--basetemp` dentro de `/opt/data/...`, e uma cópia da unidade com `Environment=` no lugar de `EnvironmentFile=` e os `ReadWritePaths` do cenário (não copie o repositório depois de propor: o executor recusa com `a pasta do repositório mudou desde o pedido`). Só `z-cockpit` é gravável; `z-vault` e
`cubu_bot` entram acrescentando o slug à variável e os caminhos à unidade.
