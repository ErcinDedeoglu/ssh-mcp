# Repository decisions

Record consequential choices with date, scope, rationale, alternatives, authority
and evidence. Do not invent decisions during scaffolding. Submodule-specific
choices belong in the mapped sidecar DECISIONS.md; link shared decisions here.
Each choice includes checkout context or a precise daily-session citation, scope,
and separate integration status. Experimental choices are not trunk architecture.

Context: [daily evidence](daily/2026-12-23/agent-kit-setup.md), checkout v1.0 at e6792cb.

## 2026-12-23: Group the SSH layer by concern

- Choice: `src/ssh/` splits into `session/`, `shell/{adapter,session}/`, `forward/`, `job/`, `transfer/`; `src/utils/` becomes `output/` and `package/`.
- Why: 24 files in one flat folder mixed five concerns, and `utils` said nothing about its content.
- Alternative: keep it flat behind an AGENTS.md map; rejected, the map only restated the listing. `tools/` and `actions/` stay flat because each file is one tool.
- Authority: the user ran `/agent-kit` full setup, which includes this refactoring.

## 2026-12-23: Delete SSHConnection and the 1.4.4 tarball

- Choice: remove `src/ssh/connection.ts`, its two test files and `ssh-mcp-cli-1.4.4.tgz`.
- Why: only its own tests imported the class; nothing referenced the tarball. Both stay in Git history.
- Authority: user, 2026-12-23, asked whether to delete them: "Delete both".

## 2026-12-23: Hooks run from .githooks, not Husky

- Choice: drop Husky and lint-staged; `.githooks/gates.d/typescript.sh` runs ESLint and Prettier on staged files and tsc on the project.
- Why: Git has one `core.hooksPath`, and the kit's gates need it. The new gate checks and never rewrites files.
- Consequence: a new clone runs `git config core.hooksPath .githooks` once.

## 2026-12-23: Keep the 200-line limit for source and tests

- Choice: the quality contract uses the repository's ESLint limit instead of the kit's 300/500 lines.
- Why: every file already met it, and a looser contract would contradict the linter.

## 2026-12-24: Trust host keys on first use, refuse changes

- Choice: save an unknown key and announce it once; refuse a changed one before authentication; accept a new one only through `ssh-mcp trust` at a terminal.
- Why: MCP and background jobs have nobody to ask, so a prompt or a strict refusal on first use would break existing setups.
- Alternatives: strict `known_hosts` only (blocks every new server), warning only (credentials already sent). Rejected.
- Scope: v1.0 at 6ff40a0 plus this change. Authority: user, 2026-12-24, asked whether to build it as proposed: "yes".

## 2026-12-24: Exempt the generated dist/ from the size rule

- Choice: `.qualityignore` lists `dist/`. Branches never contain it; release tags do, so that installs from GitHub need no build.
- Authority: user, 2026-12-24: "Yes, exempt dist/". Evidence: [release log](daily/2026-12-24/release.md).

## 2026-12-24: Forward the SSH agent only when a command asks

- Choice: `agentForward: false` on the connection; the shell requests forwarding for `--agent-forward`.
- Why: every shell exposed the local agent to the server, against the README. Released in 1.7.1.
- Consequence: commands that relied on the agent without asking, such as git over SSH, need the flag.
- Authority: user, 2026-12-24, asked whether to release it: "go".

## 2026-12-25: Carry POSIX stdin inside the command

- Choice: stdin travels as a base64 heredoc piped into a subshell. Released in 1.7.2.
- Why: typed into the terminal, input that a command left unread was executed by the remote shell.
- Alternative: a separate exec channel without a terminal. Not chosen, because the command would lose the session's folder and variables.
- Consequence: `cd` and `export` do not last with stdin; the server needs `base64`; Windows servers are not fixed.
- Authority: user, 2026-12-25: "Release 1.7.2 now". Evidence: [stdin log](daily/2026-12-25/safe-stdin.md).

## 2026-12-26: Report a shell that ends by its SSH exit status

- Choice: a shell exit is a result with its exit code; only a lost connection or a killed shell is an error.
- Alternative: a subshell for every command. Rejected, because `cd` and `export` must last in MCP mode.
- Integration: on v1.0 at 209fbc6, not released. Evidence: [shell exit log](daily/2026-12-26/shell-exit.md).
