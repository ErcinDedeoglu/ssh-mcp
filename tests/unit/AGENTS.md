# tests/unit/AGENTS.md

## Chain

- Up: `../../AGENTS.md`
- Down: `cli/AGENTS.md`
- Down: `config/AGENTS.md`
- Down: `ssh/forward/AGENTS.md`
- Down: `ssh/session/AGENTS.md`
- Down: `ssh/shell/session/AGENTS.md`
- Down: `ssh/transfer/AGENTS.md`
- Down: `tools/AGENTS.md`

## Rules

- Folders mirror `src/`: the test for `src/ssh/job/job-store.ts` is in `ssh/job/`.
- No network and no real SSH; anything that needs a server is an e2e test (`tests/e2e/ssh/`).
- Create mocks a `vi.mock` factory uses with `vi.hoisted()`: the factory runs before the file's own variables exist.
- Shared mocks live in the nearest `_fixtures/`. Moving a source file means updating its `vi.mock` paths too; a stale path fails silently by loading the real module.
