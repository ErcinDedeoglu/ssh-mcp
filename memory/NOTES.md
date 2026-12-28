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
- Until 1.7.1, `agentForward` on the connection made ssh2 forward the agent into every shell; it belongs on the shell only.
- `ssh-mcp update` prints "0.0.0 -> x", because the bundle does not find its own version (`src/cli/updater.ts`).
- ssh2 1.17 now and then generates an ed25519 key it cannot read back (74 of 20000); only test fixtures generate keys.
- CI on Windows runs no unit tests: `npm test` there prints "No test files found" and exits 0 (run of 6ff40a0). `tests/integration/` runs in no script or CI job and has one failing test.
- `maxConnections` and `reuseConnections` are validated but never read.
- `tests/unit/cli/main-nudge.test.ts` runs `dist/index.js`, so unit tests fail on a checkout that was never built.
- `scripts/bundle.mjs` lists the `src/` folders to delete from `dist/`; a folder missing there ships to npm.
- Vitest does not report a `vi.mock` path that matches no file; the real module runs (probe test, 2026-12-23).
- POSIX shells get prompts that print nothing; a printed `MCP_PROMPT` says once that the shell is ready. On Windows it is still the prompt.
- POSIX commands run through `eval '...'`, so a trailing comment or heredoc cannot hide the end marker. dash and ash drop the rest of the line on a syntax error: PS1 then prints the marker.
- POSIX stdin travels as a base64 heredoc inside the command. Bash history must stay off: joining 1 MB of heredoc lines into it took over 10 s. Windows shells still get stdin typed into the terminal, where unread input can be executed.
- A shell that ends by itself is told from a lost connection by the SSH exit status (`shell-session-close.ts`).
- Deeper import paths make Prettier wrap imports, which can push a file near the 200-line limit over it.
