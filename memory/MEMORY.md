# MEMORY.md

Index only. Keep ≤200 lines / 25 KB. Details live in linked files. Memory is a hint — verify against code.

## How to use

- Do not load this file every session. Open it when a Pattern-Key, path, or user correction matches the task.
- Read a linked lesson only when that match holds.
- After a verified outcome, copy `templates/lesson.md` to `lessons/<domain>/<slug>.md` and index it in LESSONS.md. Unknown domain → `lessons/_unsorted/`.
- After 3 recurrences of one Pattern-Key, copy `templates/pattern.md` to `patterns/<domain>/<key>.md` and propose one AGENTS.md rule (nested if domain-only). Do not write AGENTS.md without approval.
- Daily log: `daily/<YYYY-MM-DD>/<stream>.md`, written with `tooling/agent-kit/daily.py note` (template `templates/daily.md`).
- When a lesson is wrong, mark it superseded in place or delete it. Do not leave contradictions.

## Project

- Name: ssh-mcp
- Stack: TypeScript, Node 22+, Vitest, bun
- Constraints: one binary, zero runtime dependencies; files up to 200 lines ([NOTES.md](NOTES.md))
- Open work, in order: [TODO.md](../docs/TODO.md), section "Next: 1.8.0"
- This repository is public: never write the user's server names, addresses or incidents into it
- Host key check: trust on first use, changed key refused ([SECURITY.md](../docs/SECURITY.md))

## Lessons

Read [LESSONS.md](LESSONS.md) for verified findings and [DECISIONS.md](DECISIONS.md) for consequential choices. Keep only current task-relevant pointers here; do not duplicate the detailed indexes.

## Patterns

_None yet._

## Do not store

- Secrets, tokens, .env values
- Chat transcripts or daily logs (those belong in `daily/`)
- Commands already in AGENTS.md
- Unverified guesses

<!-- agent-kit:repository-index:begin -->
- [AGENTS.md](AGENTS.md)
- [NOTES.md](NOTES.md)
- [RUNBOOK.md](RUNBOOK.md)
- [STEERS.md](STEERS.md)
- [HISTORY.md](HISTORY.md)
- [LESSONS.md](LESSONS.md)
- [DECISIONS.md](DECISIONS.md)
- [Daily evidence](daily/)
- [Lesson files](lessons/)
- [Patterns](patterns/)
- [Templates](templates/)
<!-- agent-kit:repository-index:end -->
