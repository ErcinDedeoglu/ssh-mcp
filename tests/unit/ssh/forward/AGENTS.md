# tests/unit/ssh/forward/AGENTS.md

## Chain

- Up: `../../AGENTS.md`
- Down: (none)

## Rules

- Remote-forward tests take client, channel and socket mocks from `_fixtures/remote-forward-mocks.ts`; call `clearSocketInstances()` in `beforeEach`.
- Sockets are mocked through `node:net`; do not open real ports here.
