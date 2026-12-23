# tests/unit/tools/AGENTS.md

## Chain

- Up: `../AGENTS.md`
- Down: (none)

## Rules

- Register the tool on `createMockServer()` from `_fixtures/`, then call `getToolHandler(name)`; no real MCP transport.
- Response payloads are a public contract: assert the exact JSON fields.
- Behavior of an action with no MCP part is tested in `../actions/`.
