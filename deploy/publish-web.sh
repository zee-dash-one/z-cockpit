#!/bin/sh
# Publica os arquivos estáticos do front em /opt/data/z-cockpit/www (servidos pelo nginx em /cockpit/).
# Idempotente: copia por cima, não apaga nada, não toca em www/index.html nem nos .bak, não mexe no nginx
# nem reinicia serviço. Uso: deploy/publish-web.sh   (precisa de sudo para instalar como zcockpit)
#
#   <dist do zui>       -> www/zui/   (zui.css, zui-fonts.css, zui.js, components/, fonts/)
#                          origem: $ZUI_DIST; senão o primeiro dist/ com zui.css em
#                          /data/git/z-one/zui/dist, /data/git/z-one/z-zui/dist, packages/zui/dist
#   web/app/            -> www/app/   (sem test/)
#   web/lib/            -> www/lib/
#   web/login/          -> www/login/
#   web/config/         -> www/config/
#   web/revisao/        -> www/revisao/
set -eu

REPO=$(cd "$(dirname "$0")/.." && pwd)
WWW=${COCKPIT_WWW:-/opt/data/z-cockpit/www}
OWNER=zcockpit:zcockpit
U=${OWNER%%:*}
G=${OWNER##*:}

# copy_tree <origem> <destino>: recria as pastas (775) e instala cada arquivo (644), pulando test/ e arquivos de backup.
copy_tree() {
  src=$1
  dst=$2
  [ -d "$src" ] || { echo "falta a pasta de origem: $src" >&2; exit 1; }
  sudo install -d -m 775 -o "$U" -g "$G" "$dst"
  (cd "$src" && find . -type d ! -name test ! -path '*/test/*' ! -name node_modules | sort) | while IFS= read -r d; do
    [ "$d" = "." ] || sudo install -d -m 775 -o "$U" -g "$G" "$dst/${d#./}"
  done
  (cd "$src" && find . -type f ! -path '*/test/*' ! -name '*.bak*' ! -name '.msys*' | sort) | while IFS= read -r f; do
    sudo install -m 644 -o "$U" -g "$G" "$src/${f#./}" "$dst/${f#./}"
  done
  echo "ok: ${src#"$REPO"/} -> ${dst#"$WWW"/}/"
}

# Escolhe o dist do zui (ZUI_DIST tem prioridade e não tem fallback silencioso).
if [ -n "${ZUI_DIST:-}" ]; then
  [ -f "$ZUI_DIST/zui.css" ] || { echo "ZUI_DIST não tem zui.css: $ZUI_DIST" >&2; exit 1; }
  ZUI=$ZUI_DIST
else
  ZUI=
  for c in /data/git/z-one/zui/dist /data/git/z-one/z-zui/dist "$REPO/packages/zui/dist"; do
    if [ -f "$c/zui.css" ]; then ZUI=$c; break; fi
  done
  [ -n "$ZUI" ] || { echo "dist do zui não encontrado (defina ZUI_DIST ou crie um dist/ com zui.css em /data/git/z-one/zui, /data/git/z-one/z-zui ou packages/zui)" >&2; exit 1; }
fi
echo "zui: usando $ZUI"

[ -d "$WWW" ] || { echo "www não existe: $WWW" >&2; exit 1; }

copy_tree "$ZUI" "$WWW/zui"
# Catálogo do zui (docs/index.html do projeto zui), publicado em www/zui-docs/ com os caminhos ../dist/ trocados por ../zui/.
ZUI_DOCS="$(dirname "$ZUI")/docs"
if [ -f "$ZUI_DOCS/index.html" ]; then
  sudo install -d -m 775 -o "$U" -g "$G" "$WWW/zui-docs"
  DOCS_TMP=$(mktemp)
  sed 's#\.\./dist/#../zui/#g' "$ZUI_DOCS/index.html" > "$DOCS_TMP"
  sudo install -m 644 -o "$U" -g "$G" "$DOCS_TMP" "$WWW/zui-docs/index.html"
  rm -f "$DOCS_TMP"
  for extra in "$ZUI_DOCS"/*.json; do [ -f "$extra" ] && sudo install -m 644 -o "$U" -g "$G" "$extra" "$WWW/zui-docs/$(basename "$extra")"; done
  echo "ok: catálogo do zui -> zui-docs/"
fi
copy_tree "$REPO/web/app" "$WWW/app"
copy_tree "$REPO/web/lib" "$WWW/lib"
copy_tree "$REPO/web/login" "$WWW/login"
copy_tree "$REPO/web/config" "$WWW/config"
copy_tree "$REPO/web/revisao" "$WWW/revisao"
echo "publicado em $WWW (www/index.html e os .bak ficaram como estavam)"
