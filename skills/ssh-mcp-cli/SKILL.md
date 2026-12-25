---
name: ssh-mcp-cli
version: 1.6.2
description: "MUST USE the ssh-mcp CLI to run commands on, upload or download files to, check status of, or port-forward to remote servers. Not for tools that make their own SSH connection, such as Ansible."
requires:
  bins: ["ssh-mcp"]
---

# ssh-mcp CLI Usage Guide

Run commands, transfer files, and forward ports on user-configured SSH servers via `ssh-mcp`. Servers are defined in config (`~/.ssh-mcp/config.json`, plus optional per-project `.ssh-mcp.json` overlay) — never ask the user for host/credentials; discover server IDs with `ssh-mcp servers`.

## Scope

Use `ssh-mcp` for what you do on a server yourself. A deployment tool or runner that makes its own SSH connection (Ansible, Terraform, a project's deploy script) keeps that connection and its checks: run it as its project says, do not route it through `ssh-mcp`, and do not weaken either side's host key or identity checks. If the tool refuses, stop and ask its owner or the user.

## Version Guard — read this first

This guide is version-matched to the `version:` in the frontmatter. Before relying on the reference, sync skill and binary — never use a mismatched copy silently:

1. **Compare**: `ssh-mcp --version` vs the frontmatter `version:` above.
2. **If they differ, fix both directions:**
   - **Binary newer** (frontmatter < binary): the binary carries the current guide — refresh this file: `ssh-mcp skill > <skill-path>`
   - **Binary older** (frontmatter > binary): bring the binary up first: `ssh-mcp update` — then refresh this file as above.
3. **Locate `<skill-path>`** — the file you loaded this skill from. Skill locations vary by agent (opencode, Claude Code, Cursor, and others each differ), so:

   - If you know your agent's skills directory, refresh the copy there: `ssh-mcp skill > <skills-dir>/ssh-mcp-cli/SKILL.md`
   - If this file was loaded from a path you can determine (session config, skill registry), refresh that exact path
   - Multiple copies on the machine (agents often mirror the same file)? Refresh them all.
   - **No copy locatable? Ask the user** which agent/skills directory to install into — do not invent paths.
4. **`ssh-mcp` binary missing?** `npm install -g ssh-mcp-cli` (package name differs from the `ssh-mcp` bin), then refresh as above.
5. Stale copies **fail safe**: unknown commands/flags error loudly and every command supports `--help` — so verify anything suspicious against live help instead of trusting the file.

## Agent Guidance

### Key Principles

- **Always discover first.** `ssh-mcp servers --json` lists available server IDs with host/user. If the user's target isn't listed, show them the list — don't invent servers.
- **Use `--json` for parsing.** Every command supports it; human mode is for display only.
- **`exec` joins arguments with spaces (like `ssh`).** For shell operators, pipes, or quotes, pass the command as ONE quoted string: `ssh-mcp exec srv "sh -c 'exit 7'"`.
- **Exit code = remote exit code, except with `--json`:** there `ssh-mcp` exits 0 once the command has run, even if it failed. Always check `exitCode` in the JSON. Don't retry blindly.
- **`--stdin` is typed into the remote terminal; it is not a clean pipe.** Input the command does not read is **executed by the remote shell**, e.g. the rest of a `bash -s` script after `set -e` or `exit` stops it. Lines are cut at 4096 bytes, control bytes are lost or stall the command, and a line break is added at the end. Use it only for short text that the command reads completely. For scripts, files and binary data: `upload`, then `exec`. Never send secrets through it.
- **Long-running or silent commands**: add `--stall-timeout 0` (disables the 10s no-output timeout). For commands >5min, use background jobs (below).
- **Errors are structured.** `server_not_found` → re-run `servers`. `connection_failed` → host/port issue, surface the `reason`. `host_key_rejected` → stop: do not retry, edit config or known-hosts files, or set `hostKeyCheck`; show the user the reason. Only they run `ssh-mcp trust <id>`, in their own terminal. Never print config contents (contains credentials).

### Command Reference

```bash
ssh-mcp servers [--json]                     # list servers: id, host, port, username, connected
ssh-mcp status <id> [--json]                 # connection health (auto-connects)
  # → connected, idle, idleWarning, reconnecting, reconnectAttempt,
  #   lastActivityMs, lastActivityAgo (human string)
ssh-mcp trust <id> [--via <jumpId>]          # USER ONLY: accept a changed host key
ssh-mcp exec <id> <cmd...> [--json]          # run command; exit code propagates
  --timeout <sec>                            # command timeout (default 60)
  --stall-timeout <sec>                      # 0 = allow silent long-runners
  --max-output <chars>                       # truncate stdout beyond N chars (default 10000)
  --stdin                                    # short text only, see Key Principles
  --bg [--stall-timeout 0]                   # detach as background job → prints jobId
  --agent-forward                            # forward local SSH agent (git pulls etc.)
ssh-mcp job list [serverId] [--json]         # list jobs (status + runner liveness)
ssh-mcp job check <jobId> [--json]           # poll: status, partialOutput, result, elapsedMs
  [--max-output <chars>]
ssh-mcp job cancel <jobId>                   # SIGTERM the runner
ssh-mcp upload <id> <local> <remote>         # SFTP up (100MB limit, ~ supported)
ssh-mcp download <id> <remote> <local>       # SFTP down
ssh-mcp jump <jumpId> <targetId> [cmd...]    # connect via bastion, optional command
ssh-mcp forward <id> <remoteHost> <remotePort>   # foreground tunnel
  [--local-host <iface>] [--local-port <port>]   # defaults: 127.0.0.1, auto-assign
  [--via <jumpId>]                               # tunnel through bastion
ssh-mcp rforward <id> <localHost> <localPort>    # expose local service remotely
  [--remote-host <iface>] [--remote-port <port>] # bind on server (defaults 127.0.0.1, auto)
ssh-mcp forwards [--json]                    # list CLI-managed tunnels (kind, route, pid)
ssh-mcp forward-close <localPort> [--local-host <iface>]   # stop a local tunnel
ssh-mcp rforward-close <id> <remotePort> [--remote-host <iface>]  # stop a remote tunnel
ssh-mcp update [--json]                      # manual self-update (also auto-updates 1x/24h)
```

### Background Job Pattern (>5min tasks)

```bash
ssh-mcp exec build-srv "npm run build" --bg --stall-timeout 0   # → "Job started: job_xxx"
ssh-mcp job check job_xxx --json                                  # poll status/partialOutput
# status: pending → running → completed | failed | cancelled
# when completed: result.stdout, result.exitCode are authoritative
ssh-mcp job check job_xxx --json | jq '.result.exitCode'
```
Poll every 10-30s (not in a tight loop). Jobs survive the CLI exiting; `msSinceLastOutput` high + status `running` may mean a stall.

### Common Workflows

- **Diagnose a server**: `status` → `exec <id> "uptime && df -h"` (chained, one string)
- **Read a remote file**: `ssh-mcp exec <id> "cat /var/log/app.log" --json | jq -r .stdout`
- **Write a remote file**: write it locally, then `ssh-mcp upload <id> <local> <remote>`
- **Run a script**: `upload` it, then `ssh-mcp exec <id> "bash /tmp/x.sh"`
- **Deploy**: `upload` artifact → `exec` "systemctl restart x" → `exec` "systemctl is-active x"
- **DB access**: `ssh-mcp forward db-srv localhost 5432 --local-port 15432 &` then connect to `localhost:15432`; stop with `forward-close 15432`
- **Private network via bastion**: `jump` for one-shots; `forward --via <jumpId>` for tunnels

### Config Facts

- Central: `~/.ssh-mcp/config.json` (0600 enforced). Project overlay: `.ssh-mcp.json` walked up from CWD — servers override by id, keys/defaults merge; disabled when config is pinned.
- Auth options per server: `{ "password": "..." }`, `{ "privateKey": "alias-or-path-or-inline-PEM" }` (`keys` aliases may point to file paths), `{ "agent": true }` (SSH agent; not macOS Keychain).
- `SSH_MCP_CONFIG=<path>` env or `--config <path>` pin the config explicitly.

### Adding a project config (`.ssh-mcp.json`)

When the working project needs its own servers (or different credentials than central), create `.ssh-mcp.json` in the repo root:

```json
{
  "servers": [
    { "id": "staging", "host": "10.0.0.9", "port": 22,
      "username": "deploy", "auth": { "privateKey": "~/.ssh/staging_key" } }
  ]
}
```

Rules:
- Same schema as central; servers override central entries with the same `id`, new ids are added
- Git-tracked is fine (0644 allowed; no group/other WRITE) — but if it contains passwords or inline keys, it belongs in `.gitignore` (private repo + deliberate choice, otherwise)
- Prefer machine-local keys (`~/.ssh/...` paths or `{ "agent": true }`) so no secrets are committed
- Takes effect on the next command — no restart, no env vars; verify with `ssh-mcp servers`
- One-shot per invocation: no cwd/env persistence between `exec` calls. Chain with `&&` in one quoted command when state matters.
- Self-updates automatically at most once/24h (background, never blocks). Opt out: `SSH_MCP_AUTO_UPDATE=0`. State: `~/.ssh-mcp/update-state.json`.
- No `ssh-mcp` binary? `npm install -g ssh-mcp-cli` (package name differs from bin name).

### Hard Limits

- File transfer: 100MB (`upload`/`download`). Larger: `exec` with split/base64.
- `exec` output: truncated to 10MB; use `--max-output <chars>` or remote-side filtering (`| tail`, `grep`).
- Forwards run in the foreground of their own process — background the shell command or use a separate terminal.
