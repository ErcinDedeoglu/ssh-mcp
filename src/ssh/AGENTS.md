# src/ssh/AGENTS.md

## Chain

- Up: `../AGENTS.md`
- Down: `shell/session/AGENTS.md`

## Map

| Path | Owns |
|------|------|
| `session/session.ts` | `SessionKeeper`: one connection, keepalive, auto-reconnect |
| `session/session-connect-config.io.ts` | Auth options for ssh2; the only place that reads key files |
| `session/pool.ts` | `ConnectionPool`: serverId → SessionKeeper |
| `session/jump-stream.ts` | Nested SSH through a bastion |
| `hostkey/` | Host key check: `host-key-verifier.ts` (ssh2 callback), `host-key-trust.ts` (decision), key store, known_hosts reader, scan |
| `shell/shell-registry.ts` | serverId → ShellSession |
| `shell/mcp-prompt.ts` | Prompt strings shared by adapters and sessions |
| `shell/adapter/` | Per-shell wrapping (posix, powershell, cmd) and shell detection |
| `shell/session/` | Persistent shell: queue, prompts, timers, history, stdin |
| `shell/session/shell-session-close.ts` | Shell ended by itself (exit status) or connection lost |
| `shell/session/shell-output-parser.ts` | End markers and output parsing (pure) |
| `forward/` | Local and remote port forwards and their registries |
| `job/job-registry.ts`, `job/job-store.ts` | Background jobs: in memory (MCP), on disk (CLI) |
| `transfer/sftp.ts` | `FileTransfer`; `~` expands through `realpath('.')`, else `/home/<user>` |

`SessionKeeper` events: `connected`, `disconnected`, `reconnecting(attempt, delayMs)`, `reconnected(attempts)`, `max-retries-reached(attempts)` (the pool then drops it).

## SessionKeeper State Machine

```
DISCONNECTED → connect() → CONNECTED
                              ↓ (unexpected close)
                        RECONNECTING ←──┐
                              ↓         │
                        attemptReconnect()
                              ↓         │
                     success? ──YES→ CONNECTED
                              ↓
                             NO → attempt < max?
                                      ↓
                                YES → delay → ─┘
                                      ↓
                                 NO → max-retries-reached → DISCONNECTED
```

## Key Patterns

**Exponential Backoff**: `delay = baseDelay * 2^(attempt-1)`, capped at 30s max.

**Activity Tracking**: Call `session.touch()` after every operation to prevent idle timeout.

**Event-Driven**: Subscribe to SessionKeeper events for connection state changes.

## Constants

| Constant                          | Value             | Location               |
| --------------------------------- | ----------------- | ---------------------- |
| `DEFAULT_KEEPALIVE_INTERVAL_MS`   | 30000             | `session/session.types.ts` |
| `DEFAULT_MAX_RECONNECT_ATTEMPTS`  | 5                 | `session/session.types.ts` |
| `DEFAULT_BASE_RECONNECT_DELAY_MS` | 1000              | `session/session.types.ts` |
| `DEFAULT_MAX_RECONNECT_DELAY_MS`  | 30000             | `session/session.types.ts` |
| `DEFAULT_IDLE_TIMEOUT_MS`         | 900000            | `session/session.types.ts` |
| `MAX_FILE_SIZE`                   | 104857600 (100MB) | `transfer/sftp.ts` |
| `DEFAULT_SHELL_TIMEOUT_MS`        | 30000             | `shell/session/shell-session.types.ts` |
| `DEFAULT_STALL_TIMEOUT_MS`        | 10000             | `shell/session/shell-session.types.ts` |
| `MAX_OUTPUT_SIZE`                 | 10485760 (10MB)   | `shell/session/shell-session.types.ts` |
| `STDIN_DELIVERY_DELAY_MS`         | 100               | `shell/session/shell-session.types.ts` |

## Shell Adapter Architecture

Shell adapters abstract command wrapping and initialization across shell types:

- `ShellAdapter` interface (`shell/adapter/shell-adapter.ts`): `wrapCommand()`, `buildInitCommands()`, `isEchoedCommandLine()`, `eofChar`, `lineEnding`
- Factory: `createShellAdapter(shellType)` returns the concrete adapter
- Detection: `detectShellType(promptText)` analyzes last line of initial prompt

**Auto-detection flow** (when `shellType` is `'auto'`, the default):

1. `ShellSession.initialize()` connects and waits for initial prompt
2. `waitForInitialPrompt()` returns the prompt text
3. `detectShellType()` matches against known patterns (PS prompt, drive-letter prompt, etc.)
4. Concrete adapter is created and used for all subsequent commands
5. Detected type is persisted to config via `persistShellType()` (best-effort)

**Stdin delivery**: Commands with `stdin` use a 100ms delay (`STDIN_DELIVERY_DELAY_MS`) between writing the wrapped command and delivering stdin+EOF, to ensure the target process is ready. Implemented in `shell/session/shell-session-writer.ts`.

**cmd.exe wrapper details** (`shell/adapter/shell-adapter-cmd.ts`):

- Two-line wrapper: `@call <command>\r\n` + `@echo. & echo MARKER & echo %ERRORLEVEL%\r\n`
- `call` forces cmd.exe to update `%ERRORLEVEL%` for built-ins (`echo`, `set`, `cd`, `dir`) that otherwise leave it stale
- Line 2 is a separate parse context, so `%ERRORLEVEL%` expands at parse time **after** line 1 completes
- `@` prefix suppresses command echoing; `isEchoedCommandLine()` filters residual conhost echoes
- Conhost wraps long echoed commands at ~80 cols; fragments are detected via substring + operator/partial-word heuristics
- `rem`/`goto`/`::` commands eat the rest of the line, so they use `@<command>` (no `call`) with hardcoded exit code 0

## Anti-Patterns

**Never create a `SessionKeeper` in product code** except through `createSession()` (`src/actions/session-factory.ts`): without its verifier any host key is accepted.

**Never set `agentForward` on the connection**: ssh2 then forwards the user's agent into every shell. Pass it to `createShellStream()`.

**Never block in connect()** - always use async/await with timeouts.

**Never log credentials** - auth info handled only in `session/session-connect-config.io.ts`.
