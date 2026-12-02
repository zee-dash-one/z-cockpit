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
