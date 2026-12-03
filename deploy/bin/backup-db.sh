#!/bin/sh
# Backup consistente do cockpit.db, mantendo os 7 mais recentes (diário pelo z-cockpit-backup.timer,
# ou como job "backup" aprovado no cockpit). Roda como zcockpit.
set -eu
DB=${COCKPIT_DB:-/opt/data/z-cockpit/cockpit.db}
DIR=${COCKPIT_BACKUP_DIR:-/opt/data/z-cockpit/backups}
KEEP=7
umask 077
mkdir -p "$DIR"
dest="$DIR/z-cockpit-$(date +%Y%m%d-%H%M%S).db"
sqlite3 "$DB" ".backup '$dest'"
sqlite3 "$dest" "PRAGMA quick_check;" | grep -qx ok
ls -1t "$DIR"/z-cockpit-*.db 2>/dev/null | tail -n +$((KEEP + 1)) | while read -r old; do rm -f -- "$old"; done
echo "backup ok: $(basename "$dest")"
