#!/usr/bin/env bash
# Reaplica os blocos /cockpit/ no nginx.conf do contêiner `nginx` se sumiram (já aconteceu duas vezes: 05 e 06/12/2026,
# quando o arquivo foi trocado por uma versão antiga). Idempotente: se os blocos existem, não faz nada.
# Faz cópia de segurança, valida com `nginx -t` e só então recarrega; se o teste falhar, restaura a cópia.
set -euo pipefail
CONF=${NGINX_CONF:-/opt/zlab/nginx/nginx.conf}
SNIP=$(dirname "$(readlink -f "$0")")/nginx/cockpit-locations.conf
ANCHOR='        # OpenCode notifications API (SQLite, loopback service).'
if grep -q 'location ^~ /cockpit/' "$CONF"; then echo "blocos /cockpit/ já presentes: nada a fazer"; exit 0; fi
[ "$(grep -cF "$ANCHOR" "$CONF")" = 1 ] || { echo "âncora não encontrada (ou repetida) em $CONF; aplique à mão" >&2; exit 1; }
[[ "${COCKPIT_LAN_CIDR:-}" =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}/[0-9]{1,2}$ ]] || { echo "informe a rede local, ex.: COCKPIT_LAN_CIDR=192.0.2.0/24" >&2; exit 1; }
BAK="$CONF.bak-cockpit-sumiu-$(date +%Y%m%d%H%M)"
cp -p "$CONF" "$BAK"
python3 - "$CONF" "$SNIP" "$ANCHOR" "$COCKPIT_LAN_CIDR" <<'PY'
import sys
conf, snip, anchor, lan = sys.argv[1:5]
s = open(conf, encoding="utf-8").read()
blocks = open(snip, encoding="utf-8").read().replace("allow LAN_CIDR;", f"allow {lan};")
open(conf, "w", encoding="utf-8").write(s.replace(anchor, blocks + anchor, 1))
PY
if docker exec nginx nginx -t; then docker exec nginx nginx -s reload; echo "blocos aplicados; backup em $BAK"
else cp -p "$BAK" "$CONF"; echo "nginx -t falhou; configuração restaurada" >&2; exit 1; fi
