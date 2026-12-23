# tests/unit/ssh/shell/session/AGENTS.md

## Chain

- Up: `../../../AGENTS.md`
- Down: (none)

## Rules

- Mock `shell-session.io.js` so `initialize()` returns a fake stream at once; feed output with `mockStream.emit('data', ...)`.
- Timeout and stall tests use fake timers and restore real ones in `afterEach`.
