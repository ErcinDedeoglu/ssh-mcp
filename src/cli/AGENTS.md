# src/cli/AGENTS.md

## Chain

- Up: `../AGENTS.md`
- Down: `commands/AGENTS.md`

## Overview

Commander-based CLI. One-shot per invocation (no daemon): each command builds `ActionDeps` via `buildCliDeps()`, calls the shared action, prints the result, then `cleanupCli()` disconnects. Every command except `trust` honors global `--json`.

## Structure

| File              | Purpose                                                           |
| ----------------- | ----------------------------------------------------------------- |
| `main.ts`         | `runCli(argv)`: commander program, all commands, hidden `run-job` |
| `context.ts`      | `buildCliDeps()` / `cleanupCli()`                                  |
| `output.ts`       | `report()`: prints ActionOutcome, returns exit code                |
| `job-launch.ts`   | `launchBackgroundJob()`: spawns detached runner child              |
| `job-runner.ts`   | `runJob()`: the runner child - executes, streams to JobStore       |
| `auto-update.ts`  | Forced background auto-update: 24h throttle, detached `update --auto` spawn, state in `update-state.json` |
| `forward-store.ts`| CLI forward tracking (`<config-dir>/forwards.json`, pid liveness)  |
| `updater.ts`      | Registry version check and self-install                            |
| `commands/`       | One file per command family; register new ones in `main.ts`        |

## Command Map

| Command                                       | Action                              | Notes                                       |
| --------------------------------------------- | ----------------------------------- | ------------------------------------------- |
| `servers`                                     | listServers                         | human table or `--json`                     |
| `exec <id> <cmd...> [--bg]`                   | executeCommand / launchBackgroundJob| exit code = remote exit code; `--stdin`     |
| `job list/check/cancel`                       | checkJob / cancelJob                | reads JobStore (disk)                       |
| `trust <id> [--via <jumpId>]`                 | inspectHostKey                      | saves a key only after `yes` at a terminal; never expose it as an MCP tool |
| `upload` / `download`                         | uploadFile / downloadFile           |                                             |
| `status <id>`                                 | connectionStatus                    | auto-connects                               |
| `jump <jump> <target> [cmd...]`               | jumpConnect (+ executeCommand)      | verify-only when no command                 |
| `forward` / `rforward`                        | forwardPort / forwardRemotePort     | foreground until SIGINT; `--via <jumpId>`   |
| `forwards` / `forward-close` / `rforward-close`| ForwardStore (pid signaling)       | CLI-owned forwards only                     |

## Process Model

- **Foreground forwards**: run until Ctrl-C/SIGTERM, then remove their ForwardStore entry and disconnect. Other invocations see them via `forwards` (pid liveness); `forward-close` signals the owner PID.
- **Background jobs**: `exec --bg` writes a `pending` meta immediately, spawns detached `node dist/index.js run-job <jobId> <serverId> [--config p] -- <command>`, which flips it to `running` (with pid), streams output to `<jobsDir>/<id>.output`, and writes terminal state. `job cancel` SIGTERMs the runner (runner marks itself cancelled; canceller also writes disk state defensively).
- State lives under `<config-dir>/jobs/` + `<config-dir>/forwards.json` (next to the config file, so `SSH_MCP_CONFIG`/`--config` scopes them).

## Conventions

- Human output on stdout, diagnostics/errors on stderr; `--json` prints the action payload only.
- `exec` joins args with spaces (like `ssh`) - quote as one string for shell operators.
- MCP-only tools without CLI equivalents: `disconnect` (session-scoped), `get_console_history` (per-process shell).
- No commander in actions; parse here, pass typed input down.
- No cwd or environment carries over between `exec` calls; the MCP server keeps persistent shells instead.
