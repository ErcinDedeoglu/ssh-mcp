# Sourced by check-agent-kit.sh / check.sh. Submodule gates only.
# Shares the caller shell: ROOT, ok, err, note, warn, SUBMODULE_PATHS, HAS_SUBMODULES.
# ---- submodule gates ----
if (( HAS_SUBMODULES )); then
  ok "submodules: ${#SUBMODULE_PATHS[@]} declared in .gitmodules"

  # One `git submodule status` for every child, read three times below: a call per
  # child per use cost ~12 s on a 100-submodule tree. Lines are "<path>\t<prefix>\t<sha>".
  # A child missing here (one broken child can cut the batch short) is asked alone.
  SM_STATUS_TSV=$'\n'
  while IFS= read -r line; do
    [[ -z "$line" ]] && continue
    rest=${line:1}
    for sm in "${SUBMODULE_PATHS[@]}"; do
      if [[ "${rest#* }" == "$sm" || "${rest#* }" == "$sm ("* ]]; then
        SM_STATUS_TSV+="$sm"$'\t'"${line:0:1}"$'\t'"${rest%% *}"$'\n'
        break
      fi
    done
  done < <(git -C "$ROOT" submodule status 2>/dev/null || true)
  # Every gitlink's pin (the checked snapshot: the hook's index under --index), from one
  # ls-files instead of one per child per use. Lines are "<path>\t<sha>".
  SM_PIN_TSV=$'\n'
  while IFS= read -r -d '' entry; do
    [[ "$entry" == 160000\ * ]] || continue
    meta=${entry%%$'\t'*}
    meta=${meta#160000 }
    SM_PIN_TSV+="${entry#*$'\t'}"$'\t'"${meta%% *}"$'\n'
  done < <( (if (( ${INDEX:-0} )); then idx --literal-pathspecs ls-files -s -z -- "${SUBMODULE_PATHS[@]}"
             else git -C "$ROOT" --literal-pathspecs ls-files -s -z -- "${SUBMODULE_PATHS[@]}"; fi) 2>/dev/null || true)
  pin_of() { # $1 = submodule path; prints the full pinned sha, or nothing
    local r=${SM_PIN_TSV#*$'\n'"$1"$'\t'}
    [[ "$r" == "$SM_PIN_TSV" ]] && return 0
    printf '%s\n' "${r%%$'\n'*}"
  }
  sm_status() { # $1 = submodule path; prints "<prefix>\t<sha>", or nothing
    local r=${SM_STATUS_TSV#*$'\n'"$1"$'\t'} line
    if [[ "$r" != "$SM_STATUS_TSV" ]]; then
      r=${r%%$'\n'*}
      printf '%s\n' "$r"
      return 0
    fi
    line=$(git -C "$ROOT" submodule status -- "$1" 2>/dev/null | head -1 || true)
    [[ -n "$line" ]] || return 0
    line=${line%%$'\n'*}
    printf '%s\t%s\n' "${line:0:1}" "$(printf '%s' "${line:1}" | cut -d' ' -f1)"
  }

  # 1. No tracked file of ours may live inside a submodule path.
  #    The gitlink itself is mode 160000 at exactly $sm; anything deeper is ours
  #    leaking into a foreign repo.
  for sm in "${SUBMODULE_PATHS[@]}"; do
    inside=$(git -C "$ROOT" ls-files -- "$sm/" 2>/dev/null | grep -v "^$sm$" || true)
    if [[ -n "$inside" ]]; then
      err "superproject tracks files inside $sm/ (submodule must be a single gitlink): $(printf '%s' "$inside" | head -3 | tr '\n' ' ')"
    else
      ok "$sm is a single gitlink"
    fi
    for forbidden in AGENTS.md CLAUDE.md GEMINI.md docs/QUALITY.md docs/GROWTH.md memory tooling/agent-kit .githooks; do
      [[ -e "$ROOT/$sm/$forbidden" ]] || continue
      # A foreign repo is allowed its OWN AGENTS.md, hooks or docs — plenty of
      # upstreams ship them. Only OUR leak is a violation, and the test for that
      # is whether the submodule tracks it: tracked = theirs, untracked = ours.
      if git -C "$ROOT/$sm" ls-files --error-unmatch -- "$forbidden" >/dev/null 2>&1; then
        note "$sm/$forbidden is tracked upstream (the vendor's own file; not ours to remove)"
      else
        err "$sm/$forbidden is untracked inside a foreign repo — we scaffolded into a submodule; remove it and use docs/submodules/"
      fi
    done
  done

  # 2. A pointer move needs a clean child; uncommitted child work alone only warns.
  #    TRAP: `git submodule status` prefix does NOT report a dirty worktree.
  #    `+` means the checked-out COMMIT differs from the index; a submodule with
  #    uncommitted edits at the recorded commit still shows a plain space.
  #    Verified against a 42-submodule repo: `submodule status | grep -c '^+'`
  #    returned 0 while 9 submodules had real uncommitted work. So dirtiness is
  #    read from inside with `status --porcelain`, and the prefix is used only to
  #    tell uninit / conflict / pointer-moved apart.
  #    Never treat an unreadable submodule as clean — that is how this silently
  #    passed before. Distinguish clean / dirty / undeterminable.
  sub_dirty() { # 0=dirty 1=clean 2=cannot determine
    local p="$ROOT/$1"
    [[ -d "$p" ]] || return 2
    git -C "$p" rev-parse --is-inside-work-tree >/dev/null 2>&1 || return 2
    local out
    out=$(git -C "$p" status --porcelain 2>/dev/null) || return 2
    [[ -n "$out" ]] && return 0
    return 1
  }
  # 0 when this commit moves the pin. --ignore-submodules=none: submodule.<name>.ignore
  # and diff.ignoreSubmodules would otherwise hide a staged gitlink.
  pin_staged() {
    if (( ${INDEX:-0} )); then
      ! idx diff --cached --quiet --ignore-submodules=none -- "$1" 2>/dev/null
    else
      ! git -C "$ROOT" diff --cached --quiet --ignore-submodules=none -- "$1" 2>/dev/null
    fi
  }
  for smpath in "${SUBMODULE_PATHS[@]}"; do
    st=$(sm_status "$smpath")
    [[ -z "$st" ]] && continue
    prefix=${st%%$'\t'*}
    sha=${st#*$'\t'}
    case "$prefix" in
      "-") ok "submodule $smpath uninitialized (excluded)" ;;
      "U") err "submodule $smpath has merge conflicts — resolve in the superproject" ;;
      *)
        # `set -e` would abort on a bare nonzero return; capture instead.
        dirty_rc=0
        sub_dirty "$smpath" || dirty_rc=$?
        case $dirty_rc in
          # Uncommitted work inside a child is that session's work in progress, like an
          # unstaged file in the parent: the commit is judged on what it stages. Staging
          # the pointer while the child is dirty pins a commit that lacks that work.
          0) if pin_staged "$smpath"; then
               err "submodule $smpath pointer is staged while its worktree is dirty — commit inside it first if that work is yours; if not, ask its owner (never stash or discard someone else's work), or unstage the pointer"
             else
               warn "submodule $smpath has uncommitted work on $(git -C "$ROOT/$smpath" branch --show-current 2>/dev/null || echo detached) (pointer not staged; commit it in the child before moving the pin)"
             fi ;;
          2) err "cannot read submodule $smpath worktree (init it, or fix the gitlink) — refusing to assume clean" ;;
          *)
            if [[ "$prefix" == "+" ]]; then
              # A checkout off its pin is branch work, not a bump. A pin moves when staged.
              ok "submodule $smpath checked out at ${sha:0:12} on $(git -C "$ROOT/$smpath" branch --show-current 2>/dev/null || echo detached), off its pin (branch work stays in the child; stage the gitlink to move the pin)"
            else
              ok "submodule $smpath clean at ${sha:0:12}"
            fi
            ;;
        esac
        ;;
    esac
  done

  # 3. Register must exist and match .gitmodules in both directions.
  if [[ -f "${FILES:-$ROOT}/docs/SUBMODULES.md" ]]; then
    ok "exists docs/SUBMODULES.md"
    # Read only the generated block, so prose tables cannot be mistaken for rows.
    reg_block=$(awk '
      /agent-kit:submodules:begin/ { inblk=1; next }
      /agent-kit:submodules:end/   { inblk=0 }
      inblk { print }
    ' "${FILES:-$ROOT}/docs/SUBMODULES.md" 2>/dev/null || true)
    for sm in "${SUBMODULE_PATHS[@]}"; do
      row=$(printf '%s\n' "$reg_block" | grep -F "\`$sm\`" | head -1 || true)
      if [[ -z "$row" ]]; then
        err "docs/SUBMODULES.md missing row for $sm (run tooling/agent-kit/submodules.sh)"
        continue
      fi
      # Pinned SHA in the register must match reality, or the bump was not recorded.
      # A .gitmodules entry never added to the index yields no status line at all
      # (exit 1) — that is the register's `unknown` state, not a stale sha.
      # The register describes the pin (the gitlink in the index), never a checkout,
      # so a clone whose child sits on a branch is never told to move the pin there.
      actual=$(pin_of "$sm")
      actual=${actual:0:12}
      if [[ -n "$actual" ]] && ! printf '%s' "$row" | grep -qF "$actual"; then
        err "docs/SUBMODULES.md has a stale pinned sha for $sm (expected $actual) — run tooling/agent-kit/submodules.sh"
      else
        ok "register current for $sm"
      fi
    done
    # Stale rows: only inside the generated block. Scraping the whole file would
    # misread prose tables (the sidecar legend) as register rows.
    while IFS= read -r row; do
      [[ -z "$row" ]] && continue
      if ! in_submodule "$row"; then
        err "docs/SUBMODULES.md has stale row '$row' (not in .gitmodules)"
      fi
    done < <(awk '
      /agent-kit:submodules:begin/ { inblk=1; next }
      /agent-kit:submodules:end/   { inblk=0 }
      inblk && /^\| `/ { n=split($0,c,"`"); print c[2] }
    ' "${FILES:-$ROOT}/docs/SUBMODULES.md" || true)
  else
    err "submodules exist but docs/SUBMODULES.md is missing (run tooling/agent-kit/submodules.sh)"
  fi

  # 4. Sidecar knowledge per submodule: complete, reviewed at the pin, none orphaned.
  source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/check-submodule-sidecars.sh"

  # 5. Remote-tracking honesty. We never fetch here (offline gate), so any
  #    "behind" reading is only as fresh as the last fetch. Say so rather than
  #    letting it read as "up to date".
  #    Submodules normally sit on a DETACHED HEAD, so @{upstream} does not
  #    exist. Compare against the tracking branch git would use instead.
  for sm in "${SUBMODULE_PATHS[@]}"; do
    [[ -d "$ROOT/$sm" ]] || continue
    # Skip uninitialized: an empty dir resolves to the superproject, whose
    # upstream would then be misreported as the submodule's.
    st=$(sm_status "$sm")
    [[ "${st%%$'\t'*}" == "-" ]] && continue
    ref=$(git -C "$ROOT/$sm" rev-parse --abbrev-ref '@{upstream}' 2>/dev/null || true)
    if [[ -z "$ref" ]]; then
      # Detached: use the branch .gitmodules tracks, else the remote default.
      br=$(git -C "$ROOT" config -f .gitmodules --get "submodule.$sm.branch" 2>/dev/null || true)
      if [[ -n "$br" ]] && git -C "$ROOT/$sm" rev-parse --verify -q "origin/$br" >/dev/null 2>&1; then
        ref="origin/$br"
      else
        ref=$(git -C "$ROOT/$sm" symbolic-ref --short -q refs/remotes/origin/HEAD 2>/dev/null || true)
      fi
    fi
    [[ -z "$ref" ]] && continue
    git -C "$ROOT/$sm" rev-parse --verify -q "$ref" >/dev/null 2>&1 || continue
    # Measure the pin, not the checkout (which may sit on a branch).
    pin_sha=$(pin_of "$sm")
    [[ -z "$pin_sha" ]] && continue
    ahead=$(git -C "$ROOT/$sm" rev-list --count "$pin_sha..$ref" 2>/dev/null || echo '?')
    if [[ "$ahead" != "0" && "$ahead" != "?" ]]; then
      note "$sm pinned $ahead commits behind $ref as of the last fetch (this gate never fetches; a 0 here would only mean 'nothing new when you last fetched')"
    fi
  done
fi
