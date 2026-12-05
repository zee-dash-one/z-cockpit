# Deploy do z-cockpit

## Estado instalado (03/12/2026, com o "sim" do Hil)

| Unidade | Usuário | Papel |
| --- | --- | --- |
| `z-cockpit.service` | zcockpit | API em 127.0.0.1:9090 |
| `z-cockpit-host-snapshot.timer` (1 min) | root | grava `docker ps`, status de cotas e o resumo reduzido do Tailscale (`tailscale.json`: só estado, contagens e hostname do próprio nó, via jq) em `/opt/data/z-cockpit/host/` (`deploy/bin/host-snapshot.sh`; os scripts de cota rodam como melchior) |
| `z-cockpit-collect.timer` (1 min) | zcockpit | coletores; docker e cotas vêm do retrato do host (`COCKPIT_HOST_SNAPSHOT_DIR`) |
| `z-cockpit-runner.timer` (1 min) | zcockpit | jobs `backup` e `restart_service` (`--kinds`) |
| `z-cockpit-agent-runner.timer` (1 min) | melchior, grupo zcockpit | só jobs `run_agent`, com as credenciais dos agentes do melchior |
| `z-cockpit-backup.timer` (diário 03:30) | zcockpit | `deploy/bin/backup-db.sh`, 7 cópias em `/opt/data/z-cockpit/backups` |

Permissões e arquivos:

- `zcockpit` no grupo `zdev` (leitura de `/data/git/z-one`; as unidades são `ProtectSystem=strict`, então não escrevem nos repos).
- `melchior` no grupo `zcockpit`. `/opt/data/z-cockpit` é `2775`, `cockpit.db` é `660` (o runner de agentes escreve no banco).
- `producer.token`: `640 zcockpit:zcockpit`, gerado no host, nunca impresso.
- `/etc/z-cockpit/job-targets.json` (cópia de `deploy/job-targets.json`): backup e restart só do `z-cockpit`. Deploy fica fora até existir um script de deploy.
- `/etc/polkit-1/rules.d/50-z-cockpit.rules` (cópia de `deploy/polkit/`): `zcockpit` só pode dar `restart` em `z-cockpit.service`. Mantenha igual à allowlist.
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

# Cron de tarefas (exige o "sim" do Hil)

Unidades em `deploy/systemd/`: `z-cockpit-task-cron.service` (oneshot, usuário `zcockpit`, `python -m server.task_cron
--once --max-jobs 5`) e `z-cockpit-task-cron.timer` (a cada 10 min). Só grava jobs no banco; quem executa é o
`z-cockpit-agent-runner`. **Nada foi instalado nem habilitado.** Sem permissão de execução vigente em nenhum
agente, o cron não cria nada.

1. `sudo cp deploy/systemd/z-cockpit-task-cron.{service,timer} /etc/systemd/system/` e `sudo systemctl daemon-reload`
2. Teste sem timer: `sudo systemctl start z-cockpit-task-cron.service` e `journalctl -u z-cockpit-task-cron.service -n 30`
3. Habilitar: `sudo systemctl enable --now z-cockpit-task-cron.timer`

Reverter: `sudo systemctl disable --now z-cockpit-task-cron.timer` e remover as unidades. Jobs já criados ficam na fila.
