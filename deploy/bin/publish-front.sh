#!/bin/sh
# Publica o front VERSIONADO de um commit em /opt/data/z-cockpit/www (servido pelo nginx em /cockpit/app/).
# Uso (pelo runner, como zcockpit): publish-front.sh <commit-sha>
#
# Só lê o repositório com `git archive <commit>`: arquivos não commitados na árvore de trabalho nunca são
# publicados. Não usa sudo e não reinicia serviço. Não toca em www/index.html nem nos .bak.
# O runner roda como zcockpit: as pastas publicadas precisam ser desse dono. Se o script
# rodar como root, devolve o dono a zcockpit para a próxima publicação pelo runner.
# Variáveis (testes/instalação): COCKPIT_REPO (repo), COCKPIT_WWW (destino).
set -eu

REPO=${COCKPIT_REPO:-/data/git/z-one/z-cockpit}
WWW=${COCKPIT_WWW:-/opt/data/z-cockpit/www}
REV=${1:-}

case "$REV" in
  ''|*[!0-9a-f]*) echo "uso: publish-front.sh <commit-sha em hex minúsculo>" >&2; exit 2 ;;
esac
if [ "${#REV}" -lt 7 ] || [ "${#REV}" -gt 40 ]; then
  echo "commit inválido: use 7 a 40 hex minúsculos" >&2; exit 2
fi

REPO=$(cd "$REPO" && pwd -P)
# O runner lê este checkout do operador como zcockpit.
repo_git() { git -c "safe.directory=$REPO" -C "$REPO" "$@"; }

FULL=$(repo_git rev-parse --verify "${REV}^{commit}" 2>/dev/null) || {
  echo "commit não encontrado no repositório: $REV" >&2; exit 3
}
case "$FULL" in
  *[!0-9a-f]*) echo "commit resolvido inválido" >&2; exit 3 ;;
esac
if [ "${#FULL}" -ne 40 ]; then
  echo "commit resolvido inválido" >&2; exit 3
fi

# O runner grava o último marcador desta linha em deploys; imprima antes de qualquer saída verbosa.
echo "z-cockpit-deploy-commit: $FULL"

[ -d "$WWW" ] || { echo "www não existe: $WWW" >&2; exit 4; }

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

copy_tree() {
  src=$1
  rel=$2
  dst=$WWW/$rel
  [ -d "$src" ] || return 0
  if [ -e "$dst" ] && [ ! -w "$dst" ]; then
    echo "destino sem escrita: $dst (o runner publica como zcockpit)" >&2
    exit 4
  fi
  stage="$WWW/.$rel.tmp.$$"
  rm -rf "$stage"
  install -d -m 775 "$stage"
  (cd "$src" && find . -type d ! -name test ! -path '*/test/*' ! -name node_modules | sort) | while IFS= read -r d; do
    [ "$d" = "." ] || install -d -m 775 "$stage/${d#./}"
  done
  (cd "$src" && find . -type f ! -path '*/test/*' ! -name '*.bak*' ! -name '.msys*' | sort) | while IFS= read -r f; do
    install -m 644 "$src/${f#./}" "$stage/${f#./}"
  done
  rm -rf "$dst"
  mv "$stage" "$dst"
  echo "ok: $rel -> $rel/"
}

copy_tree "$TMP/src/web/app" app
copy_tree "$TMP/src/web/lib" lib
copy_tree "$TMP/src/web/login" login
copy_tree "$TMP/src/web/config" config
copy_tree "$TMP/src/web/revisao" revisao
if [ "$(id -u)" -eq 0 ]; then
  chown -R zcockpit:zcockpit "$WWW/app" "$WWW/lib" "$WWW/login" "$WWW/config" "$WWW/revisao"
fi
echo "publicado commit ${FULL} em $WWW"
