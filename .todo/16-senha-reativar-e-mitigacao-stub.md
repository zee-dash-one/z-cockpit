# 16 — Senha do cockpit: reativar o modo `local` e mitigar o `stub`

Onda 0 (agora). **Executor: o Hil** (comandos com `sudo`). Agente nenhum roda estes passos nem lê a saída de comandos que mexem em `/etc/z-cockpit`. Plano geral: [`.docs/plano-ui-v2.md`](../.docs/plano-ui-v2.md) seção 7.

## Contexto (verificado em 04/12/2026)

- O Hil trocou `/etc/z-cockpit/cockpit.env` para `COCKPIT_AUTH_MODE=stub` às 20:03 (-03). Backup do modo com senha: `/etc/z-cockpit/cockpit.env.bak-auth-local`.
- Retorno automático: `zc-auth-revert.timer` (criado por `systemd-run`, `OnActiveSec=1d`, previsto para 05/12/2026 20:03) roda `cp -p /etc/z-cockpit/cockpit.env.bak-auth-local /etc/z-cockpit/cockpit.env && systemctl restart z-cockpit.service`.
- **O timer é transitório** (`/run/systemd/transient/zc-auth-revert.timer`): **um reboot o apaga** e o `stub` fica para sempre.
- No `stub` o humano é quem vier em `X-Actor` (padrão `hil`): **qualquer cliente da LAN ou do Tailscale é o dono**. Pode criar job de modelo (inclusive `restart-cockpit`, `deploy-cockpit`, `backup-cockpit`, `agent-review-heavy`), aprovar (o `confirm_token` da confirmação dupla vai para quem chama: ver `.docs/seguranca.md`, "Não é defesa contra um cliente com acesso à API"), criar agente/token e concessão.
- `z-cockpit-runner.timer` e `z-cockpit-agent-runner.timer` disparam **a cada minuto** e executam jobs `approved`.

## Mitigação enquanto o stub durar (Hil)

1. Parar a execução de jobs (nada aprovado roda até você religar):
   ```sh
   sudo systemctl stop z-cockpit-runner.timer z-cockpit-agent-runner.timer
   ```
2. Não aprovar job, não criar agente nem token, não mexer em concessões até voltar ao `local`.
3. Se for reiniciar a máquina antes de 05/12 20:03, volte o modo à mão antes (passo 1 de "Reativar").

## Reativar (Hil, no fim da janela ou antes)

1. Se o timer ainda não rodou ou foi perdido num reboot:
   ```sh
   sudo cp -p /etc/z-cockpit/cockpit.env.bak-auth-local /etc/z-cockpit/cockpit.env
   sudo systemctl restart z-cockpit.service
   sudo systemctl stop zc-auth-revert.timer 2>/dev/null || true
   ```
2. Conferir sem imprimir valores:
   ```sh
   sudo grep -c '^COCKPIT_AUTH_MODE=local$' /etc/z-cockpit/cockpit.env     # espera 1
   sudo grep -c '^COCKPIT_AUTH_STUB_ACK=' /etc/z-cockpit/cockpit.env         # espera 0
   curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:9090/api/auth/me               # espera 401
   curl -s -o /dev/null -w '%{http_code}\n' -X POST -H 'X-Actor: hil' -H 'Content-Type: application/json' \
        -d '{"template_id":"__probe__"}' http://127.0.0.1:9090/api/jobs/from-template  # espera 401 (ou 403 de Origin); 400/404 = ainda em stub. O id não existe: nenhum job é criado
   ```
3. Auditar o que foi feito na janela (horários do banco em UTC: 04/12 20:03 -03 = `2026-12-04 23:03`; o `replace` aceita os dois formatos gravados, com `T` ou espaço):
   ```sh
   sudo -u zcockpit sqlite3 -readonly /opt/data/z-cockpit/cockpit.db \
     "SELECT id,kind,state,requested_by,approved_by,approved_at FROM jobs WHERE replace(requested_at,'T',' ') >= '2026-12-04 23:03' OR replace(approved_at,'T',' ') >= '2026-12-04 23:03';" \
     "SELECT id,slug,created_at,revoked_at FROM agents WHERE replace(created_at,'T',' ') >= '2026-12-04 23:03';" \
     "SELECT id,agent_id,project_id,granted_by,granted_at,revoked_at FROM agent_grants WHERE replace(granted_at,'T',' ') >= '2026-12-04 23:03';" \
     "SELECT ts,kind,severity,substr(body,1,120) FROM events WHERE replace(ts,'T',' ') >= '2026-12-04 23:03' ORDER BY ts;"
   ```
   Algo que você não fez: rejeitar jobs pendentes, revogar agente/concessão e trocar tokens (`POST /api/agents/{slug}/token`).
4. Religar a execução:
   ```sh
   sudo systemctl start z-cockpit-runner.timer z-cockpit-agent-runner.timer
   ```
5. Se o nginx ainda remover `Cookie`/`Authorization` em `/cockpit/api/` (pendência em `.docs/seguranca.md`), o login não funciona: confira entrando em `/cockpit/login/`.

## Critérios de aceite

- [ ] Modo `local` ativo (conferências do passo 2 com os códigos esperados)
- [ ] Auditoria da janela feita e nada estranho (ou tratado)
- [ ] Timers do runner religados
- [ ] `zc-auth-revert.timer` parado/inexistente

## Para a próxima vez (recomendação)

Para desligar a senha temporariamente, preferir `COCKPIT_AUTH_READS=open` + sessão emprestada (`mcmds cockpit-acesso`, `.docs/seguranca.md`) a usar o `stub`. Se usar o `stub`, parar os timers do runner junto e criar o retorno com um timer persistente (unidade em `/etc/systemd/system`), não com `systemd-run`.

Modelo recomendado: nenhum (Hil). Dependências: nenhuma.
