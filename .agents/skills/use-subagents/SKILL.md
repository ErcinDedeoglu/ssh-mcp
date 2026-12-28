---
name: use-subagents
version: 1.2.0
description: Load at the START of any task that needs more than a handful of tool calls - implement, build, fix, debug, refactor, investigate, research, review, audit, run the tests, several files, questions or parts - and hand the work to DeepSeek Harness subagents. Says what to give away, which tool, the brief, what to do while they run, how to check and land it, what to do when one stops. Not for messages to other sessions (peer-messages), nor for a subagent on its own brief.
---

# Use subagents

You lead: plan, decide, check and stay available to the person.

## 1. Decide first

Before delegating, read `docs/ORCHESTRATION.md`. Check `tooling/agent-kit/upgrade.conf` if present.
If workers are off, only `worker.<role>` agents qualify. Check for `workers=off`; with no such line, all do.
Prefer the configured agent (e.g. `worker.scout`), then a matching repository agent, then a general subagent
if allowed. For searches, brief it as a read-only Scout.

- Delegate reading, research, tests, reviews and verifiable changes. Keep tiny tasks, dependent steps and personal decisions.
- Split by context: one module, question or change per worker.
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

- Start independent workers together, in one message. Calls return names immediately; workers run in background.
- Give each a unique short `name`: lowercase letters, digits, hyphens.
- The tree shares capacity (default 8) and has a depth limit. `list_agents` lists even past workers;
  call it only for a name you lost.
- Workers share your directory, so every writer gets its own worktree and disjoint paths.
- A worktree separates only the repository's files. Specify substitutes for the home folder, caches, sign-ins, databases and ports.

## 4. The brief

Write briefs and follow-ups as `paratactic` says (K14). A subagent has no `skill` tool, so name the file.
Require exactly one verdict on the first line. Scout: FOUND, NOT FOUND or PARTIAL. Builder: READY or NOT READY.
Reviewer: SHIP or NO-SHIP. If any required test failed or did not run, the builder must return NOT READY.
Keep only the assigned role in this template:

```text
Goal: `export --csv` quotes fields containing commas.
Owns: src/export/ and tests/export/ in the worktree /work/shop-csv. Write nowhere else.
Start: Run `python3 tooling/agent-kit/worktree.py start csv --from HEAD` in /work/shop. Then work there
  with absolute paths.
Shared: Run every test and command with HOME=/tmp/csv-home and port 8099. The worktree uses the clone's .venv, so show
  first that the tests import /work/shop-csv/src.
Decided: Use only the standard library. The column order stays. Do not reopen these.
Done when: All hold. 1. A new test fails without the fix and passes with it. 2. `make test-export` passes.
  3. The change is committed through the gates.
Return: Read .agents/skills/paratactic/SKILL.md first. Use only your verdict on the first line.
  Builder: READY or NOT READY. If a required test fails or is skipped, return NOT READY.
  Reviewer: SHIP or NO-SHIP. Scout: FOUND, NOT FOUND or PARTIAL.
  Then give the commit, evidence, test results and gaps. Under 500 words. Link long logs.
Rules: Follow AGENTS.md. Do not push, merge or change a version. Put a question for the person into your answer.
```

Ask for findings and paths, not file contents.

## 5. While they run

- Do other work that touches none of their paths. When only waiting is left, end your turn: the notice starts a new one. Never
  sleep, and never call `list_agents` to see whether one is done.
- `wait_agent` is for when your turn must not end yet. Above all when you are a subagent yourself: once you finish, the
  notices of your own subagents reach nobody. One long `timeout_ms`, not a loop.
- Something changed? `send_message` reaches a running subagent at its next step.

## 6. When one finishes

1. Each round, track each worker's name, role, first-line verdict and next step. Read the notice or preceding message.
2. Check the claim, not the text: look at the commit and the diff, run the test it names.
3. A change with any risk gets a reviewer before it lands, in a fresh context. On NO-SHIP the builder fixes what was named and
   the same reviewer looks again; after two rounds decide yourself, or change the plan.
4. Tell the person one line (K9), then land it: `worktree.py finish <name> --push`, one builder after the other, the one others
   build on first. Run the tests on the result.
5. More to do on the same subject: `send_message` wakes it with all it knows. A new subject gets a new subagent.
6. A subagent cannot use `ask_user_question`. Settle its question yourself, or ask the person as K12 says, and send the answer
   back with `send_message`.

## When it goes wrong

- **Refused, capacity reached:** nothing is queued. Let one finish, or give the work to one you have.
- **Refused, too deep:** do that part yourself.
- **Stopped part way:** look at what it left (`git status`, its commits), then `send_message` what it lacks. Do not start over.
- **Two writers on one path:** stop one with `send_message`, keep one version, give the other a new path.
- **Drifted or came back thin:** the brief was one line ("look into X"). Send the missing parts.
- **No subagent tools here:** do the work yourself, step by step, and say so.
