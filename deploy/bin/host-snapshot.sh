#!/bin/sh
# Retrato do host para os coletores do z-cockpit (roda como root, pelo z-cockpit-host-snapshot.timer).
# Grava só dados não sensíveis: estado dos containers, status de cotas dos agentes e o resumo reduzido do Tailscale.
# Os coletores (usuário zcockpit) leem daqui em vez de ganhar o grupo docker ou acesso aos scripts da MALICE.
set -eu
OUT=/opt/data/z-cockpit/host
SCRIPTS=/opt/data/MALICE/scripts
install -d -m 755 -o root -g root "$OUT"
umask 022

write() {  # write <arquivo> <comando...>: grava atômico; em falha, mantém o anterior (que envelhece e vira indisponível)
    name=$1; shift
    tmp=$(mktemp "$OUT/.$name.XXXXXX")
    if timeout 20 "$@" > "$tmp" 2>/dev/null; then
        chmod 644 "$tmp"; mv -f "$tmp" "$OUT/$name"; WRITE_OK=true
    else
        rm -f "$tmp"; WRITE_OK=false
    fi
}

write docker-ps.jsonl docker ps -a --format '{{json .}}'
# Os scripts de cota são do melchior e mantêm estado dele: rodar como melchior, nunca como root.
write agent-control.txt runuser -u melchior -- "$SCRIPTS/agent-control.sh" status
write rate-limiter.txt runuser -u melchior -- "$SCRIPTS/rate-limiter.sh" status
# Uso do OpenCode: agregado do banco local (só session_message; nunca account/credential). Caminho explícito, sem ~.
# codex-quota:begin
# Cota oficial do Codex. Cadência em CODEX_QUOTA_INTERVAL_MINUTES (padrão 1: todo disparo do timer).
# Cada tentativa fica registrada à parte, para a API separar falha de leitura antiga; a falha mantém o retrato anterior.
CODEX_QUOTA_INTERVAL_MINUTES=${CODEX_QUOTA_INTERVAL_MINUTES:-1}
case "$CODEX_QUOTA_INTERVAL_MINUTES" in
    ''|*[!0-9]*|0*) CODEX_QUOTA_INTERVAL_MINUTES=1 ;;
esac
# Mesmo teto de 1440 da API. Com 1 minuto o `find` não é consultado, para a folga do timer não pular ciclos.
[ "$CODEX_QUOTA_INTERVAL_MINUTES" -le 1440 ] || CODEX_QUOTA_INTERVAL_MINUTES=1440
if [ "$CODEX_QUOTA_INTERVAL_MINUTES" -eq 1 ] ||
    ! find "$OUT" -maxdepth 1 -name .codex-quota-attempt -mmin -"$CODEX_QUOTA_INTERVAL_MINUTES" | grep -q .; then
    touch "$OUT/.codex-quota-attempt"
    write codex-quota.json runuser -u melchior -- /usr/bin/python3 -I /opt/z-cockpit/bin/codex-quota.py
    status=$(mktemp "$OUT/.codex-quota-status.XXXXXX")
    printf '{"attempted_at": %s, "ok": %s, "interval_minutes": %s}\n' \
        "$(date +%s)" "$WRITE_OK" "$CODEX_QUOTA_INTERVAL_MINUTES" > "$status"
    chmod 644 "$status"; mv -f "$status" "$OUT/codex-quota-status.json"
fi
# codex-quota:end
write opencode-usage.json runuser -u melchior -- env OPENCODE_DB=/home/melchior/.local/share/opencode/opencode.db /usr/bin/python3 -I /opt/z-cockpit/bin/opencode-usage.py
# Uso do Claude Code: soma dos transcritos locais (só id, uso e hora de cada resposta; nunca o conteúdo).
write claude-usage.json runuser -u melchior -- env CLAUDE_PROJECTS_DIR=/home/melchior/.claude/projects /usr/bin/python3 -I /opt/z-cockpit/bin/claude-usage.py
# Consulta da assinatura pelo cliente oficial. Controle a tentativa mesmo em caso de falha.
# A frequência pode ser ajustada no ambiente do serviço; padrão: 15 minutos.
CLAUDE_PLAN_INTERVAL_MINUTES=${CLAUDE_PLAN_INTERVAL_MINUTES:-15}
case "$CLAUDE_PLAN_INTERVAL_MINUTES" in
    ''|*[!0-9]*|0) CLAUDE_PLAN_INTERVAL_MINUTES=15 ;;
esac
if ! find "$OUT" -maxdepth 1 -name .claude-plan-attempt -mmin -"$CLAUDE_PLAN_INTERVAL_MINUTES" | grep -q .; then
    touch "$OUT/.claude-plan-attempt"
    write claude-plan.json runuser -u melchior -- /usr/bin/python3 -I /opt/z-cockpit/bin/claude-plan.py
fi
# Plano do Grok Build: o script imprime só o JSON reduzido (v: 1). O binário grava estado em ~/.grok;
# a unidade libera escrita só nessa pasta e em ~/.cursor. Falha mantém o retrato anterior.
write grok-usage.json runuser -u melchior -- /usr/bin/python3 -I /data/git/z-one/z-server-01/scripts/grok-usage-report.py --json
# Conta do Antigravity (AGY): o script imprime só o JSON reduzido (v: 1). O binário pode atualizar
# cache/token em ~/.gemini/antigravity-cli; a unidade libera escrita nessa pasta. Falha mantém o retrato anterior.
write agy-usage.json runuser -u melchior -- /usr/bin/python3 -I /data/git/z-one/z-server-01/scripts/agy-usage-report.py --json

# Bancos "só metadados" (databases.monitor='metadata'): tamanho e mtime vistos pelo root, para o zcockpit
# nunca precisar de acesso à pasta deles (ex.: anima.db do CUBU). Só lstat: nada é aberto nem lido.
# Formato TSV: caminho <tab> tamanho <tab> mtime (epoch) | "-" quando não existe ou não é arquivo regular.
db_meta() {
    sqlite3 "file:/opt/data/z-cockpit/cockpit.db?mode=ro" \
        "SELECT path FROM databases WHERE engine='sqlite' AND monitor='metadata' AND path IS NOT NULL" 2>/dev/null |
    while IFS= read -r p; do
        case "$p" in /*) ;; *) continue ;; esac
        for f in "$p" "$p-wal" "$p-shm"; do
            if [ -f "$f" ] && [ ! -L "$f" ]; then
                printf '%s\t%s\t%s\n' "$f" "$(stat -c %s -- "$f")" "$(stat -c %Y -- "$f")"
            else
                printf '%s\t-\t-\n' "$f"
            fi
        done
    done
}
# db_meta é função de shell (o timeout de write() não executa funções): grava atômico aqui mesmo.
tmp=$(mktemp "$OUT/.db-meta.tsv.XXXXXX")
if db_meta > "$tmp"; then chmod 644 "$tmp"; mv -f "$tmp" "$OUT/db-meta.tsv"; else rm -f "$tmp"; fi

# Tailscale: SÓ campos seguros e reduzidos. O filtro jq é a fronteira de privacidade: a saída do `tailscale status --json`
# (IPs, chaves de nó, nomes de peers) passa pelo pipe e nunca toca o disco. Sai: estado do backend, se o próprio nó está
# online, o hostname do próprio nó e duas contagens (peers e peers online). Nada mais.
# Roda como melchior (o socket do tailscaled aceita o operador). jq falha (e o arquivo anterior fica, envelhece e vira
# "desatualizado" na API) se a saída não tiver o formato esperado.
TS_FILTER='
  ((.Peer // {}) | if type == "object" then . else {} end) as $p
  | {v: 1,
     backend_state: (.BackendState | if type == "string" and test("^(Running|Stopped|Starting|NeedsLogin|NeedsMachineAuth|NoState)$") then . else error("backend_state") end),
     self_online: ((.Self.Online // false) | if type == "boolean" then . else false end),
     hostname: ((.Self.HostName // "" | tostring) | if test("^[A-Za-z0-9][A-Za-z0-9._-]{0,62}$") then . else "desconhecido" end),
     peers_total: ($p | length),
     peers_online: ([$p[] | select(type == "object" and .Online == true)] | length)}
'
ts_snapshot() {
    raw=$(timeout 20 runuser -u melchior -- tailscale status --json 2>/dev/null) || return 1
    printf '%s' "$raw" | timeout 10 jq -ec "$TS_FILTER"
}
tmp=$(mktemp "$OUT/.tailscale.json.XXXXXX")
if ts_snapshot > "$tmp"; then chmod 644 "$tmp"; mv -f "$tmp" "$OUT/tailscale.json"; else rm -f "$tmp"; fi
