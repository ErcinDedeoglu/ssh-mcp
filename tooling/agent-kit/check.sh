#!/usr/bin/env bash
# Deterministic agent-kit checker. Copied into the target repo.
# Fail closed. No network. No LLM. Its report is printed when the run ends, stdout before stderr (G489).

set -euo pipefail
export PYTHONDONTWRITEBYTECODE=1

NO_WRITE=0
INDEX=0
SCOPE=""
[[ "${AGENT_KIT_NO_WRITE:-}" == "1" ]] && NO_WRITE=1
ARGS=()
for a in "$@"; do
  if [[ "$a" == "--no-write" ]]; then
    NO_WRITE=1
  elif [[ "$a" == "--index" ]]; then
    INDEX=1
  elif [[ "$a" == "--scope=note" ]]; then
    SCOPE=note
  else
    ARGS+=("$a")
  fi
done
ROOT=$(cd "${ARGS[0]:-.}" && pwd)
fail=0

# --index checks the proposed commit, not the working tree, so another session's
# unstaged or untracked files cannot fail this commit.
# Keep the hook's index (it may be a temporary one for `commit -a`/`commit <paths>`).
INDEX_FILE=""
if (( INDEX )) && [[ -n "${GIT_INDEX_FILE:-}" ]]; then
  case "$GIT_INDEX_FILE" in
    /*) INDEX_FILE=$GIT_INDEX_FILE ;;
    *) INDEX_FILE="$PWD/$GIT_INDEX_FILE" ;;
  esac
fi

# When invoked from a git hook, GIT_DIR / GIT_INDEX_FILE / GIT_WORK_TREE point at
# the superproject and leak into `git -C <submodule>` calls, silently breaking
# submodule gates. Drop them; ROOT is already resolved.
KIT_DIR="$(cd "$(dirname "$0")" && pwd)"
# The interpreter behind a version manager's launcher (real-python.sh); without that file, the `python3` of PATH.
PYBIN="" PY_REAL="" FINDS=0; [[ ! -f "$KIT_DIR/real-python.sh" ]] || ! . "$KIT_DIR/real-python.sh" ||
  ! declare -F real_python >/dev/null || FINDS=1

# `check.sh --index` run by an agent is the commit's own verdict: gate_stamp.py record runs the commit
# dispatcher on the staged snapshot (this body, the quality checkers, the repository's .githooks/gates.d/)
# and, green, records the stamp that lets the commit skip them. One entry point, one stamp. Inside those
# gates (the dispatcher exports AGENT_KIT_NO_WRITE and passes --no-write) it is this body alone.
if (( INDEX && ! NO_WRITE )) && [[ -z "$SCOPE" && -z "${AGENT_KIT_STAMP_RECORDING:-}" ]] &&
   [[ -f "$ROOT/.githooks/commit-gates" && -f "$KIT_DIR/gate_stamp.py" ]]; then
  (( ! FINDS )) || find_python "$ROOT" || :
  exec "${PY_REAL:-python3}" "$KIT_DIR/gate_stamp.py" record --or-run -C "$ROOT"
fi

# A note-only commit (commit_scope.py: it only adds or edits daily logs and subagent memory notes) skips the
# whole-tree body: commit_scope.py check repeats the checks that read daily logs over the
# staged blobs and refuses any other commit; the knowledge gate runs as always.
if [[ "$SCOPE" == note ]]; then
  (( INDEX )) || { echo "fail: --scope=note needs --index" >&2; exit 2; }
  note_fail=0
  env -u GIT_DIR -u GIT_WORK_TREE -u GIT_PREFIX ${INDEX_FILE:+"GIT_INDEX_FILE=$INDEX_FILE"} \
    python3 "$KIT_DIR/commit_scope.py" check "$ROOT" || note_fail=1
  if (( ! note_fail )); then
    env -u GIT_DIR -u GIT_WORK_TREE -u GIT_PREFIX ${INDEX_FILE:+"GIT_INDEX_FILE=$INDEX_FILE"} \
      python3 "$KIT_DIR/knowledge-check.py" --index "$ROOT" || note_fail=1
  fi
  if (( note_fail )); then
    echo "agent-kit check failed (scope: note-only commit)" >&2
    exit 1
  fi
  echo "agent-kit check passed (scope: note-only commit)"
  exit 0
fi

unset GIT_DIR GIT_INDEX_FILE GIT_WORK_TREE GIT_PREFIX
# bash 3.2 loses a line to a full pipe when a signal comes, so the report goes to files, copied out at the end (G489).
# Traps first: the exec fails on a closed stdout or stderr; a signal ends this with 128 + its number (G494).
# A gate still running beside the checks (below) is stopped and waited for first; it ends its own git. A signal inside an
# `IFS= read` leaves IFS empty here, and the pids one word.
stop_gates() { local p IFS=$'\n'; p=$(jobs -pr); [[ -z "$p" ]] || { kill $p; wait $p; } 2>/dev/null || :; }
OUT=$(mktemp -d "${TMPDIR:-/tmp}/agent-kit-out.XXXXXX"); SNAP=""
trap 'trap "" INT TERM HUP; stop_gates; trap "exit 143" INT TERM HUP; { cat "$OUT/1" >&3; cat "$OUT/2" >&4; } 2>/dev/null || :; rm -rf "$OUT" ${SNAP:+"$SNAP"} ${PYBIN:+"$PYBIN"}' EXIT
trap 'exit 130' INT; trap 'exit 143' TERM; trap 'exit 129' HUP; exec 3>&1 4>&2 >"$OUT/1" 2>"$OUT/2"
(( ! FINDS )) || real_python "$ROOT" $( (( NO_WRITE )) && echo read)

# File-shape checks below read $FILES: the working tree, or under --index a snapshot of
# the staged kit files (instruction, memory and docs paths only; never product trees).
FILES=$ROOT
if (( INDEX )); then
  SNAP=$(mktemp -d "${TMPDIR:-/tmp}/agent-kit-index.XXXXXX")
  idx() { if [[ -n "$INDEX_FILE" ]]; then GIT_INDEX_FILE=$INDEX_FILE git -C "$ROOT" "$@"; else git -C "$ROOT" "$@"; fi; }
  idx ls-files -s -z | python3 -c '
import re, sys
keep = re.compile(r"^(memory|docs|openspec|tooling|\.github|\.agents)/|(^|/)(AGENTS|GEMINI|gemini)\.md$|^\.(gitignore|qualityignore)$")
for row in sys.stdin.buffer.read().split(b"\0"):
    if row and b"\t" in row:
        meta, path = row.split(b"\t", 1)
        name = path.decode("utf-8", "surrogateescape")
        if not meta.startswith(b"160000") and keep.search(name) and not name.startswith("tooling/agent-kit/log/"):
            sys.stdout.buffer.write(path + b"\0")
' | idx checkout-index -z --stdin --prefix="$SNAP/"
  FILES=$SNAP
fi

# The chain and the knowledge gate read only the index (or the tree) and wait for nothing below, so they run beside the
# other checks (#916). Each writes to its own files; end_gate, where its report belongs, waits for it and prints them.
end_gate() { wait "$2" || fail=1; cat "$OUT/$1.2" >&2 || fail=1; }  # its stdout, $OUT/$1.1, is the caller's
GATE_ARGS=("$ROOT"); (( INDEX )) && GATE_ARGS=(--index "$ROOT")
chain_py="$KIT_DIR/agents-chain.py"
if [[ -f "$chain_py" ]] && command -v python3 >/dev/null 2>&1; then
  env -u AGENT_KIT_CHAIN_TEST -u AGENT_KIT_CROWD_THRESHOLD -u AGENT_KIT_SKIP ${INDEX_FILE:+"GIT_INDEX_FILE=$INDEX_FILE"} \
    python3 "$chain_py" "${GATE_ARGS[@]}" >"$OUT/chain.1" 2>"$OUT/chain.2" &
  CHAIN_PID=$!
fi
env ${INDEX_FILE:+"GIT_INDEX_FILE=$INDEX_FILE"} python3 "$KIT_DIR/knowledge-check.py" "${GATE_ARGS[@]}" \
  >"$OUT/knowledge.1" 2>"$OUT/knowledge.2" &
KNOWLEDGE_PID=$!

err() { echo "fail: $*" >&2; fail=1; }
ok() { echo "ok: $*"; }
# warn: real but non-blocking. Stale vendored notes mean "re-read before you
# trust this", not "the repo is broken" — blocking would train people to bypass
# the gate. Counted and re-surfaced in STEER so it cannot be silently ignored.
warns=0
WARN_LINES=()
warn() { echo "warn: $*"; warns=$((warns+1)); WARN_LINES+=("$*"); }
# note: a fact with a caveat attached; never a verdict.
note() { echo "note: $*"; }

# Automatic upgrades switched on or off: a person's decision, so the line names them (upgrade_source.switch_note).
for _say in on off; do
  case $_say in on) _vals='on|1|true|yes' ;; *) _vals='off|0|false|no' ;; esac
  if grep -E "^[[:space:]]*auto-upgrade[[:space:]]*=[[:space:]]*($_vals)[[:space:]]*(#.*)?\$" "$FILES/tooling/agent-kit/upgrade.conf" 2>/dev/null | grep -vqE '#.*by[[:space:]]*:[[:space:]]*[^[:space:];]'; then
    warn "tooling/agent-kit/upgrade.conf: a bare \`auto-upgrade=$_say\` names nobody: only a person switches automatic upgrades on or off; ask them and record it as \`auto-upgrade=$_say  # by: <who>; why: <their words>; since: <date>\`, or remove the line"
  fi
done
# The repository's workers (docs/ORCHESTRATION.md): `workers=off`, and `worker.<role>=<agent>` naming the
# repository's own agent for a role (handover_copies.py reads them; the last line of a key counts). Said: a line that
# does nothing, an agent that is not here, and a setting init has not applied yet (the kit's block does not say it).
_agent_here() {  # a repository agent: .dsh/agents/<it>.md, in the snapshot checked (the index with --index)
  if (( INDEX )); then
    idx cat-file -e ":.dsh/agents/$1.md" 2>/dev/null
  else
    [[ -f "$ROOT/.dsh/agents/$1.md" ]]
  fi
}
_says() {  # does the kit's orchestration block in docs/ORCHESTRATION.md hold a line that starts with $1
  awk -v p="$1" '/<!-- agent-kit:orchestration:end -->/ { on = 0 } on && index($0, p) == 1 { found = 1 }
    /<!-- agent-kit:orchestration:begin -->/ { on = 1 } END { exit !found }' "$FILES/docs/ORCHESTRATION.md"
}
_workers_off=0 _map_scout="" _map_builder="" _map_reviewer=""
while IFS= read -r _line || [[ -n "$_line" ]]; do
  _line=${_line%%#*}
  [[ "$_line" == *=* ]] || continue
  _key=$(printf '%s' "${_line%%=*}" | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//')
  _val=$(printf '%s' "${_line#*=}" | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//')
  _where="tooling/agent-kit/upgrade.conf: $_key=$_val"
  case "$_key" in
    workers)
      _low=$(printf '%s' "$_val" | tr '[:upper:]' '[:lower:]')
      _workers_off=0
      if [[ "$_low" =~ ^(off|0|false|no)$ ]]; then
        _workers_off=1
      elif [[ ! "$_low" =~ ^(on|1|true|yes)$ ]]; then
        warn "$_where is neither on nor off, so the lead still hands work to the harness's general agent: write workers=off or remove the line"
      fi ;;
    worker.scout | worker.builder | worker.reviewer)
      _role=${_key#worker.}
      printf -v "_map_$_role" '%s' ""
      if [[ ! "$_val" =~ ^[A-Za-z0-9][A-Za-z0-9._-]*$ ]]; then
        warn "$_where is not a role name (letters, digits, '.', '_', '-'), so the line does nothing"
      else
        printf -v "_map_$_role" '%s' "$_val"
        if ! _agent_here "$_val"; then
          warn "$_where names no role here (no .dsh/agents/$_val.md): docs/ORCHESTRATION.md sends the lead to it for the $_role role; add the role or fix the line"
        fi
      fi ;;
    worker.*)
      warn "tooling/agent-kit/upgrade.conf: $_key: no such role (scout, builder, reviewer), so the line does nothing" ;;
  esac
done < <(cat "$FILES/tooling/agent-kit/upgrade.conf" 2>/dev/null)
_applied="is not applied yet (docs/ORCHESTRATION.md does not say it): run the agent-kit skill's init here, or let the next kit upgrade apply it"
_conf='`tooling/agent-kit/upgrade.conf`'
if [[ -f "$FILES/docs/ORCHESTRATION.md" ]]; then
  if (( _workers_off )) && ! _says "- This repository's workers: off (\`workers=off\` in $_conf)"; then
    warn "tooling/agent-kit/upgrade.conf: workers=off $_applied"
  fi
  for _role in scout builder reviewer; do
    _n="_map_$_role"
    _val=${!_n}
    if [[ -n "$_val" ]] && ! _says "- This repository's $_role: \`$_val\` (\`worker.$_role\` in $_conf)"; then
      warn "tooling/agent-kit/upgrade.conf: worker.$_role=$_val $_applied"
    fi
  done
fi
# feedback.private: read by no kit since agent-kit 1.13.11 (G209). Say so, so nobody believes it screens.
if [[ -f "$FILES/tooling/agent-kit/feedback.private" ]]; then
  warn "tooling/agent-kit/feedback.private is ignored since agent-kit 1.13.11: skill feedback carries everything but secrets (the client refuses those), the skills' maintainers' decision for every repository; nothing screens by these words: remove the file"
fi

# The checks live in part files beside this script, one concern each, sourced in this
# order into this shell (they share ROOT, FILES, INDEX, idx, ok, err, warn and note).
source "$KIT_DIR/check-walk-scope.sh"
source "$KIT_DIR/check-instruction-files.sh"
source "$KIT_DIR/check-memory-records.sh"

# Lanes (optional): a registry with settings only, one home per lane, well-formed notices.
if [[ -f "$FILES/memory/lanes/lanes.json" || -d "$FILES/memory/lanes" ]]; then
  if lanes_out=$(python3 "$KIT_DIR/lanes.py" check "$FILES" 2>&1); then
    ok "lanes: registry, homes and notices"
  else
    while IFS= read -r _l; do [[ -n "$_l" ]] && err "${_l#fail: }"; done <<<"$lanes_out"
  fi
fi

# Peer agreements (optional): one well-formed file per agreement (tooling/agent-kit/peer-guide.md).
if [[ -d "$FILES/memory/agreements" ]]; then
  if agreements_out=$(python3 "$KIT_DIR/peers.py" check "$FILES" 2>&1); then
    ok "peer agreements"
  else
    while IFS= read -r _l; do [[ -n "$_l" ]] && err "${_l#fail: }"; done <<<"$agreements_out"
  fi
fi

if [[ -f "$FILES/AGENTS.md" ]] && ! grep -q '^## MUST' "$FILES/AGENTS.md"; then
  err "AGENTS.md missing ## MUST gate"
else
  ok "AGENTS.md has ## MUST gate"
fi

source "$KIT_DIR/check-product-commands.sh"
scan_product_folders

if [[ ! -f "$chain_py" ]]; then
  err "missing $chain_py (re-run agent-kit init)"
elif ! command -v python3 >/dev/null 2>&1; then
  err "python3 required for the AGENTS.md chain gate"
else
  end_gate chain "$CHAIN_PID"
  cat "$OUT/chain.1" || fail=1
fi

source "$KIT_DIR/check-submodules.sh"
end_gate knowledge "$KNOWLEDGE_PID"
while IFS= read -r _l || [[ -n "$_l" ]]; do
  case "$_l" in warn:*) warn "${_l#warn: }" ;; ?*) echo "$_l" ;; esac
done <"$OUT/knowledge.1"

# secret_check.py says `clean` only once it read everything: anything else, nothing at all included, is no ok (G890).
_staged=(); (( INDEX )) && _staged=("$ROOT")
secrets=$(env ${INDEX_FILE:+"GIT_INDEX_FILE=$INDEX_FILE"} python3 -I -B "$KIT_DIR/secret_check.py" "$FILES" "$WT_SET" \
  ${_staged[@]+"${_staged[@]}"} || :)
if [[ "$secrets" == clean ]]; then
  ok "no secret-like patterns in kit files"
elif [[ -z "$secrets" ]]; then
  err "the secrets check did not run: $KIT_DIR/secret_check.py gave no answer (re-run agent-kit init)"
else
  while IFS= read -r _l; do err "$_l"; done <<<"$secrets"  # where, never what
fi

KIT_STATE="$ROOT/tooling/agent-kit"
file_sha() {
  local f="$ROOT/$1"
  if [[ -f "$f" ]]; then
    shasum -a 256 "$f" 2>/dev/null | awk '{print substr($1,1,16)}'
  else
    echo "missing"
  fi
}

STEER_GROWTH=none
source "$(cd "$(dirname "$0")" && pwd)/check-steer.sh"

print_steer

check_product_commands

state_line() { (( NO_WRITE )) || echo "state: $KIT_STATE/STATUS.md"; }

if (( fail )); then
  echo "agent-kit check failed" >&2
  state_line
  exit 1
fi
if (( ! INDEX && ! NO_WRITE )) && [[ -f "$ROOT/.githooks/commit-gates" ]]; then
  note "this checked the working tree; a commit also runs the quality checker and .githooks/gates.d/ on staged" \
    "files. Before claiming done, stage your change and run tooling/agent-kit/check.sh --index (every commit gate)"
fi
if (( warns )); then
  echo "agent-kit check passed with $warns warning(s):"
  printf '  ! %s\n' "${WARN_LINES[@]}"
  echo "Warnings do not block a commit. They mean a recorded fact may no longer be true — verify before relying on it."
else
  echo "agent-kit check passed"
fi
state_line
