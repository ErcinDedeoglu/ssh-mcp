# Repository notes

Current, non-obvious facts about the owned repository. Cite source paths and the
revision or test evidence checked. Update when those facts change; unverified
assumptions stay explicitly labelled. No implementation review has been performed
by the installer.

## Purpose and boundaries

An npm package (`ssh-mcp-cli`) that is an MCP stdio server and a CLI over the same actions. Map: [src/AGENTS.md](../src/AGENTS.md).

## Integration points

Link canonical source contracts and mapped submodule notes; do not copy them.

## Constraints and gotchas

Context: [daily evidence](daily/2026-12-23/agent-kit-setup.md), checkout v1.0 at e6792cb.

- Host keys are checked only for sessions made by `createSession()`; a bare `SessionKeeper` (most tests) accepts any key.
- CI on Windows runs no unit tests: `npm test` there prints "No test files found" and exits 0 (run of 6ff40a0). `tests/integration/` runs in no script or CI job and has one failing test.
- `maxConnections` and `reuseConnections` are validated but never read.
- `tests/unit/cli/main-nudge.test.ts` runs `dist/index.js`, so unit tests fail on a checkout that was never built.
- `scripts/bundle.mjs` lists the `src/` folders to delete from `dist/`; a folder missing there ships to npm.
- Vitest does not report a `vi.mock` path that matches no file; the real module runs (probe test, 2026-12-23).
- POSIX shells get prompts that print nothing; a printed `MCP_PROMPT` says once that the shell is ready. On Windows it is still the prompt.
- Open bug, also in 1.7.1: a command that ends in a heredoc terminator, a `#` comment or a line break stalls, because the end marker is appended to its last line. Putting the marker on a line of its own is no fix: a command that reads stdin would swallow it.
- Open bug, tested on 1.7.1: stdin goes into the interactive shell, so unread input is executed there (`bash -s` with an early `exit`). Also cut at 4096 bytes per line; control bytes are lost or stall. A separate exec channel without a terminal would fix it.
- Deeper import paths make Prettier wrap imports, which can push a file near the 200-line limit over it.
