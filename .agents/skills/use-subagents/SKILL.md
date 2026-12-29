---
name: use-subagents
version: 1.4.0
description: Load at the START of any task that needs more than a handful of tool calls - implement, build, fix, debug, refactor, investigate, research, review, audit, run the tests, several files, questions or parts - and hand the work to DeepSeek Harness subagents. Says what to give away, which tool, the brief, what to do while they run, how to check and land it, what to do when one stops. Not for messages to other sessions (peer-messages), nor for a subagent on its own brief.
---

# Use subagents

Track the origin per assignment through background work, retries and resume. For a peer's task, return progress,
worker completion (K9), gaps and the final answer to the requester; only the origin updates the person.
Keep the requester's machine, session, thread and work id with the brief. If unreachable, keep the reply pending.
Stay available. Handle a separate direct request normally before delegating more work.

## 1. Decide first

Before delegating, read `docs/ORCHESTRATION.md`. Check `tooling/agent-kit/upgrade.conf` if present.
If workers are off, only `worker.<role>` agents qualify. Check for `workers=off`; with no such line, all do.
Prefer the configured agent (e.g. `worker.scout`), then a matching repository agent, then a general subagent
if allowed. For searches, brief it as a read-only Scout.

- Delegate reading, research, tests, reviews and verifiable changes. Keep tiny tasks, dependencies and decisions.
- Assign one module, question or change per worker.
- For a question from another session, see `peer-messages`, Answer.
- One per lookup, 2-4 per survey, at most 5 at once; one reviewer per 3-4 builders.
- For 3+ workers, save plans and briefs first (`python3 tooling/agent-kit/daily.py note --stream <yours> --note "..."`); reread after compaction.

## 2. Pick the tool

| Tool | Use it for |
|------|------------|
| `subagent_user` | repository agents (`.dsh/agents/`, `list_useragents`) |
| `subagent` | general tasks; sees only the brief |
| `subagent_fork` | short steps needing conversation history; carries every completed turn on every call |
| `workflow` | only when the person asks for a workflow |

## 3. Start

- Start independent workers together, in one message, in background. Use unique short names: lowercase letters, digits, hyphens.
- The tree shares capacity (default 8) and depth limits. `list_agents` includes past workers; call it only for a name you lost.
- Every writer gets its own worktree and disjoint paths. Require its own clean index from a commit; never copy staged changes
  or inherit the parent's `GIT_INDEX_FILE`.
- A worktree separates only the repository's files. Specify substitutes for the home folder, caches, sign-ins, databases and ports.

## 4. The brief

Write briefs and follow-ups as `paratactic` says (K14). A subagent has no `skill` tool in some roles, so name the file.
Require one verdict on the first line. Scout: FOUND, NOT FOUND or PARTIAL. Reviewer: SHIP or NO-SHIP.
Builder: READY or NOT READY. If a required test fails, is skipped or is unverified, require NOT READY.
Keep only the assigned role. Include job instructions:

```text
Goal: `export --csv` quotes fields containing commas.
Owns: Only src/export/ and tests/export/ under /work/shop-csv.
Start: In /work/shop run `python3 tooling/agent-kit/worktree.py start csv --from HEAD`. Use absolute paths.
Shared: Use HOME=/tmp/csv-home and port 8099. Verify imports from /work/shop-csv/src.
Decided: Standard library only. Keep column order.
Done when: The regression fails then passes. `make test-export` passes. Commit through the gates.
  Before returning, collect each required shell job in this run with `job_output`.
  If blocked, use `wait: true` with a bounded `timeout_ms`. Never poll.
  Don't rely on the parent or a later run to recover it.
Return: Read .agents/skills/paratactic/SKILL.md first. Put the verdict alone on the first line.
  Builder: READY or NOT READY. If a required test fails, is skipped or is unverified, return NOT READY.
  Reviewer: SHIP or NO-SHIP. Scout: FOUND, NOT FOUND or PARTIAL.
  Report final status, exit code and test outcome, not a launch notice. Mark missing results unverified.
  Include commit, evidence and gaps. Under 500 words. Link long logs.
Rules: Follow AGENTS.md. Never push, merge or change versions. Return questions to me.
```

Ask for findings and paths, not file contents.
Brief builders: check `git status` before starting. Stage only your paths. Stop before gating on foreign changes,
including inherited daily records; gates may restage repairs.
Compare `git write-tree` and `git diff --cached` before and after `tooling/agent-kit/check.sh --index`.
On unexpected changes, stop without committing or resetting. Report the delta. The lead gates the final result in the owning checkout.

## 5. While they run

- Work outside their paths. Lead: if waiting only for child agents, end your turn. Their notices start another. Never sleep or poll.
- If child notices would be lost, use `wait_agent` with one long `timeout_ms`, never for shell jobs.
- `send_message` reaches a running worker at its next step.

## 6. When one finishes

1. Each round, track each worker's name, role, first-line verdict and next step. Route the K9 line through the origin:
   worker, exact first line, next step.
2. Inspect the commit and diff. Run the named test.
3. Every risky change gets a reviewer before it lands, in a fresh context. On NO-SHIP the builder fixes the findings.
   The same reviewer rechecks. After two rounds decide yourself or replan.
4. When authorized, land serially, dependencies first: `worktree.py finish <name> --push`. Test the result.
5. Continue with `send_message`. New subject, new worker.
6. Workers cannot use `ask_user_question`. Resolve facts first. Return gaps to the requester; only the origin asks under K12.
   Pass answers back with `send_message`.

## When it goes wrong

- **Refused, capacity reached:** nothing is queued. Wait for capacity or reuse a worker.
- **Refused, too deep:** do that part yourself.
- **Configured role failed before work:** Acceptance is not a start. If a role fails without a report
  (for example, `UNSUPPORTED_OPTION`), confirm it stopped and check
  the worktree and commits. Check outputs too. Silence proves nothing. If unsure, do not reassign.
  Do not loop or guess the option. If nothing started, report the Host error
  and use the next eligible worker with the same brief and limits. With `workers=off`, never substitute a general worker.
  If none qualifies, do allowed work yourself and say why; report any required role still missing.
- **Stopped part way:** check `git status` and commits, then `send_message` what's missing. Don't restart.
- **Two writers on one path:** stop one with `send_message`. Keep one version. Give the other writer a new path.
- **Drifted or came back thin:** fill gaps in the brief.
- **No subagent tools:** work step by step yourself and say so.
