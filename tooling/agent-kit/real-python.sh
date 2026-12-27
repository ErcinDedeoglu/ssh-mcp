#!/usr/bin/env bash
# The interpreter behind `python3`, first on PATH for one run. Sourced by init.sh, check.sh and .githooks/commit-gates,
# which go on with the `python3` they have when this file is missing or anything in it fails.
# A version manager's launcher (pyenv, asdf) adds ~0.1 s to every start, and a run starts dozens. `real_python ROOT` asks
# it once, in the repository, and puts a one-line wrapper first on PATH (never a symlink: a virtualenv's interpreter must
# keep its own path). PYBIN is the wrapper's folder, for the caller to remove when it ends, or empty. `find_python ROOT`
# only sets PY_REAL, the interpreter. The answer is kept in the git dir under what picks one: an active virtualenv,
# .python-version, .tool-versions (above it and the person's own too), their variables and the path of the python3 on
# PATH, not what that links to (finding out would start a program more: after such a link moves, delete the record). With
# `read` as the second argument neither writes that record. Safe under `set -eu` and bash 3.2.
# A kept answer is used only when that program, asked, names itself as Python's own path: a stale or damaged record runs no
# gate with another program. It is no guard against a deliberate fake, which needs write access to the clone's git folder.

find_python() {
  local root=$1 mode=${2:-write} key cache dir=$1 file text="" kept="" files
  PY_REAL=
  key="${VIRTUAL_ENV:-}|${PYENV_VERSION:-}|${ASDF_PYTHON_VERSION:-}|$(command -v python3 || :)"
  set -- "${PYENV_ROOT:-${HOME:-}/.pyenv}/version" "${HOME:-}/.tool-versions"
  while [ -n "$dir" ]; do  # a launcher also reads the folders above the repository
    set -- "$@" "$dir/.python-version" "$dir/.tool-versions"
    case "$dir" in */*) dir=${dir%/*} ;; *) dir= ;; esac
  done
  # Only a regular file is opened, and 4 KB of it read: a repository can hold a link to a device, which never ends, and
  # opening a FIFO waits. What is left out is in the key by its name.
  files=()
  for file in "$@"; do
    if [ -f "$file" ]; then files[${#files[@]}]=$file; key="$key|$file"
    elif [ -e "$file" ]; then key="$key|no file: $file"; fi
  done
  if [ "${#files[@]}" -gt 0 ]; then
    text=$(head -c 4096 "${files[@]}" 2>/dev/null </dev/null | LC_ALL=C tr '\000-\037\177' ' ') || :
  fi
  key="$key|$text"
  key=${key//$'\n'/ }
  cache=$(git -C "$root" rev-parse --git-common-dir 2>/dev/null) || cache=
  case "$cache" in ""|/*) ;; *) cache="$root/$cache" ;; esac
  if [ -n "$cache" ] && [ -d "$cache" ]; then cache="$cache/agent-kit/python"; else cache=; fi
  [ "$(LC_ALL=C; echo "${#text}")" -lt 4096 ] || cache=  # a file may go on past what was read: no answer is kept
  if [ -n "$cache" ] && [ -f "$cache" ]; then
    { IFS= read -r kept && IFS= read -r PY_REAL; } 2>/dev/null <"$cache" || PY_REAL=
    case "$PY_REAL" in /*) ;; *) PY_REAL= ;; esac
    if [ -n "$PY_REAL" ] && [ "$kept" = "$key" ] &&
       [ "$("$PY_REAL" -c 'import sys; print(sys.executable)' 2>/dev/null </dev/null)" = "$PY_REAL" ]; then return 0; fi
  fi
  PY_REAL=$(cd "$root" 2>/dev/null && python3 -c 'import sys; print(sys.executable)' 2>/dev/null </dev/null) || PY_REAL=
  case "$PY_REAL" in /*) [ -x "$PY_REAL" ] || PY_REAL= ;; *) PY_REAL= ;; esac
  [ -n "$PY_REAL" ] || return 1
  if [ "$mode" != read ] && [ -n "$cache" ] && mkdir -p "${cache%/*}" 2>/dev/null; then
    { printf '%s\n%s\n' "$key" "$PY_REAL" > "$cache.$$" && mv -f "$cache.$$" "$cache"; } 2>/dev/null ||
      rm -f "$cache.$$" 2>/dev/null || :
  fi
  return 0
}

real_python() {
  PYBIN=
  case "$(command -v python3 || :)" in ""|*/agent-kit-py.*/python3) return 0 ;; esac  # none, or a caller's wrapper
  find_python "$@" || return 0
  case "$PY_REAL" in *[\"\$\`\\]*) return 0 ;; esac  # the wrapper quotes the path
  PYBIN=$(mktemp -d "${TMPDIR:-/tmp}/agent-kit-py.XXXXXX" 2>/dev/null) || { PYBIN=; return 0; }
  if { printf '#!/bin/sh\nexec "%s" "$@"\n' "$PY_REAL" > "$PYBIN/python3" && chmod +x "$PYBIN/python3" &&
       "$PYBIN/python3" -c pass </dev/null; } >/dev/null 2>&1; then  # a noexec temp folder is found here
    PATH="$PYBIN:$PATH"
    export PATH
  else
    rm -rf "$PYBIN" || :
    PYBIN=
  fi
}
