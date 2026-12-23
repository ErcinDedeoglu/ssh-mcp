# Sourced by check-agent-kit.sh / check.sh. Product folders and the command-discovery check:
# once product folders exist, AGENTS.md names one real command (or trivial.md opts out).
# Shares the caller shell: ROOT, INDEX, idx, ok, err, in_submodule, SM_PRUNE, KNOWLEDGE_PRUNE.
# Defines scan_product_folders (sets HAS_PRODUCT), first_real_command_row and check_product_commands.

kit_dir() {
  case "$1" in
    docs|memory|openspec|tooling|.github|.git|.opencode|.claude|.githooks|node_modules|dist|build) return 0 ;;
  esac
  # Quality control dir: control data, not product. Only a control dir once
  # its contract exists — a product folder could legitimately be named quality/.
  [[ "$1" == quality && -f "$ROOT/docs/QUALITY.md" ]] && return 0
  return 1
}

scan_product_folders() {
  HAS_PRODUCT=0
  shopt -s nullglob
  for d in "$ROOT"/*/; do
    name=$(basename "$d")
    if kit_dir "$name"; then continue; fi
    # A submodule root is vendored, not product. It never needs a nested AGENTS.md.
    if in_submodule "$name"; then
      ok "$name/ is a submodule (vendored; not product)"
      continue
    fi
    if in_worktree "$name"; then
      ok "$name/ is a linked worktree (not product)"
      continue
    fi
    # Deliberately ignored: the user already declared this untracked. Ignored trees
    # are not ours to gate — flagging them would punish a documented decision
    # (build output, local-dev bridges into a real submodule elsewhere).
    if git -C "$ROOT" check-ignore -q "$name" 2>/dev/null; then
      ok "$name/ is gitignored (not product)"
      continue
    fi
    # A symlink is a bridge, not a tree. Its target is gated wherever it really
    # lives; treating the link as a clone would double-report it.
    if [[ -L "${d%/}" ]]; then
      ok "$name/ is a symlink (bridge; gated at its target)"
      continue
    fi
    # A foreign repo not declared in .gitmodules. One unambiguous error: do not
    # tell the agent to scaffold into it.
    # Under --index only trees with staged files are in this commit's scope.
    if (( INDEX )) && [[ -z "$(idx ls-files -- "$name" | head -1)" ]]; then
      continue
    fi
    if [[ -e "$d/.git" ]]; then
      err "$name/ contains .git but is not in .gitmodules (stray clone — add it as a submodule, or gitignore it; do not scaffold into it)"
      continue
    fi
    # Count real product files only. Sidecar trees (`<submodule>.agent/`) are
    # kit-owned knowledge ABOUT a vendored repo, so a folder holding nothing but a
    # submodule and its sidecar is vendored, not product, and must not be told to
    # grow an AGENTS.md.
    # Judged by what it prints: find's own status (SIGPIPE, an unreadable folder) would hide a product folder (pipefail).
    if [[ -n "$(find "$d" "${SM_PRUNE[@]+"${SM_PRUNE[@]}"}" "${KNOWLEDGE_PRUNE[@]+"${KNOWLEDGE_PRUNE[@]}"}" -name '*.agent' -prune -o \
        -type f ! -name .gitkeep -print 2>/dev/null | head -1)" ]]; then
      HAS_PRODUCT=1
    fi
  done
  shopt -u nullglob
}

# The AGENTS.md command rows the check reads: a row counts when its first cell is one of these names (any case) and
# its second cell holds a command: not empty, not `n/a` (a reason after it is still n/a), not the kit's own check.sh.
# assets/AGENTS.md writes Install, Dev, Test, Lint, Typecheck and Build; the others are names repositories give them.
COMMAND_ROW_NAMES="Install|Setup|Set up|Bootstrap|Dependencies|Deps|Dev|Develop|Run|Start|Serve|Dev server|Test|Tests|Unit test|Unit tests|Test suite|Integration tests|E2E|E2E tests|Lint|Linting|Format|Formatting|Lint and format|Lint & format|Lint/format|Format and lint|Style|Typecheck|Type check|Type-check|Types|Type checking|Typing|Build|Compile|Package|Bundle"

# The name (lowercase) of the first row in AGENTS.md ($1) that holds a real command; nothing when none does.
first_real_command_row() {
  awk -F'|' -v names="$COMMAND_ROW_NAMES" '
    BEGIN { n = split(tolower(names), list, "|"); for (i = 1; i <= n; i++) known[list[i]] = 1 }
    /^[ \t]*\|/ {
      name = tolower($2); value = $3; bare = tolower($3)
      gsub(/[`*]/, "", name); gsub(/^[ \t]+|[ \t]+$/, "", name); gsub(/[ \t]+/, " ", name)
      gsub(/^[ \t]+|[ \t]+$/, "", value); gsub(/[` \t]/, "", bare)
      if (!(name in known) || value == "" || bare ~ /^n\/a($|\()/ || value ~ /check\.sh|\{\{/) next
      print name
      exit
    }' "$1" 2>/dev/null || true
}

check_product_commands() {
  trivial=0
  if [[ -f "$ROOT/tooling/agent-kit/trivial.md" ]]; then
    tn=$(wc -c <"$ROOT/tooling/agent-kit/trivial.md" | tr -d ' ')
    if (( tn >= 40 )); then
      trivial=1
      ok "trivial.md opt-out present"
    else
      err "tooling/agent-kit/trivial.md too short (need ≥40 chars)"
    fi
  fi

  # The knowledge gate requires changed evidence and distillation review.
  # Do not force invented lessons or duplicate root logs for sidecar-only work.
  # trivial.md only exempts the command-discovery check below, never knowledge.
  if (( trivial == 0 )); then
    if (( HAS_PRODUCT )); then
      real_row=$(first_real_command_row "$ROOT/AGENTS.md")
      if [[ -n "$real_row" ]]; then
        ok "at least one real command (AGENTS.md row: $real_row)"
      else
        err "product folders exist but no AGENTS.md command row holds a real command: fill one (rows read, any case: ${COMMAND_ROW_NAMES//|/, }; \`n/a\` with or without a reason is no command) or write tooling/agent-kit/trivial.md"
      fi
    fi
  fi
}
