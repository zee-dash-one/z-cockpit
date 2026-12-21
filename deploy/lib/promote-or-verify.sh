# shellcheck shell=bash
# Padrão cockpit para rotinas de promoção (script_zcron / deploy por script).
# Contrato: promover o alvo desejado (árvore em origin/main:relpath) ou provar que já está em produção.
# Exit 0 se não há pendência ou se produção confere; exit 1 só com pendência real sem conseguir promover.
#
# Uso (no script do projeto):
#   . "$(promote_or_verify_lib_path)"   # ou export PROMOTE_OR_VERIFY_LIB=...
#   promote_git_prepare "$RAIZ" "$REL" "$ESTADO/ultima-arvore" || exit $?
#   conferir_producao   # obrigatório quando PROMOTE_SKIP=already
#   # se PROMOTE_SKIP=vazio e PROMOTE_TREE setado → rodar pipeline e gravar ultima-arvore
#
# Variáveis de saída: PROMOTE_TREE (hash da árvore a promover), PROMOTE_SKIP (already|clean|branch|"").

promote_or_verify_lib_path() {
  if [ -n "${PROMOTE_OR_VERIFY_LIB:-}" ] && [ -f "$PROMOTE_OR_VERIFY_LIB" ]; then
    printf '%s\n' "$PROMOTE_OR_VERIFY_LIB"
    return 0
  fi
  for _p in /opt/z-cockpit/lib/promote-or-verify.sh \
    /data/git/z-one/z-cockpit/deploy/lib/promote-or-verify.sh; do
    if [ -f "$_p" ]; then
      printf '%s\n' "$_p"
      return 0
    fi
  done
  return 1
}

promote_or_verify_load() {
  # shellcheck disable=SC1090
  . "$(promote_or_verify_lib_path)"
}

git_cockpit_empty_object_error() {
  grep -qE 'object file .* is empty|is empty error: object file|bad object|corrupt' <<<"${1:-}"
}

git_cockpit_repair_empty_objects() {
  local repo="$1"
  find "$repo/.git/objects" -type f -empty -delete 2>/dev/null || true
}

_git_cockpit_run() {
  local repo="$1" _errvar="$2"
  shift 2
  local _err _code
  _err="$(git -C "$repo" "$@" 2>&1)" || _code=$?
  printf -v "$_errvar" '%s' "$_err"
  return "${_code:-0}"
}

_git_cockpit_tree_at() {
  local repo="$1" refspec="$2" _errvar="$3"
  if _git_cockpit_run "$repo" "$_errvar" rev-parse "$refspec"; then
    git -C "$repo" rev-parse "$refspec"
    return 0
  fi
  return 1
}

promote_git_fetch() {
  local repo="$1" remote="${2:-origin}" branch="${3:-main}"
  local _err=""
  if _git_cockpit_run "$repo" _err fetch -q "$remote" "$branch"; then
    return 0
  fi
  if git_cockpit_empty_object_error "$_err"; then
    git_cockpit_repair_empty_objects "$repo"
    _err=""
    if _git_cockpit_run "$repo" _err fetch -q "$remote" "$branch"; then
      return 0
    fi
  fi
  printf '%s' "$_err"
  return 1
}

# Define PROMOTE_TREE e PROMOTE_SKIP. Exit 1 se há pendência e não dá para promover com segurança.
# $4 = função shell (nome) chamada antes de exit 0 quando PROMOTE_SKIP=already (ex.: conferir_producao).
promote_git_prepare() {
  local repo="$1" relpath="$2" state_file="$3" verify_fn="${4:-}"
  local remote="${5:-origin}" branch="${6:-main}"
  local ultima refspec origin_tree head_tree err="" PROMOTE_PENDING=0

  PROMOTE_TREE=""
  PROMOTE_SKIP=""

  ultima="$(cat "$state_file" 2>/dev/null || true)"
  refspec="$remote/$branch:${relpath}"

  err="$(promote_git_fetch "$repo" "$remote" "$branch" || true)"
  if [ -n "$err" ]; then
    origin_tree=""
    if _git_cockpit_tree_at "$repo" "$refspec" err >/dev/null; then
      origin_tree="$(_git_cockpit_tree_at "$repo" "$refspec" err)"
    fi
    if [ -n "$origin_tree" ] && [ -n "$ultima" ] && [ "$origin_tree" = "$ultima" ]; then
      PROMOTE_SKIP="already"
      [ -n "$verify_fn" ] && "$verify_fn" || return 1
      return 0
    fi
    if git_cockpit_empty_object_error "$err"; then
      echo "git corrompido (objeto vazio) e promoção pendente ou estado incerto: $err" >&2
      return 1
    fi
    echo "git fetch falhou: $err" >&2
    return 1
  fi

  cd "$repo"

  origin_tree=""
  if ! origin_tree="$(_git_cockpit_tree_at "$repo" "$refspec" err)"; then
    if git_cockpit_empty_object_error "$err" && [ -n "$ultima" ]; then
      echo "git corrompido ao ler $refspec: $err" >&2
      return 1
    fi
    echo "git rev-parse $refspec falhou: $err" >&2
    return 1
  fi

  if [ "$origin_tree" = "$ultima" ]; then
    PROMOTE_SKIP="clean"
    return 0
  fi
  local cur_branch
  cur_branch="$(git branch --show-current 2>/dev/null || true)"
  if [ "$cur_branch" != "$branch" ]; then
    echo "repo fora da branch $branch (em $cur_branch); promoção pendente em $refspec ($origin_tree)" >&2
    return 1
  fi

  head_tree=""
  if ! head_tree="$(_git_cockpit_tree_at "$repo" "HEAD:${relpath}" err 2>/dev/null)"; then
    if git_cockpit_empty_object_error "$err" && [ -n "$ultima" ] && [ "$origin_tree" = "$ultima" ]; then
      PROMOTE_SKIP="already"
      [ -n "$verify_fn" ] && "$verify_fn" || return 1
      return 0
    fi
    if git_cockpit_empty_object_error "$err"; then
      echo "git local corrompido; pendência em origin ($origin_tree) não promovida: $err" >&2
      return 1
    fi
    echo "git rev-parse HEAD:${relpath} falhou: $err" >&2
    return 1
  fi

  local head_rev origin_rev
  head_rev="$(git rev-parse HEAD 2>/dev/null || true)"
  origin_rev="$(git rev-parse "$remote/$branch" 2>/dev/null || true)"
  if [ -n "$head_rev" ] && [ -n "$origin_rev" ] && [ "$head_rev" != "$origin_rev" ]; then
    if [ "$origin_tree" = "$ultima" ]; then
      PROMOTE_SKIP="already"
      [ -n "$verify_fn" ] && "$verify_fn" || return 1
      return 0
    fi
    echo "main local ($head_rev) diferente de $remote/$branch ($origin_rev); promoção pendente ($origin_tree)" >&2
    return 1
  fi

  if [ -n "$(git status --porcelain -- "$relpath" 2>/dev/null || true)" ]; then
    echo "arquivos soltos em $relpath; promoção pendente ($origin_tree)" >&2
    return 1
  fi

  if [ "$head_tree" != "$origin_tree" ]; then
    echo "árvore HEAD do app difere de $refspec; sincronize antes de promover" >&2
    return 1
  fi

  PROMOTE_TREE="$origin_tree"
  return 0
}