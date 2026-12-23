# tests/unit/cli/commands/AGENTS.md

## Chain

- Up: `../AGENTS.md`
- Down: (none)

## Rules

- Mock the action and `src/cli/context.js`, then run the command with `runProgram` from `../_fixtures/cli-command.helpers.ts`.
- Capture output with `captureConsole()` and call `restore()` in `afterEach`.
- Cover both human output and `--json`, and the exit code.
