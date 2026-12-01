# Agendamento e alertas (substitui cron e notificações do z-cron)

Decisões de 01/12/2026:

- **Quem agenda:** o cockpit. O crontab e os timers de agentes saem depois da migração.
- **Quem executa:** o z-cron continua sendo o executor (scripts de cota, rate limit e fallback). O cockpit dispara a execução e grava o resultado.
- **Alvo:** todos os agendamentos rodam pelo z-cron: do servidor, da MALICE e do SIX. Hoje a MALICE e o SIX não têm agendamento ativo.
- **Alertas:** o sininho passa a ler o cockpit. **Nenhum histórico é migrado**; só alertas novos depois da troca.
- **Troca:** direta. O antigo é desativado no mesmo dia da troca.
- **Escopo:** entram também os timers de outros serviços (`price-monitor-*`, `zlab-explorer`, `cubu-*`), e tudo passa pelo cockpit.
- **Aprovações dadas pelo Hil (01/12/2026), para o dia da troca:**
  1. mudar a origem de `/api/opencode/` no nginx para o cockpit;
  2. remover as linhas do crontab e desativar `opencode-notify-api`.
  A troca só acontece depois que o runner e a API de alertas estiverem prontos e a lista de `schedules` tiver sido conferida pelo Hil.

## Inventário atual (01/12/2026)

| Item | Onde está | Destino |
| --- | --- | --- |
| Reset de cotas (diário, semanal, mensal) | crontab do melchior, 3 linhas | `schedules` (`owner=server`, `source=crontab`) |
| Jobs com status (`alerta-almoco`, `price-monitor-daily`, `price-monitor-weekly`, `teste-cron-*`) | `~/.config/opencode/cron/status` | `schedules` (os que continuam úteis); os testes são descartados |
| Alertas do sininho (53 registros) | `/opt/data/MALICE/z-cron/db/notifications.db` | **não migra**; `alerts` começa vazio |
| API de alertas | `127.0.0.1:9089` (`opencode-notify-api`) | desativada depois que o portal lê o cockpit |
| Timers de outros serviços (`price-monitor-*`, `zlab-explorer`, `cubu-*`) | systemd | **pendente**: escopo ainda não definido |

## Tabelas

- `schedules`: nome, tipo, expressão cron, comando (caminho de script do z-cron, nunca texto livre), dono (`server`, `malice`, `six`), estado, último resultado e origem.
- `alerts`: nome da tarefa, estado (`falha`, `timeout`, `aviso`), resumo, caminho do log e marcas de lido e ocultado.
- `agent_runs` (já existe): registro de cada execução.

## Riscos da troca direta

- O portal lê alertas em `/api/opencode/`. Trocar essa origem é mudança no nginx, e precisa do seu "sim".
- Um agendamento que não entrar no cockpit para de rodar quando o crontab for removido. Por isso a lista de `schedules` precisa estar conferida antes da remoção.
- Antes de remover o crontab, confirmar que o próximo disparo de cada item sai pelo cockpit.
