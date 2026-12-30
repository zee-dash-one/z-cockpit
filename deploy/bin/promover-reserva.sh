#!/bin/sh
# Target of the "promover-reserva" routine: promotes main of the configured project to production when the app changes.
# This repository is public, so the path of the project script stays on the host: one absolute path, on the first line of the file below.
TARGET_FILE="${PROMOTE_TARGET_FILE:-/etc/z-cockpit/promover-reserva.target}"
# The routine runner has no HOME and a minimal PATH: both come from the user running the script.
export HOME="${HOME:-$(getent passwd "$(id -un)" | cut -d: -f6)}"
NODE_BIN="$(ls -d "$HOME"/.nvm/versions/node/*/bin 2>/dev/null | sort -V | tail -1)"
export PATH="${NODE_BIN:+$NODE_BIN:}/usr/local/bin:/usr/bin:/bin:$PATH"
SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
export PROMOTE_OR_VERIFY_LIB="${PROMOTE_OR_VERIFY_LIB:-$SCRIPT_DIR/../lib/promote-or-verify.sh}"

TARGET=""
[ -r "$TARGET_FILE" ] && TARGET="$(head -n 1 "$TARGET_FILE")"
case "$TARGET" in
  /*) ;;
  *) echo "falta o caminho absoluto do script de promoção em $TARGET_FILE" >&2; exit 2 ;;
esac
[ -r "$TARGET" ] || { echo "o script indicado em $TARGET_FILE não existe ou não pode ser lido" >&2; exit 2; }
# Through bash: the target may be stored in git without the execute bit.
exec bash "$TARGET"
