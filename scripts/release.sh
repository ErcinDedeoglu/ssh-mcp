#!/usr/bin/env bash
# Release helper: builds dist/ and commits it into the release tag so git
# installs need no lifecycle scripts (works with bun/npm/pnpm as-is).
# The dist/ commit lives only in the tag; the branch stays clean.
#
# Usage:
#   ./scripts/release.sh patch|minor|major   # bumps, commits dist, tags, pushes
set -euo pipefail

BUMP="${1:-patch}"
BRANCH="$(git branch --show-current)"

# The commit gates ask for daily evidence with every commit
record() {
  python3 tooling/agent-kit/daily.py note --stream release --reviewed --stage --note "$1"
}

if [[ -n "$(git status --porcelain --untracked-files=no)" ]]; then
  echo "Working tree has uncommitted changes - commit first." >&2
  exit 1
fi

bun run lint
# main-nudge.test.ts runs dist/index.js, so build first
bun run build
bun run test

npm version "$BUMP" --no-git-tag-version
VERSION="v$(node -p "require('./package.json').version")"
git add package.json
record "Release $VERSION: lint, build and unit tests passed in scripts/release.sh."
git commit -m "chore: release $VERSION"
git push origin "$BRANCH"

# Tag a snapshot that includes the prebuilt dist/ (branch itself stays clean)
git checkout --detach
trap 'git checkout --quiet "$BRANCH"' EXIT
git add -f dist
record "Tag snapshot of $VERSION with the built dist/."
git commit -m "chore: include dist/ in $VERSION (git installs need no build scripts)"
git tag "$VERSION"
git push origin "refs/tags/$VERSION"

echo "Released $VERSION (dist/ committed in tag only)"
