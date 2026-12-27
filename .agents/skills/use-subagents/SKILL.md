---
name: use-subagents
version: 1.2.0
description: Load at the START of any task that needs more than a handful of tool calls - implement, build, fix, debug, refactor, investigate, research, review, audit, run the tests, several files, questions or parts - and hand the work to DeepSeek Harness subagents. Says what to give away, which tool, the brief, what to do while they run, how to check and land it, what to do when one stops. Not for messages to other sessions (peer-messages), nor for a subagent on its own brief.
---

# Use subagents

Every call of a long main session carries its whole context; a fresh subagent starts small. And while subagents work, the
person can still talk to you. You are the lead: plan, decide, check, talk.

## 1. Decide first

List the parts of the task, then sort them:

- **Give away:** reading and searching, research, test runs, reviews, and each build or fix that has a check to prove it.
- **Keep:** a handful of calls (a small edit, one lookup), steps that each need the one before, and whatever needs the person.
- Cut by context, not by job title: one module, one question, one change that a subagent can finish alone.
- A question from another session, while you work: the skill `peer-messages`, Answer, says when a subagent takes it.
- Size it: one for a lookup, 2-4 for a survey, at most 5 at once; one reviewer for 3-4 builders.
- For 3 or more, first save the plan and briefs (`python3 tooling/agent-kit/daily.py note --stream <yours> --note "..."`); read them again after a compaction.

`docs/ORCHESTRATION.md` has the roles, what each returns, and this repository's own agents. Where it says workers are off, only
the agents it names get work; with no such line, all do.

## 2. Pick the tool

| Tool | Use it for |
|------|------------|
| `subagent_user` | an agent of this repository (`.dsh/agents/`) that fits; `list_useragents` shows them. First choice |
| `subagent` | everything else. It sees nothing of this conversation: the brief is all it knows |
| `subagent_fork` | a short step that needs this conversation. It gets the completed turns, not the current one, and carries them all in every call |
| `workflow` | only when the person asks for a workflow |

## 3. Start

- Start independent ones together, in one message. Each call returns a name at once and the work runs in the background.
- Give a short `name` (`fix-login`): lower-case letters, digits, hyphens, unique among yours.
- The whole tree shares one capacity (8 unless changed). Just start them: a refusal says it is full. `list_agents` prints
  every agent this session ever had, so call it only for a name you lost. How deep subagents may start their own is limited too.
- A subagent starts in your working directory and sees your files change. So every writer gets its own worktree, and no two
  write the same path.
- A worktree separates only the repository's files. Whatever else its commands reach is shared and real: the home folder,
  caches, sign-ins, databases, ports. The brief of anyone who runs something says what to use instead.

## 4. The brief

Write it, and every follow-up, as the skill `paratactic` says (K14). A subagent has no `skill` tool, so the brief names the
file. A filled-in one:

```text
Goal: `export --csv` quotes a field that holds a comma, so spreadsheets open the file right.
Owns: src/export/ and tests/export/ in the worktree /work/shop-csv. Write nowhere else.
Start: Run `python3 tooling/agent-kit/worktree.py start csv --from HEAD` in /work/shop. Then work there
  with absolute paths.
Shared: Run every test and command with HOME=/tmp/csv-home and port 8099. The worktree uses the clone's .venv, so show
  first that the tests import /work/shop-csv/src.
Decided: Use only the standard library. The column order stays. Do not reopen these.
Done when: All hold. 1. A new test fails without the fix and passes with it. 2. `make test-export` passes.
  3. The change is committed through the gates.
Return: Read .agents/skills/paratactic/SKILL.md first. Put READY or NOT READY and the commit on the first line. Then give
  the test output, then what is open. Stay under 500 words. Name a file for long logs.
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

1. Its answer is in the notice, or in the message it sent just before.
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
