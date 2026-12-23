# Quality contract

Read before structural changes. Agent-file growth: `docs/GROWTH.md`. When a rule, budget or command here changes, change its checker in the same commit.

## Size budgets

| Artifact class | Split review | Hard maximum | Also |
|---|---:|---:|---|
| Root agent entry file | 70 lines | 80 lines | 8 KiB, 1,000 words |
| Scoped agent entry file | 120 lines | 200 lines | 12 KiB, 1,500 words |
| Handwritten production source | 200 lines | 200 lines | 48 KiB |
| Handwritten tests | 200 lines | 200 lines | 64 KiB |
| Handwritten docs | 300 lines | 600 lines | 32 KiB, 4,000 words |
| Handwritten config or schema | 300 lines | 500 lines | 48 KiB |

The first limit reached wins; comments and blank lines count. Source and tests keep the repository's own 200-line limit, stricter than the kit default, so they need no split review. `AGENTS.md` is measured without the kit's standing-rules block. Images are not measured.

- Over a hard maximum: extract by concern into a folder. Never split by line count or `part-2` names, and never squeeze formatting to fit.
- Over split review: split the file, or record a review in `quality/cohesion-reviews.json` with `path`, `sha256`, the one `concern`, and a `rationale` of 40–500 characters. Any edit voids the review; rewrite it for the new content.
- `quality/size-baseline.json` is empty. Entries need a person's approval and may only shrink.

## Root files

Only these files may sit at the repository root; everything else goes in a folder:

`.gitattributes` `.gitignore` `.prettierrc` `.qualityignore` `AGENTS.md` `CHANGELOG.md` `CONTRIBUTING.md` `LICENSE` `README.md` `bun.lock` `config.example.json` `config.schema.json` `docker-compose.test.yml` `eslint.config.js` `package.json` `tsconfig.eslint.json` `tsconfig.json` `vitest.config.e2e.ts` `vitest.config.ts`

## Rules

| Rule | Meaning | Checked by |
|---|---|---|
| `size-hard`, `size-review` | The budgets above | `.githooks/check-quality.sh`; ESLint `local/max-lines` for TypeScript |
| `no-loose-files` | The root list above | `.githooks/check-quality.sh` |
| `no-generic-names` | No file or folder in `src/`, `tests/` or `scripts/` named only utils, helpers, common, misc, shared, stuff or temp. Domain plus role is fine: `cli.helpers.ts` | `.githooks/check-quality.sh` |
| `layer-direction` | `config`, `output`, `package` ← `ssh` ← `actions` ← `tools`, `cli`. The two frontends never import each other | ESLint `no-restricted-imports` |
| `lint-types` | ESLint, Prettier and tsc pass on a commit that touches TypeScript | `.githooks/gates.d/typescript.sh` (skipped by `--no-verify`) |
| `mirror-tests` | `tests/unit/` mirrors `src/`; a move updates the test and its `vi.mock` paths | enforced-by-review |
| `one-concern` | One concern per file: a tool or command parses and formats, an action decides, `ssh/` talks to the server | enforced-by-review |
| `docs-match-code` | A doc states a protection only when code implements it; planned work goes in `docs/TODO.md` | enforced-by-review |

Accepted layout: `src/tools/`, `src/actions/`, `tests/unit/tools/` and `tests/e2e/ssh/` stay flat, one file per tool or behavior with the domain first in the name.

## Exclusions

`.qualityignore` lists paths nobody edits by hand, each with a reason. Adding one needs a person's approval. The installed kit (`tooling/agent-kit/`, the three generated `.githooks/` entry files, `.dsh/foundry/`) is skipped by the checker itself.

## Enforcement

`.githooks/commit-gates` runs the kit gates, `.githooks/check-quality.sh`, then `.githooks/gates.d/`. The quality checker judges the staged snapshot in both commit phases, so `--no-verify` does not skip it. It reads budgets and the root list from this file and fails when a control file is missing or malformed.

- Whole repository: `.githooks/check-quality.sh --all`
- Everything a commit runs: `tooling/agent-kit/check.sh --index`
