# src/cli/commands/AGENTS.md

## Chain

- Up: `../AGENTS.md`
- Down: (none)

## Purpose

One file per command family. A command parses its arguments, calls one action from `src/actions/` and prints the outcome.

## Rules

- Export `registerXxxCommand(program)` and call it in `../main.ts`; a file that is not registered there does nothing.
- Call `buildCliDeps()` inside the action handler and `cleanupCli(deps)` in `finally`: an SSH session left open keeps the process alive.
- Set `process.exitCode`, never call `process.exit()`, so that cleanup still runs. `exec` and `jump` pass the remote exit code on (`exec.ts`, `connection.ts`).
- Print through `report()` (`../output.ts`) and read `--json` with `optsWithGlobals()`. `trust.ts` ignores `--json` on purpose: a person has to read it.
- `trust.ts` saves a host key only after `yes` with both stdin and stdout on a terminal. Do not add a flag that skips this.
- A new or changed command also goes into `skills/ssh-mcp-cli/SKILL.md`, which `ssh-mcp skill` prints to agents.
