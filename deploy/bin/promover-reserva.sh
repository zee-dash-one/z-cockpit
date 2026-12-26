#!/bin/sh
# Alvo da rotina "promover-reserva": promove a main do Preparo Urbano para a produção quando o app muda (autorizado pelo Hil em 14/12/2026).
# O executor de rotinas roda sem HOME e com PATH mínimo: os dois vêm do usuário que roda o script.
export HOME="${HOME:-$(getent passwd "$(id -un)" | cut -d: -f6)}"
NODE_BIN="$(ls -d "$HOME"/.nvm/versions/node/*/bin 2>/dev/null | sort -V | tail -1)"
export PATH="${NODE_BIN:+$NODE_BIN:}/usr/local/bin:/usr/bin:/bin:$PATH"
SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
export PROMOTE_OR_VERIFY_LIB="${PROMOTE_OR_VERIFY_LIB:-$SCRIPT_DIR/../lib/promote-or-verify.sh}"
exec /data/git/z-one/custo-zero/produtos/reserva-em-dia/portal/modulos/noticias/app/deploy/promover_producao.sh
