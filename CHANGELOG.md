# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed

- A command that ends the shell (`exit`, or a failure under `set -e`) returns its output and exit code
  instead of the error "Shell session closed unexpectedly", which now only means a lost connection
  or a killed shell. A `notice` says that the folder and variables of the session are gone
- On dash and BusyBox ash, a syntax error or an unset variable under `set -u` no longer hangs

## [1.7.2] - 2026-12-25

### Security

- `--stdin` / `stdin` on POSIX servers is no longer typed into the remote terminal. Until now the
  remote shell executed input that the command left unread, e.g. the rest of a `bash -s` script
  after `set -e` or `exit` stopped it. Windows servers still work the old way

### Fixed

- Multi-line commands on bash, zsh and other POSIX shells no longer mix internal markers
  (`__MCP_PROMPT__`, `__MCP_PROMPT2__`) into their output
- `--stdin` passes input byte for byte: no added line break, no cut at 4096 bytes, binary data works
- Commands that end in a comment, a heredoc or a line break no longer hang
- Logins whose profile resets the prompt through `PROMPT_COMMAND` no longer time out

### Changed

- With `--stdin`, a `cd` or `export` in the command no longer lasts, and the server needs `base64`
- Shorter `description` in the shipped agent skill, because agents load it in every session

## [1.7.1] - 2026-12-24

### Security

- SSH agent forwarding happens only when a command asks for it (`--agent-forward`, `agentForward:
  true`). Until now every command shell forwarded the local agent whenever `SSH_AUTH_SOCK` was set,
  so root on the server could use the keys loaded in it while the connection was open

### Fixed

- Commands work on servers that refuse agent forwarding, e.g. logins limited with `restrict`

## [1.7.0] - 2026-12-24

### Security

- SSH host key check, on by default: the first key of a server is saved, a changed key is refused
  before any credential is sent. Keys in `~/.ssh/known_hosts` are honored, so an outdated entry
  there now blocks a connection. Accept a new key with `ssh-mcp trust <server>`; opt out per
  server with `"hostKeyCheck": "off"`
- New error `host_key_rejected`; `exec` and `job check` carry a `notice` when a key was saved

### Fixed

- Building on Windows works: the bundler no longer passes its banner through the shell

### Changed

- docs/SECURITY.md now lists the protections that are not implemented
- Internal: `src/ssh` is grouped into session, shell, forward, job and transfer; `src/utils` became
  `src/output` and `src/package`. No change to tools or commands
- Commit hooks moved from Husky and lint-staged to `.githooks/`

## [1.6.2] and earlier 1.x releases - 2026-08-21

### Changed

- Project configs (.ssh-mcp.json) may be git-tracked: permission check
  relaxes to no group/other WRITE (0644 after checkout is fine);
  central config still requires 0600
- No example server on first run: template config is an empty skeleton (zero
  servers); 'servers' prints a helpful empty state with a sample entry instead
- Central config now accepts zero servers (schema minItems dropped)
- Single-file bundled npm package: zero runtime dependencies, no install
  scripts, no npm 12 allow-scripts warnings, ~330kB tarball, sub-second installs

### Added

- New auth options: `"auth": { "agent": true }` (SSH agent / 1Password / Vault -
  zero secrets in config) and `~` expansion for key file paths
  (`"privateKey": "~/.ssh/id_ed25519"`). Known caveat: macOS Secure Keychain
  agent is incompatible with Node ssh2; use key files there.
- `ssh-mcp skill` command: prints the version-matched agent skill file; frontmatter version auto-injected from package.json
- Skill ships in the npm tarball and carries a Version Guard (refresh instructions)
- Project-level config overlay: `.ssh-mcp.json` discovered walking up from CWD,
  merges over central config (servers by id, keys, defaults); 0600 enforced;
  disabled by explicit --config/SSH_MCP_CONFIG; runtime state stays central
- `ssh-mcp update` self-update command (detects npm/bun, reinstalls latest)
- Update nudge on --help when a newer version exists

### Added

- Git-based install support:  (prepare script now builds dist/ on install)

## [1.3.0] - 2026-08-20

### Added

- Forced background auto-update: 24h-throttled registry check, detached silent install, never blocks commands
- Opt-out via SSH_MCP_AUTO_UPDATE=0; skipped for mcp/run-job/--json

## [1.1.4] - 2026-08-20

### Fixed

- Ship config.schema.json in the npm tarball (ENOENT crash on loadConfig)

### Changed

- Published to npm as ssh-mcp-cli (bin stays ssh-mcp)

## [1.1.0] - 2026-08-20

### Added

- **Dual-mode binary**: `ssh-mcp` now works as both an MCP server and a standalone CLI
  - No arguments (or `mcp`) runs the MCP stdio server - fully backwards compatible
  - Any other arguments dispatch to the CLI (see `ssh-mcp --help`)
- CLI commands: `servers`, `exec` (with `--bg` background jobs), `job list/check/cancel`,
  `upload`, `download`, `status`, `jump`, `forward`, `rforward`, `forwards`,
  `forward-close`, `rforward-close`
- Global `--json` flag on all CLI commands for machine-readable (agent-friendly) output
- `exec` propagates the remote exit code as the process exit code
- Disk-backed job persistence (`<config-dir>/jobs/`) - background jobs survive across
  CLI invocations and are observable by both frontends
- Foreground port forwards (kubectl-style, Ctrl-C to stop) with cross-process tracking
  via `<config-dir>/forwards.json` (pid liveness based)

### Changed

- Internal refactor: tool business logic extracted into a shared actions layer
  (`src/actions/`) consumed by both MCP tools and CLI commands - single source of truth
- MCP tool responses and behavior are unchanged

## [1.0.0] - 2026-01-28

### Added
- Initial release
- MCP server with stdio transport
- 7 SSH management tools:
  - `list_servers` - List configured servers with connection status
  - `connect` - Establish SSH connection
  - `disconnect` - Close SSH connection
  - `execute` - Run shell commands
  - `upload` - Upload files via SFTP
  - `download` - Download files via SFTP
  - `connection_status` - Check connection health
- Persistent SSH connections with ssh2 library
- Keep-alive support (30s interval, 3 max failures)
- Auto-reconnection with exponential backoff (max 5 attempts)
- Idle timeout tracking (15 minutes default)
- JSON configuration with schema validation
- Support for password and SSH key authentication
- SFTP file transfer with 100MB size limit
- Security features:
  - Config file permission validation (0600)
  - Error message sanitization (no credentials in output)
  - Path sanitization in error messages
- Comprehensive test suite (115 tests)
- Claude Desktop integration support
