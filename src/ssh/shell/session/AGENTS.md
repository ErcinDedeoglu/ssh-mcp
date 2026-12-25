# src/ssh/shell/session/AGENTS.md

## Chain

- Up: `../../AGENTS.md`
- Down: (none)

## Purpose

One persistent login shell per server. Commands queue and run one at a time; each ends with a unique marker line and the exit code.

## Rules

- `shell-session.ts` only wires the parts and is close to the 200-line limit: put new logic in the file that owns the concern.
- A command ends in one of three ways: its marker arrives, the shell exits (`shell-session-close.ts`, SSH exit status), or the connection is lost. Only the last is an error; never report it as a result.
- After a timeout the interrupted command's marker can still arrive and precede the next output; `shell-output-parser.ts` drops it.
- Nothing typed into the terminal is safe from being executed. On POSIX, stdin travels inside the command (`../adapter/shell-adapter-posix.ts`); only Windows shells still get it typed by `shell-session-writer.ts`.
- Test changes to wrapping or prompts over SSH on bash, zsh, dash and BusyBox ash. They differ in prompts, `exit` and syntax errors, and the e2e servers only have bash.
