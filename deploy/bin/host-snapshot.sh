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
