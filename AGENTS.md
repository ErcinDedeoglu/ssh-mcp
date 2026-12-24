# AGENTS.md

ssh-mcp: one binary, two frontends (MCP stdio server and CLI) over shared actions.

**Precedence:** closest `AGENTS.md` wins. Explicit user prompts override files.

## Chain

- Up: (root)
- Down: `src/AGENTS.md`
- Down: `tests/e2e/ssh/AGENTS.md`
- Down: `tests/unit/AGENTS.md`
- Down: `memory/AGENTS.md`

## Commands

| Task | Command |
|------|---------|
| Install | `bun install` |
| Dev | n/a |
| Build | `bun run build` |
| Test | `bun run test` (build first: one test runs `dist/index.js`) |
| E2E | `SHARDS=4 bun run test:e2e` (needs Docker) |
| Lint | `bun run lint` (ESLint, Prettier, tsc) |
| Typecheck | `bun run typecheck` |
| Agent kit | `tooling/agent-kit/check.sh` |

## Pointers

| Need | Read |
|------|------|
| Source map | `src/AGENTS.md` |
| Quality | `docs/QUALITY.md` |
| Growth | `docs/GROWTH.md` |
| Security status | `docs/SECURITY.md` |
| Install report | `tooling/agent-kit/INSTALL.md` |
| Submodules | `docs/SUBMODULES.md` |
| Repository knowledge | `memory/AGENTS.md` → `memory/MEMORY.md` |
| Templates | `memory/templates/` |
| Lessons | `memory/lessons/` |
| Specs | `openspec/specs/`, `openspec/changes/` |

## MUST

1. A product folder at the crowd threshold has its own `AGENTS.md` before more files there. `## Chain` links up and down.
2. See K3 in the standing rules.
3. Capture daily evidence; distill LESSONS/DECISIONS/MEMORY before handoff (`memory/AGENTS.md`).
4. Relative imports end in `.js`, in TypeScript too (ES modules).
5. Send every user-facing error through `sanitizeError()` (`src/output/redaction.ts`).

## Standing rules

<!-- agent-kit:rules:begin -->
The standing rules are in `tooling/agent-kit/rules.jsonl` (the kit's) and `tooling/agent-kit/repo-rules.jsonl` (this repository's): read both and follow every rule. This repository's agent maintains the second: it records the person's standing wishes there at once (K11). Foundry's reviewed path may change it too. Skills: `.agents/skills/INDEX.md`.
<!-- agent-kit:rules:end -->

## Memory loop

1. Capture: K7 and K8 in the standing rules. One stream per work item; parallel work: `docs/PARALLEL.md`.
2. Distill → LESSONS/DECISIONS/MEMORY. Verification ≠ merge/deployment. Bodies: `memory/lessons/<domain>/`.
3. After 3 recurrences of one Pattern-Key → copy `memory/templates/pattern.md`; propose one rule here; wait for approval.
4. Prune stale entries; stale is worse than missing.

Quality contract: `docs/QUALITY.md` — read before structural changes.
Growth contract: `docs/GROWTH.md` — crowd threshold is 8; `## Chain` links up and down.
