# Repository runbook

Verified procedures for operating, developing, diagnosing, and recovering this
repository. Root AGENTS.md keeps the command index; link it rather than copying it.
Record prerequisites, working directory, expected result, verification date, and
evidence. Commands not executed and observed stay `UNVERIFIED`.

## Procedures

| Task | Procedure or canonical pointer | Status | Evidence |
|------|--------------------------------|--------|----------|
| Lint, build, unit tests | `bun run lint`, `bun run build`, `bun run test`, in that order | VERIFIED 2026-12-23 | 754 tests passed; [daily](daily/2026-12-23/agent-kit-setup.md) |
| SSH end-to-end tests | `SHARDS=4 bun run test:e2e`; needs Docker and free ports 2222-5224; removes its containers | VERIFIED 2026-12-23 | 4 of 4 shards passed in 101 s |
| Release | `scripts/release.sh patch`, `minor` or `major` | UNVERIFIED | Not run; its build step now precedes the tests |

## Recovery

No recovery procedure verified yet. Record the failure condition, recovery steps,
and the check proving recovery when one is actually exercised.
