#!/bin/sh
# Retrato do host para os coletores do z-cockpit (roda como root, pelo z-cockpit-host-snapshot.timer).
# Grava só dados não sensíveis: estado dos containers e status de cotas dos agentes.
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
        chmod 644 "$tmp"; mv -f "$tmp" "$OUT/$name"
    else
        rm -f "$tmp"
    fi
}

write docker-ps.jsonl docker ps -a --format '{{json .}}'
# Os scripts de cota são do melchior e mantêm estado dele: rodar como melchior, nunca como root.
write agent-control.txt runuser -u melchior -- "$SCRIPTS/agent-control.sh" status
write rate-limiter.txt runuser -u melchior -- "$SCRIPTS/rate-limiter.sh" status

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
