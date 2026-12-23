# Sourced by check-agent-kit.sh / check.sh. Memory records' shape: lessons, patterns and
# daily-log names in every owner's memory, and the union-merge rule on each daily folder.
# Shares the caller shell: ROOT, FILES, KIT_DIR, INDEX, idx, ok, err.

is_forbidden_domain() {
  case "$1" in
    utils|helpers|common|misc|shared) return 0 ;;
    *) return 1 ;;
  esac
}

MEMORY_ROOTS=("$FILES/memory")
while IFS= read -r base; do
  [[ -n "$base" ]] && MEMORY_ROOTS+=("$FILES/$base")
done < <(python3 "$(cd "$(dirname "$0")" && pwd)/project_layout.py" "$ROOT" --bases 2>/dev/null)

# One process reads every lesson or pattern and names its missing markers:
# "<path>\t<marker>|<marker>..." (nothing after the tab when complete). "^..." markers must start a
# line; the rest may appear anywhere, as the grep checks they replace did. Seven
# greps per lesson cost ~1.5 s on a few hundred lessons.
missing_markers() { # $@ = markers; paths on stdin
  python3 -c '
import sys
marks = sys.argv[1:]
def name(mark):
    return mark.lstrip("^").rstrip(":")
for path in sys.stdin.read().splitlines():
    try:
        text = open(path, "rb").read().decode("utf-8", "replace")
    except OSError:
        print("%s\t%s" % (path, "|".join(name(m) for m in marks)))
        continue
    lines = text.splitlines()
    gone = []
    for m in marks:
        if m.startswith("^"):
            found = any(line.startswith(m[1:]) for line in lines)
        else:
            found = m in text
        if not found:
            gone.append(name(m))
    print("%s\t%s" % (path, "|".join(gone)))
' "$@"
}
report_missing() { # $1 = rel, $2 = "a|b"
  local rest=$2 m
  while [[ -n "$rest" ]]; do
    m=${rest%%|*}
    err "$1 missing $m"
    [[ "$rest" == *"|"* ]] && rest=${rest#*|} || rest=""
  done
}

while IFS=$'\t' read -r f missing; do
  rel=${f#"$FILES"/}
  # Parameter expansion, not basename/dirname: three processes per file add up.
  base=${f##*/}
  [[ "$base" == .gitkeep ]] && continue
  up=${f%/*}
  dir=${up##*/}
  up=${up%/*}
  parent=${up##*/}
  if [[ "$parent" != lessons ]]; then
    err "$rel must be memory/lessons/<domain>/<slug>.md"
    continue
  fi
  if is_forbidden_domain "$dir"; then
    err "$rel uses forbidden domain '$dir'"
  fi
  if [[ "$base" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2} ]]; then
    err "$rel is chronological; use a slug"
  fi
  report_missing "$rel" "$missing"
  [[ -z "$missing" ]] || err "$rel: copy memory/templates/lesson.md, which carries every section the gate requires (then paste its context block)"
done < <(for base in "${MEMORY_ROOTS[@]}"; do find "$base/lessons" "${WT_PRUNE[@]+"${WT_PRUNE[@]}"}" -type f -name '*.md' -print 2>/dev/null; done |
  missing_markers '^## Situation' '^## Decision' '^## Reasoning' '^## Outcome' '^## Lesson' 'Domain:' 'Pattern-Key:')

while IFS=$'\t' read -r f missing; do
  rel=${f#"$FILES"/}
  # Parameter expansion, not basename/dirname: three processes per file add up.
  base=${f##*/}
  [[ "$base" == .gitkeep ]] && continue
  up=${f%/*}
  dir=${up##*/}
  up=${up%/*}
  parent=${up##*/}
  if [[ "$parent" != patterns ]]; then
    err "$rel must be memory/patterns/<domain>/<key>.md"
    continue
  fi
  if is_forbidden_domain "$dir"; then
    err "$rel uses forbidden domain '$dir'"
  fi
  report_missing "$rel" "$missing"
done < <(for base in "${MEMORY_ROOTS[@]}"; do find "$base/patterns" "${WT_PRUNE[@]+"${WT_PRUNE[@]}"}" -type f -name '*.md' -print 2>/dev/null; done |
  missing_markers '^## Rule' 'Domain:')

while IFS= read -r f; do
  rel=${f#"$FILES"/}
  base=${f##*/}
  [[ "$base" == .gitkeep ]] && continue
  # One file per owner and day, or one file per work stream per day.
  if [[ ! "$rel" =~ /daily/[0-9]{4}-[0-9]{2}-[0-9]{2}\.md$ && ! "$rel" =~ /daily/[0-9]{4}-[0-9]{2}-[0-9]{2}/[a-z0-9]+(-[a-z0-9]+)*\.md$ ]]; then
    err "$rel must be memory/daily/YYYY-MM-DD.md or memory/daily/YYYY-MM-DD/<stream>.md"
  fi
done < <(for base in "${MEMORY_ROOTS[@]}"; do find "$base/daily" "${WT_PRUNE[@]+"${WT_PRUNE[@]}"}" -type f -name '*.md' -print 2>/dev/null; done)

# Parallel sessions and clones merge daily logs by union (tooling/agent-kit/parallel_files.py).
# Without the rule every two-stream day conflicts; check each owner's daily folder.
DAILY_BASES=$(python3 - "$ROOT" "$KIT_DIR" <<'PY' 2>/dev/null
import sys
sys.path.insert(0, sys.argv[2])
sys.dont_write_bytecode = True
from knowledge_layout import Tree
from parallel_files import daily_bases
tree = Tree(sys.argv[1])
print("\n".join(daily_bases(tree)))
tree.close()
PY
) || DAILY_BASES=""
# One check-attr for every owner. -z keeps paths unquoted; output triples
# (path, attribute, value) come back in input order.
ATTR_VALS=()
while IFS= read -r -d '' _p && IFS= read -r -d '' _a && IFS= read -r -d '' _v; do
  ATTR_VALS+=("$_v")
done < <(while IFS= read -r base; do [[ -n "$base" ]] && printf '%s\0' "$base/daily/2000-01-01/stream.md"; done <<<"$DAILY_BASES" |
  if (( INDEX )); then idx check-attr -z --cached --stdin merge; else git -C "$ROOT" check-attr -z --stdin merge; fi 2>/dev/null)
bases_seen=0
while IFS= read -r base; do
  [[ -z "$base" ]] && continue
  val=${ATTR_VALS[$bases_seen]-}
  bases_seen=$((bases_seen + 1))
  if [[ "$val" == union ]]; then
    ok "$base/daily/ merges by union"
  else
    err "$base/daily/ is not merge=union in .gitattributes (run python3 tooling/agent-kit/parallel_files.py .)"
  fi
done <<<"$DAILY_BASES"
(( bases_seen )) || err "cannot list daily-log owners for the union-merge check (tooling/agent-kit/parallel_files.py missing?)"
