# src/AGENTS.md

## Chain

- Up: `../AGENTS.md`
- Down: `actions/AGENTS.md`
- Down: `cli/AGENTS.md`
- Down: `ssh/AGENTS.md`
- Down: `tools/AGENTS.md`

## Map

| Path | Owns |
|------|------|
| `index.ts` | Dispatch: no arguments or `mcp` starts the MCP server, anything else the CLI |
| `server-entry.ts`, `server.ts` | MCP process start and shutdown; `SSHMCPServer` wiring |
| `tools/`, `cli/` | The two frontends: parse input, call an action, format the outcome |
| `actions/` | Business logic both frontends share |
| `ssh/` | Connections, shells, forwards, jobs, SFTP |
| `config/` | Load and validate (`loader.ts`), paths, types, shell-type write-back |
| `output/` | `redaction.ts` (credentials, home paths), `truncation.ts` |
| `package/` | `package-root.ts`: finds shipped files in `src/`, `dist/` and the bundle |

## Rules

- Imports go one way: `config`, `output`, `package` ← `ssh` ← `actions` ← `tools` and `cli`. ESLint enforces it.
- A new top-level folder here is also added to the cleanup list in `scripts/bundle.mjs`, or its files ship in `dist/`.
- A new config field goes in `config/types.ts` and `config.schema.json` together.
- Timeouts in config are seconds: connection 10, command 60, idle 900. Internal names ending in `Ms` are milliseconds.
