# Repository runbook

Verified procedures for operating, developing, diagnosing, and recovering this
repository. Root AGENTS.md keeps the command index; link it rather than copying it.
Record prerequisites, working directory, expected result, verification date, and
evidence. Commands not executed and observed stay `UNVERIFIED`.

## Procedures

| Task | Procedure or canonical pointer | Status | Evidence |
|------|--------------------------------|--------|----------|
| Lint, build, unit tests | `bun run lint`, `bun run build`, `bun run test`, in that order | VERIFIED 2026-12-26 | 818 tests passed; [daily](daily/2026-12-26/shell-exit.md) |
| SSH end-to-end tests | `SHARDS=4 bun run test:e2e`; needs Docker and free ports 2222-5224; removes its containers | VERIFIED 2026-12-23 | 4 of 4 shards passed in 101 s |
| Release | `scripts/release.sh patch`, `minor` or `major`, from a clean `v1.0` with green CI. Move the changelog entries under the new version first. The pushed `v*` tag publishes to npm at once; npm listed the version about two minutes after the job | VERIFIED 2026-12-25 | v1.7.0, v1.7.1, v1.7.2; [daily](daily/2026-12-25/release.md) |
| Check a release | Wait until npm lists it, `ssh-mcp update`, then test the installed copy against a throwaway sshd: `PORT_BASE=7 docker compose -f docker-compose.test.yml -p <name> up -d --wait`, a temporary `HOME` and `SSH_MCP_CONFIG` | VERIFIED 2026-12-26 | Found nothing wrong in 1.7.2; run the old version too, as a control |

## Recovery

No recovery procedure verified yet. Record the failure condition, recovery steps,
and the check proving recovery when one is actually exercised.
