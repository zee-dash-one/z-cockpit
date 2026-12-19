#!/bin/sh
# Instala o código VERSIONADO de um commit em /opt/z-cockpit/app e reinicia z-cockpit.service.
# Uso (pelo runner, como zcockpit, com alvo de deploy `revision: true`): deploy.sh <commit-sha>
#
# Instalação e reinício no mesmo fluxo. Só lê o repositório com `git archive <commit>` (nada da árvore de
# trabalho) e só copia os diretórios/arquivos do app. Requer escrita em /opt/z-cockpit/app (ReadWritePaths da
# unidade do runner, decisão do Hil) e permissão polkit para reiniciar z-cockpit.service.
set -eu

REPO=${COCKPIT_REPO:-/data/git/z-one/z-cockpit}
APP=${COCKPIT_APP_DIR:-/opt/z-cockpit/app}
SYSTEMCTL=${COCKPIT_SYSTEMCTL:-/usr/bin/systemctl}
REV=${1:-}

case "$REV" in
  ''|*[!0-9a-f]*) echo "uso: deploy.sh <commit-sha em hex minúsculo>" >&2; exit 2 ;;
esac
if [ "${#REV}" -lt 7 ] || [ "${#REV}" -gt 40 ]; then
  echo "commit inválido: use 7 a 40 hex minúsculos" >&2; exit 2
fi

REPO=$(cd "$REPO" && pwd -P)
# O runner lê este checkout do operador como zcockpit.
repo_git() { git -c "safe.directory=$REPO" -C "$REPO" "$@"; }

FULL=$(repo_git rev-parse --verify "${REV}^{commit}" 2>/dev/null) || {
  _lib="${PROMOTE_OR_VERIFY_LIB:-/opt/z-cockpit/lib/promote-or-verify.sh}"
  [ -f "$_lib" ] || _lib="/data/git/z-one/z-cockpit/deploy/lib/promote-or-verify.sh"
  if [ -f "$_lib" ]; then
    # shellcheck source=/dev/null
    . "$_lib"
    git_cockpit_repair_empty_objects "$REPO"
    FULL=$(repo_git rev-parse --verify "${REV}^{commit}" 2>/dev/null) || true
  fi
  [ -n "$FULL" ] || { echo "commit não encontrado no repositório: $REV" >&2; exit 3; }
}
case "$FULL" in
  *[!0-9a-f]*) echo "commit resolvido inválido" >&2; exit 3 ;;
esac
if [ "${#FULL}" -ne 40 ]; then
  echo "commit resolvido inválido" >&2; exit 3
fi

# Primeiro 1 MB da saída guarda o marcador; imprima antes de copiar/reiniciar.
echo "z-cockpit-deploy-commit: $FULL"

[ -d "$APP" ] || { echo "app não existe: $APP" >&2; exit 4; }

TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT INT TERM
mkdir -p "$TMP/src"
if ! repo_git archive --format=tar "$FULL" > "$TMP/commit.tar"; then
  echo "não foi possível arquivar o commit $FULL" >&2; exit 4
fi
# GNU tar quebra com RestrictSUIDSGID=yes (openat2 ENOSYS). Extrai com Python.
EXTRACT=""
for cand in \
  "$(dirname "$0")/../lib/extract-tar.py" \
  "/opt/z-cockpit/lib/extract-tar.py" \
  "/data/git/z-one/z-cockpit/deploy/lib/extract-tar.py"
do
  [ -f "$cand" ] && EXTRACT=$cand && break
done
[ -n "$EXTRACT" ] || { echo "extrator ausente: extract-tar.py" >&2; exit 4; }
if ! python3 "$EXTRACT" "$TMP/commit.tar" "$TMP/src"; then
  echo "não foi possível extrair o commit $FULL" >&2; exit 4
fi
SRC="$TMP/src"
for d in server db zk web; do
  [ -d "$SRC/$d" ] || continue
  if [ -e "$APP/$d" ] && [ ! -w "$APP/$d" ]; then
    echo "destino sem escrita: $APP/$d (o runner instala como zcockpit)" >&2
    exit 4
  fi
  stage="$APP/.$d.tmp.$$"
  rm -rf "$stage"
  install -d -m 775 "$stage"
  (cd "$SRC" && find "./$d" -type d ! -path '*/__pycache__*' ! -path '*/test*' | sort) | while IFS= read -r rel; do
    install -d -m 775 "$stage/${rel#./$d/}"
  done
  (cd "$SRC" && find "./$d" -type f ! -path '*/__pycache__/*' ! -name '*.pyc' ! -path '*/test*' | sort) | while IFS= read -r rel; do
    install -m 664 "$SRC/${rel#./}" "$stage/${rel#./$d/}"
  done
  # Troca por rename. `rm -rf` no diretório vivo apaga o código e, se um arquivo
  # de outro dono impedir a remoção, o app fica sem server/ e o runner para.
  old="$APP/.$d.old.$$"
  rm -rf "$old"
  if [ -e "$APP/$d" ]; then
    mv "$APP/$d" "$old"
  fi
  if ! mv "$stage" "$APP/$d"; then
    [ -e "$old" ] && mv "$old" "$APP/$d"
    echo "não foi possível instalar $APP/$d" >&2
    exit 4
  fi
  if [ -e "$old" ] && ! rm -rf "$old"; then
    echo "aviso: árvore anterior ficou em $old" >&2
  fi
done
for f in requirements.txt AGENTS.md README.md .env.example .gitignore; do
  [ -f "$SRC/$f" ] && install -m 664 "$SRC/$f" "$APP/$f"
done
if [ "$(id -u)" -eq 0 ]; then
  for p in server db zk web requirements.txt AGENTS.md README.md .env.example .gitignore; do
    [ -e "$APP/$p" ] && chown -R zcockpit:zcockpit "$APP/$p"
  done
fi
echo "código instalado: $FULL -> $APP"

"$SYSTEMCTL" restart z-cockpit.service
echo "z-cockpit.service reiniciado"
