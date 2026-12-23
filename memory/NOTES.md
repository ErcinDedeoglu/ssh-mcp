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

- SSH host keys are not verified: `buildSshConnectConfig()` sets no `hostVerifier`. `maxConnections` and `reuseConnections` are validated but never read.
- `tests/unit/cli/main-nudge.test.ts` runs `dist/index.js`, so unit tests fail on a checkout that was never built.
- `scripts/bundle.mjs` lists the `src/` folders to delete from `dist/`; a folder missing there ships to npm.
- Vitest does not report a `vi.mock` path that matches no file; the real module runs (probe test, 2026-12-23).
- Deeper import paths make Prettier wrap imports, which can push a file near the 200-line limit over it.
