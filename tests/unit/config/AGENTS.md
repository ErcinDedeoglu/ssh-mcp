# tests/unit/config/AGENTS.md

## Chain

- Up: `../AGENTS.md`
- Down: (none)

## Rules

- Use `createTestContext` and `setupTestEnv` from `_fixtures/`: they point `SSH_MCP_CONFIG` at a random temporary directory. Never change `HOME`; tests run in parallel.
- Write configs with `writeConfigFile`, which sets mode 0600; the loader refuses looser modes.
