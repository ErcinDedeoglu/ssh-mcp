# Sourced by check-submodules.sh. Sidecar knowledge per submodule: every mapped sidecar
# complete, its NOTES.md reviewed at the pin (drift warns), and no orphaned sidecar.
# Shares the caller shell: ROOT, FILES, ok, err, warn, SUBMODULE_PATHS, sm_status, pin_of.

# 4. Sidecar knowledge must exist per submodule, and must not be orphaned.
#    Reconcile BOTH directions: a missing sidecar hides knowledge, an orphaned
#    one describes a submodule we no longer have and will be trusted anyway.
#
#    The committed mapping preserves each repository's chosen layout. Local
#    configuration cannot silently reduce the required records at commit.
SIDECAR_LAYOUT=mapped
SIDECAR_FILES=(NOTES.md RUNBOOK.md STEERS.md HISTORY.md MEMORY.md LESSONS.md DECISIONS.md AGENTS.md)

# Resolve every sidecar path in ONE python process, then look it up in pure
# bash. The mapping is constant for the whole run, but the orphan check below
# called sidecar_dir_for once per (sidecar dir x submodule) pair, and each
# call spawned an interpreter that rebuilt a Tree from git: 100 spawns for
# 10 submodules, ~17s of a ~20s gate, growing linearly per submodule. Bash
# 3.2 has no associative arrays, so keep it as "path<TAB>dir" lines.
SIDECAR_LIST=$(python3 - "$ROOT" "$(cd "$(dirname "$0")" && pwd)" 2>/dev/null <<'PY'
import sys
sys.path.insert(0, sys.argv[2])
from knowledge_layout import Tree, resolve
tree = Tree(sys.argv[1])
for sm, base in resolve(tree)["sidecars"].items():
    print("%s\t%s" % (sm, tree.root / base))
PY
) || SIDECAR_LIST=""

sidecar_dir_for() { # $1 = submodule path
  local want=$1 _sm _sc
  while IFS=$'\t' read -r _sm _sc; do
    if [[ "$_sm" == "$want" ]]; then printf '%s\n' "$_sc"; return 0; fi
  done <<<"$SIDECAR_LIST"
  # No cached entry: fall back to the original resolution so an unmapped or
  # malformed submodule fails exactly as it did, instead of looking empty.
  python3 - "$ROOT" "$want" "$(cd "$(dirname "$0")" && pwd)" <<'PY'
import sys
sys.path.insert(0, sys.argv[3])
from knowledge_layout import Tree, resolve
tree = Tree(sys.argv[1])
print(tree.root / resolve(tree)["sidecars"][sys.argv[2]])
PY
}

ok "sidecar layout: $SIDECAR_LAYOUT (${SIDECAR_FILES[*]})"

for sm in "${SUBMODULE_PATHS[@]}"; do
  slug=${sm#/}; slug=${slug%/}; slug=${slug//\//-}
  sc=$(sidecar_dir_for "$sm")
  rel_sc=${sc#"$ROOT"/}
  missing=()
  for f in "${SIDECAR_FILES[@]}"; do
    [[ -f "$sc/$f" ]] || missing+=("$f")
  done
  if (( ${#missing[@]} )); then
    err "$rel_sc/ missing ${missing[*]} (run tooling/agent-kit/submodules.sh)"
    continue
  fi
  ok "sidecar $rel_sc/ complete"

  # Drift: compare the sidecar's reviewed-at stamp to the live pointer. Notes
  # written against an older commit are suspect, and silence here is the whole
  # failure mode — an unreviewed sidecar reads as authoritative.
  notes_file="$sc/${SIDECAR_FILES[0]}"
  stamp=$(sed -n 's/.*agent-kit:reviewed-at:[[:space:]]*\([^ ]*\)[[:space:]]*-->.*/\1/p' "$notes_file" | head -1)
  # An uninitialized submodule has no worktree to compare against. Saying the
  # pointer "moved" there would be a false claim, not a caution. Note that an
  # empty submodule dir still resolves to the SUPERPROJECT worktree, so ask
  # git submodule status (prefix '-') rather than probing the directory.
  # Drift is the stamp against the pin, which every clone shares, so it is checkable
  # for an uninitialized child too; only the commit count needs the child's objects.
  sm_state=$(sm_status "$sm")
  sm_state=${sm_state%%$'\t'*}
  pin_sha=$(pin_of "$sm")
  if [[ -z "$stamp" || "$stamp" == "unreviewed" ]]; then
    warn "$rel_sc/${SIDECAR_FILES[0]} never reviewed against the pin — read it, then submodules.sh --review $sm"
  elif [[ -z "$pin_sha" ]]; then
    ok "sidecar $slug stamped $stamp (no gitlink in the index; not comparing)"
  elif [[ "${pin_sha:0:${#stamp}}" == "$stamp" ]]; then
    ok "sidecar $slug reviewed at its pin ($stamp)"
  else
    behind='?'
    [[ "$sm_state" != "-" ]] && behind=$(git -C "$ROOT/$sm" rev-list --count "$stamp..$pin_sha" 2>/dev/null || echo '?')
    if [[ "$behind" == "?" ]]; then
      warn "sidecar $slug reviewed at $stamp, pin is ${pin_sha:0:12} — re-read, then submodules.sh --review $sm"
    else
      warn "sidecar $slug reviewed at $stamp but the pin moved +$behind commits — re-read, then submodules.sh --review $sm"
    fi
  fi
done

# Orphaned sidecars: knowledge describing something no longer in .gitmodules.
# Central directories must contain mapped sidecars. Removed beside/custom
# mappings are also rejected by the shared resolver until explicitly reviewed.
if [[ -d "${FILES:-$ROOT}/docs/submodules" ]]; then
  while IFS= read -r d; do
    [[ -z "$d" ]] && continue
    sl=$(basename "$d")
    # Physical path: Python resolves symlinks (macOS /var -> /private/var), so a
    # logical $ROOT would never equal the resolver's sidecar path.
    d="$(cd "$ROOT" && pwd -P)/docs/submodules/$sl"
    found=0
    for sm in "${SUBMODULE_PATHS[@]}"; do
      cand=$(sidecar_dir_for "$sm")
      [[ "$cand" == "$d" || "$cand" == "$d"/* ]] && { found=1; break; }
    done
    (( found )) || err "docs/submodules/$sl/ is orphaned (no such submodule in .gitmodules) — delete it or restore the submodule"
  done < <(find "${FILES:-$ROOT}/docs/submodules" -mindepth 1 -maxdepth 1 -type d 2>/dev/null || true)
fi
