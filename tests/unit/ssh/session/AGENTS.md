# tests/unit/ssh/session/AGENTS.md

## Chain

- Up: `../../AGENTS.md`
- Down: (none)

## Rules

- `SessionKeeper` tests mock `ssh2` with an EventEmitter client and connect through `connectWithReadyEmit` from `_fixtures/`.
- Clear the client instance array in `beforeEach`; a reconnect adds a new instance, so assert on the right index.
