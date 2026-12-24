# Sourced by check-agent-kit.sh / check.sh. The operating files' shape: required kit files,
# root and nested AGENTS.md caps, MEMORY.md caps, pointers, thin adapters, .env ignored, rule guards,
# the standing rules block.
# Shares the caller shell: ROOT, FILES, ok, err, in_submodule, SM_PRUNE, SUBMODULE_PATHS.

need() {
  if [[ -e "$FILES/$1" ]]; then ok "exists $1"; else err "missing $1"; fi
}

lines() { wc -l <"$1" | tr -d ' '; }
# At a cap the next added line fails the commit: say so before an agent spends an edit on it (an edit hook,
# instruction_caps.py, says it at write time too).
at_cap() { note "$1 is at its cap ($2): merge or move content out before adding to it"; }

# Rule guards (.agents/rule-guards.json): valid. The DSH policy applies them before each tool call.
if [[ -f "$FILES/.agents/rule-guards.json" ]]; then
  while IFS= read -r line; do
    case "$line" in fail:*) err "${line#fail: }" ;; ok:*) ok "${line#ok: }" ;; esac
  done < <(python3 "$KIT_DIR/rule_guard.py" check "$FILES" 2>&1 || true)
fi

# Standing rules: AGENTS.md's agent-kit:rules block is the pointer to rules.jsonl and repo-rules.jsonl, and both
# files are valid (standing_rules.py check names the file and line of each failure).
if [[ -f "$KIT_DIR/standing_rules.py" ]]; then
  while IFS= read -r line; do
    case "$line" in fail:*) err "${line#fail: }" ;; ok:*) ok "${line#ok: }" ;; *) [[ -n "$line" ]] && err "$line" ;; esac
  done < <(python3 "$KIT_DIR/standing_rules.py" check "$FILES" 2>&1 || true)
fi

# Release files (release_files.py, #420, G408): every file the install records list is in the commit, or every
# other checkout and clone lacks it. --index refuses a staged snapshot without one; the working-tree check names an
# untracked or missing one with its fix, and never fails for it.
if [[ -f "$KIT_DIR/release_files.py" ]]; then
  while IFS= read -r line; do
    case "$line" in fail:*) err "${line#fail: }" ;; warn:*) warn "${line#warn: }" ;; ok:*) ok "${line#ok: }" ;; esac
  done < <(if (( INDEX )); then
             env -u GIT_DIR -u GIT_WORK_TREE ${INDEX_FILE:+"GIT_INDEX_FILE=$INDEX_FILE"} python3 "$KIT_DIR/release_files.py" index "$ROOT"
           else python3 "$KIT_DIR/release_files.py" tree "$ROOT"; fi 2>&1 || true)
fi

# A clone does not copy core.hooksPath, and Husky's install changes it: say when git runs other hooks than this
# checkout's .githooks (#792). Same bytes elsewhere are the kit's too, and so are a parent's wrappers, which call it.
if (( ! INDEX )) && [[ -f "$ROOT/.githooks/pre-commit" ]] &&
   [[ "$(git -C "$ROOT" rev-parse --show-toplevel 2>/dev/null)" -ef "$ROOT" ]] &&
   [[ ! -f "$(git -C "$ROOT" rev-parse --absolute-git-dir)/parent-quality-hooks.json" ]]; then
  _hooks=$(git -C "$ROOT" config --path --get core.hooksPath 2>/dev/null || true)
  _now=${_hooks:-not set}
  _hooks=${_hooks:-$(git -C "$ROOT" rev-parse --path-format=absolute --git-common-dir 2>/dev/null || true)/hooks}
  [[ "$_hooks" == /* ]] || _hooks="$ROOT/$_hooks"
  if ! [[ "$_hooks" -ef "$ROOT/.githooks" ]] && ! { cmp -s "$_hooks/pre-commit" "$ROOT/.githooks/pre-commit" &&
     cmp -s "$_hooks/prepare-commit-msg" "$ROOT/.githooks/prepare-commit-msg"; }; then
    warn "commits here run no kit gate: core.hooksPath is $_now, not .githooks. Fix: git config core.hooksPath .githooks"
  fi
fi

need AGENTS.md
need docs/QUALITY.md
need docs/GROWTH.md
need docs/EXECUTION.md
need docs/ORCHESTRATION.md
need docs/SUBMODULES.md
need docs/PARALLEL.md
need memory/MEMORY.md
need memory/DECISIONS.md
for record in AGENTS LESSONS NOTES RUNBOOK STEERS HISTORY; do
  need "memory/$record.md"
done
need memory/templates/lesson.md
need memory/templates/pattern.md
need memory/templates/daily.md
need memory/lessons
need memory/patterns
need memory/daily

if [[ -f "$FILES/AGENTS.md" ]]; then
  # The host budget measures the repository's own text: the kit's standing-rules pointer block, marker lines
  # included, is left out here (instruction_caps.py --own, standing_rules_fit.py); the kit budget measures the
  # effective rule lines in the two JSONL files (standing_rules.py check).
  # Never the whole file's count under that name: a checkout that cannot measure the own text (a kit file missing,
  # G409) says so, and the whole count bounds the own text only from above.
  n="" why="instruction_caps.py is missing"
  if [[ -f "$KIT_DIR/instruction_caps.py" ]]; then
    own=$(python3 "$KIT_DIR/instruction_caps.py" --own "$FILES/AGENTS.md" 2>&1) && read -r n _ <<<"$own"
    why=${own%%$'\n'*}
  fi
  host="host budget, the kit's standing rules block not counted"
  if [[ "$n" =~ ^[0-9]+$ ]]; then
    if (( n > 80 )); then err "root AGENTS.md has $n lines of its own (max 80; $host)"; else ok "root AGENTS.md $n lines of its own (max 80; $host)"; fi
    if (( n == 80 )); then at_cap "root AGENTS.md" "$n/80 lines of its own; $host"; fi
  else
    n=$(lines "$FILES/AGENTS.md")
    if (( n <= 80 )); then
      ok "root AGENTS.md: $n lines in all, its own text within the 80-line cap ($host)"
    else
      warn "root AGENTS.md: its own text could not be measured (${why:0:200}); the whole file is $n lines with the kit's standing rules block, so its 80-line cap ($host) is unchecked: restore the kit's files (/agent-kit) and run check.sh again"
    fi
  fi
  if grep -qE '^## Architecture' "$FILES/AGENTS.md"; then
    err "root AGENTS.md has ## Architecture (Context Bloat)"
  else
    ok "root AGENTS.md has no architecture heading"
  fi
  if grep -q 'memory/templates/' "$FILES/AGENTS.md" && grep -q 'docs/GROWTH.md' "$FILES/AGENTS.md"; then
    ok "root AGENTS.md points at templates and GROWTH.md"
  else
    err "root AGENTS.md missing templates or GROWTH.md pointer"
  fi
  # The standing rules carry the trigger (K1): an effective rule names docs/EXECUTION.md, in the kit's words or the
  # repository's own (#728), or AGENTS.md itself does in an older layout check.sh still reads.
  rules_text=$(python3 - "$KIT_DIR" "$FILES" 2>/dev/null <<'PY'
import sys
sys.dont_write_bytecode = True
sys.path.insert(0, sys.argv[1])
try:
    import standing_rules
    print(standing_rules.Rules(sys.argv[2]).body())
except Exception:
    pass
PY
)
  if { grep -q 'docs/EXECUTION.md' "$FILES/AGENTS.md" && grep -q 'background job' "$FILES/AGENTS.md"; } || \
     [[ "$rules_text" == *docs/EXECUTION.md* ]]; then
    ok "root AGENTS.md points at execution contract and background jobs"
  else
    err "root AGENTS.md missing execution contract or background-job trigger: no standing rule names docs/EXECUTION.md (K1 does, unless tooling/agent-kit/repo-rules.jsonl overrides it)"
  fi
fi

if [[ -f "$FILES/memory/MEMORY.md" ]]; then
  n=$(lines "$FILES/memory/MEMORY.md")
  b=$(wc -c <"$FILES/memory/MEMORY.md" | tr -d ' ')
  if (( n > 200 )); then err "memory/MEMORY.md has $n lines (max 200)"; else ok "MEMORY.md $n lines"; fi
  if (( b > 25600 )); then err "memory/MEMORY.md is $b bytes (max 25600)"; else ok "MEMORY.md $b bytes"; fi
  if (( n == 200 )); then at_cap "memory/MEMORY.md" "$n/200 lines"; fi
  if (( b == 25600 )); then at_cap "memory/MEMORY.md" "$b/25600 bytes"; fi
  if grep -qi 'session start' "$FILES/memory/MEMORY.md"; then
    err "MEMORY.md tells agents to load at session start"
  else
    ok "MEMORY.md is on-demand"
  fi
fi

if [[ -f "$FILES/AGENTS.md" ]]; then
  while IFS= read -r path; do
    [[ -z "$path" ]] && continue
    path=${path%% *} # a command cell may carry flags: the pointer is its executable
    if [[ -e "$FILES/$path" ]]; then ok "pointer $path"; else err "broken pointer $path"; fi
  done < <(awk -F'`' '/\| `/{print $2}' "$FILES/AGENTS.md" | grep -E '^(docs|memory|openspec|tooling)/' || true)
fi

check_adapter() {
  local name=$1
  if [[ -L "$FILES/$name" ]]; then
    t=$(readlink "$FILES/$name")
    if [[ "$t" == AGENTS.md ]]; then ok "$name symlink"; else err "$name symlink -> $t"; fi
  elif [[ -f "$FILES/$name" ]]; then
    if grep -q 'AGENTS.md' "$FILES/$name" && [[ $(lines "$FILES/$name") -le 4 ]]; then
      ok "$name pointer"
    else
      err "$name is not a thin AGENTS.md adapter"
    fi
  fi
}

check_adapter CLAUDE.md
check_adapter GEMINI.md

# .qualityignore is the authoritative human decision that a tree is not ours to
# gate (mirrors is_ignored() in agents_chain_lib.py): exact repo-relative paths,
# trailing-slash directory names anywhere in the path, and shell-style globs.
quality_ignored() {
  local rel="$1" pat core base
  [[ -f "$FILES/.qualityignore" ]] || return 1
  base="$(basename "$rel")"
  while IFS= read -r pat; do
    core="${pat%/}"
    [[ -n "$core" ]] || continue
    if [[ "$core" == */* ]]; then
      # Path or glob pattern: match the exact file, anything under it, or the glob.
      if [[ "$rel" == "$core" || "$rel" == "$core/"* || "$rel" == $core ]]; then
        return 0
      fi
    else
      # Bare name: matches as any path component or as a basename glob.
      case "/$rel/" in
        *"/$core/"*) return 0 ;;
      esac
      if [[ "$base" == $core ]]; then
        return 0
      fi
    fi
  done < <(grep -v '^[[:space:]]*#' "$FILES/.qualityignore" | sed 's/[[:space:]]*$//' | grep -v '^$')
  return 1
}

while IFS= read -r f; do
  rel=${f#"$FILES"/}
  case "$rel" in
    CLAUDE.md|GEMINI.md) continue ;;
  esac
  in_submodule "$rel" && continue
  quality_ignored "$rel" && continue
  err "$rel is a nested adapter — CLAUDE.md and GEMINI.md exist only at the repo root and must point at AGENTS.md"
done < <(find "$FILES" -name .git -prune -o "${SM_PRUNE[@]+"${SM_PRUNE[@]}"}" \( -name CLAUDE.md -o -name GEMINI.md -o -name claude.md -o -name gemini.md \) -print 2>/dev/null)

if [[ -f "$FILES/.gitignore" ]] && grep -qxE '[[:space:]]*#[[:space:]]*agent-kit:[[:space:]]*no env ignore[[:space:]]*' "$FILES/.gitignore"; then
  ok ".gitignore: env files are the repository's own decision (# agent-kit: no env ignore)"
elif [[ -f "$FILES/.gitignore" ]] && grep -q '\.env' "$FILES/.gitignore"; then
  ok ".gitignore has .env"
else
  err ".gitignore missing .env"
fi

root_agents="$FILES/AGENTS.md"
# One process measures every nested AGENTS.md: "<lines>\t<copy of root: 1|0>\t<path>".
# A wc and a cmp per file cost ~4 s on a tree with ~1000 of them. Lines count
# newlines, as wc -l does.
while IFS=$'\t' read -r n copy f; do
  rel=${f#"$FILES"/}
  [[ "$rel" == AGENTS.md ]] && continue
  if (( n > 200 )); then err "$rel has $n lines (nested max 200)"; else ok "$rel $n lines"; fi
  if (( n == 200 )); then at_cap "$rel" "$n/200 lines"; fi
  if (( copy )); then
    err "$rel is a copy of root AGENTS.md (must be a delta)"
  fi
done < <(find "$FILES" -name .git -prune -o "${SM_PRUNE[@]+"${SM_PRUNE[@]}"}" -name AGENTS.md -print 2>/dev/null |
  python3 -c '
import os, sys
root, files = sys.argv[1], sys.argv[2]
# Belt-and-braces: SM_PRUNE already stops the walk at submodule roots, and the
# dedicated submodule gate decides ownership (a vendor file or a leak of ours).
modules = set(sys.argv[3:])
def in_submodule(rel):
    while rel:
        if rel in modules:
            return True
        rel = rel.rpartition("/")[0]
    return False
want = open(root, "rb").read() if os.path.isfile(root) else None
for path in sys.stdin.read().splitlines():
    if in_submodule(path[len(files) + 1:] if path.startswith(files + "/") else path):
        continue
    try:
        data = open(path, "rb").read()
    except OSError:
        continue
    sys.stdout.write("%d\t%d\t%s\n" % (data.count(b"\n"), int(want is not None and data == want), path))
' "$root_agents" "$FILES" "${SUBMODULE_PATHS[@]+"${SUBMODULE_PATHS[@]}"}")
