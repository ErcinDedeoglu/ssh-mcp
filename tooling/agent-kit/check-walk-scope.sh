# Sourced by check-agent-kit.sh / check.sh. What every walk skips: git submodules
# (foreign repos, read from .gitmodules), the clone's other worktrees, other repositories' clones in ignored folders and the mapped knowledge sidecars.
# Shares the caller shell: ROOT, INDEX, KIT_DIR. Defines SUBMODULE_PATHS, HAS_SUBMODULES, in_submodule,
# abs_in_submodule, SM_PRUNE, WT_PRUNE, in_worktree, KNOWLEDGE_PATHS, KNOWLEDGE_PRUNE and in_knowledge.

# Source of truth is .gitmodules (committed, readable even when uninitialized).
SUBMODULE_PATHS=()
if [[ -f "$ROOT/.gitmodules" ]]; then
  while IFS= read -r sm; do
    [[ -n "$sm" ]] && SUBMODULE_PATHS+=("${sm%/}")
  done < <(git -C "$ROOT" config -f .gitmodules --get-regexp '^submodule\..*\.path$' 2>/dev/null | cut -d' ' -f2-)
fi
HAS_SUBMODULES=0
((${#SUBMODULE_PATHS[@]})) && HAS_SUBMODULES=1

# True when $1 (repo-relative path) is a submodule root or lives under one.
# The path and each ancestor are looked up in one newline-joined set: a loop over
# every submodule per path cost ~1 s per thousand paths on a 100-submodule tree.
SUBMODULE_SET=$'\n'
for sm in "${SUBMODULE_PATHS[@]+"${SUBMODULE_PATHS[@]}"}"; do SUBMODULE_SET+="$sm"$'\n'; done
in_submodule() {
  local p=${1#./}
  p=${p%/}
  (( HAS_SUBMODULES )) || return 1
  while [[ -n "$p" ]]; do
    [[ "$SUBMODULE_SET" == *$'\n'"$p"$'\n'* ]] && return 0
    [[ "$p" == */* ]] || return 1
    p=${p%/*}
  done
  return 1
}

# Absolute-path variant for find(1) results.
abs_in_submodule() {
  local p=${1#"$ROOT"/}
  [[ "$p" == "$1" ]] && return 1
  in_submodule "$p"
}

# find(1) prune args so no walk ever descends into a foreign repo.
SM_PRUNE=()
for sm in "${SUBMODULE_PATHS[@]+"${SUBMODULE_PATHS[@]}"}"; do
  SM_PRUNE+=(-path "$ROOT/$sm" -prune -o)
done
# Linked worktrees inside the checkout (#730) and other repositories' clones in Git-ignored folders (#814) are checkouts
# of their own: every walk of the working tree skips them.
WT_SET=$'\n' WT_PRUNE=()
if (( ! INDEX )); then
  while IFS= read -r wt; do
    [[ -n "$wt" ]] || continue
    WT_SET+="$wt"$'\n'
    WT_PRUNE+=(-path "$ROOT/$(printf '%s' "$wt" | sed 's/[][*?\\]/\\&/g')" -prune -o)
  done < <(python3 - "$ROOT" "$KIT_DIR" <<'PY'
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, sys.argv[2])
from agents_chain_git import other_checkouts
print("\n".join(other_checkouts(sys.argv[1])))
PY
)
fi
SM_PRUNE+=("${WT_PRUNE[@]+"${WT_PRUNE[@]}"}")
in_worktree() {  # $1: a repo-relative path
  local p=${1%/}
  while [[ -n "$p" ]]; do
    [[ "$WT_SET" == *$'\n'"$p"$'\n'* ]] && return 0
    [[ "$p" == */* ]] || return 1
    p=${p%/*}
  done
  return 1
}
KNOWLEDGE_PATHS=()
while IFS= read -r sc; do
  [[ -n "$sc" ]] && KNOWLEDGE_PATHS+=("$sc")
done < <(python3 - "$ROOT" "$(cd "$(dirname "$0")" && pwd)" <<'PY'
import sys
sys.path.insert(0, sys.argv[2])
from knowledge_layout import Tree, resolve
from project_layout import load
try:
    tree = Tree(sys.argv[1])
    sidecars = resolve(tree)["sidecars"]
    print("\n".join([*sidecars.values(), *(p["memory"] for p in load(tree, sidecars).values())]))
except (ValueError, OSError, TypeError):
    pass  # The mandatory knowledge gate reports the error below.
PY
)
KNOWLEDGE_PRUNE=()
for sc in "${KNOWLEDGE_PATHS[@]+"${KNOWLEDGE_PATHS[@]}"}"; do
  KNOWLEDGE_PRUNE+=(-path "$ROOT/$sc" -prune -o)
done
in_knowledge() {
  local sc
  for sc in "${KNOWLEDGE_PATHS[@]+"${KNOWLEDGE_PATHS[@]}"}"; do
    [[ "$1" == "$sc" || "$1" == "$sc"/* ]] && return 0
  done
  return 1
}
