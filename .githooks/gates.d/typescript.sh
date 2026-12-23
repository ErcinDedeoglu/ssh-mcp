#!/usr/bin/env bash
# ESLint, Prettier and tsc for commits that touch TypeScript (moved here from .husky/pre-commit).
# Pre-commit only: prepare-commit-msg passes arguments. Checks only; `bun run lint:fix` repairs.
set -uo pipefail
[ $# -eq 0 ] || exit 0
cd "$(git rev-parse --show-toplevel)" || exit 1

files=()
while IFS= read -r -d '' f; do files+=("$f"); done < <(git diff --cached --name-only -z --diff-filter=ACMR -- 'src/*.ts' 'tests/*.ts')
deleted=$(git diff --cached --name-only --diff-filter=D -- 'src/*.ts' 'tests/*.ts')
[ ${#files[@]} -gt 0 ] || [ -n "$deleted" ] || exit 0

bin=node_modules/.bin
if [ ! -x "$bin/tsc" ]; then
  echo "fail: typescript gate: node_modules is missing"
  echo "→ run: bun install"
  exit 1
fi
rc=0
if [ ${#files[@]} -gt 0 ]; then
  "$bin/eslint" "${files[@]}" || { echo "fail: typescript gate: ESLint"; echo "→ run: bun run lint:fix"; rc=1; }
  "$bin/prettier" --check "${files[@]}" || { echo "fail: typescript gate: Prettier"; echo "→ run: bun run lint:fix"; rc=1; }
fi
"$bin/tsc" --noEmit -p tsconfig.eslint.json || { echo "fail: typescript gate: tsc"; echo "→ fix the type errors above"; rc=1; }
exit $rc
