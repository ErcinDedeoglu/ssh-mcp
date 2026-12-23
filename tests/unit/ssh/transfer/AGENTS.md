# tests/unit/ssh/transfer/AGENTS.md

## Chain

- Up: `../../AGENTS.md`
- Down: (none)

## Rules

- Connect through `setupConnectedClient` and `MockSFTPWrapper` from `_fixtures/`; call `clearMockInstances` between tests.
- Path tests cover `~` expansion through a mocked `realpath` as well as its `/home/<user>` fallback.
