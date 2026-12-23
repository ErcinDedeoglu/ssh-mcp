# Workbook

The repository's commands Foundry runs. The mechanical gate (a proposal that changes a tool or any other non-agent
file) runs every command bound below in a throwaway worktree at the candidate and keeps the change only when all
pass. Bind one per line, at the start of the line, as `test: <command>` (for example the line
`test: python3 -m unittest`). With no line here, `.agents/protect.json` `tests` is read; with neither, the gate refuses
and names this missing binding.

## Commands
