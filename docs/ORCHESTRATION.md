# Orchestration contract

<!-- agent-kit:orchestration:begin -->
## Lead and workers

Read this before you hand work to a subagent, a teammate or another session.
The session the person talks to is the lead. A worker gets one brief, works in
its own context, and returns one result. `docs/EXECUTION.md` says how to run
and wait for a job; this file says what to hand out, how to brief it, and what
comes back.

## When to delegate

- Must: reading, searching, test runs and reviews whose output the lead does
  not need line by line go to workers, in parallel when they are independent.
- Must: one writer per path. A writer owns a path set no other worker writes,
  named in its brief, and works in its own worktree.
- May: a build or fix that is self-contained and has a check that proves it.
- Must not: dependent steps, edits to the same file, and small tasks (a
  handful of tool calls) stay with the lead; so does anything that needs the
  person.
- Split by context, not by role: give a worker the slice it can finish alone
  (one module, one question, one change), not a job title.

## Roles and who does them

A worker takes one of three roles. The role sets its brief and its result:

- Scout: reads and searches, read-only; answers FOUND, NOT FOUND or PARTIAL
  with `path:line` evidence.
- Builder: makes one change in its own worktree (below), test first, through
  the gates; answers READY or NOT READY with the commit and the checks it
  ran; never pushes.
- Reviewer: reads a change read-only in a clean context; answers SHIP or
  NO-SHIP with the evidence for each finding.

Who does a role, in this order:

1. The repository's own role for it: the one a `worker.<role>` line below
   names, else an agent in `.dsh/agents/<name>.md` whose description
   fits (spawn it with `subagent_user`).
2. Else a general subagent (DeepSeek Harness: the `subagent` tool, or
   `subagent_fork` when it needs this conversation), with the role's brief
   and result in its prompt.
3. A role the repository needs again and again: write it as
   `.dsh/agents/<name>.md`; Foundry's optimizer improves it from
   observed failures, on request.

A skill's agents are never repository workers. The supervisors and workers
of `/kit upgrade` and of Foundry's runs do only their skill's job: the
DeepSeek Harness Host starts each only as a step that job issued, and refuses
any other start of one.

## The brief

A worker knows only its brief and the repository's instruction files, and some
workers skip those: put a rule it must follow in the brief. Every brief names:

- Goal: the outcome, in a sentence or two.
- Owns: the paths it may write, or "read-only".
- Start: the worktree, and the commit or branch it starts from.
- Decided: what is settled and what is ruled out, so it does not reopen them.
- Done when: the checks that prove it (a test, a command, a criterion).
- Return: the result below, and where large output goes.
- Rules: a worker records no standing rule. When the person's own words reach it,
  it returns them, and its lead records them (K11).

A one-line brief ("look into X") duplicates work and drifts in scope.

## The result

- The first line is a status: READY or NOT READY (a build), SHIP or NO-SHIP
  (a review), FOUND, NOT FOUND or PARTIAL (a search).
- Then the evidence: what was checked, how (commands, `path:line`), and what
  it showed, in about 1-2k tokens.
- Anything bigger (lists, logs, transcripts) goes to a file the result names.
- Failures are stated as failures: a skipped check, a red test, a guess. A
  worker never reports done for work it did not verify.
- The lead checks the claim (the commit, the test output), not only the text.

## Context budget

- The lead keeps conclusions, not file dumps: ask workers for findings and
  paths, not file contents.
- Before a fan-out of 3 or more workers, write the plan and the briefs in the
  lead's stream note (`python3 tooling/agent-kit/daily.py note --stream
  <stream> --note "..."`), and re-read it after a compaction.
- More than about 5 workers at once means two levels: a few sub-leads, each
  with its own workers and one result for the lead.

## Concurrency and cost

Workers cost tokens, several times what one session spends. Size the fan-out
to the task:

- One worker for a lookup, 2-4 for a survey, at most 5 at once by default.
- Writers: no more than there are disjoint path sets.
- One reviewer per 3-4 builders, each in a clean context.
- A worker that stopped part way (a turn cap, an error) is resumed with what
  it needs (DeepSeek Harness: `send_message` to it), not restarted from
  nothing.

## The main chat stays free

The person can talk to the lead at any time; workers never block that.

- Workers run in the background, unless the lead cannot take its next step
  without the answer.
- A new message from the person is answered before more fan-out.
- When a worker finishes, tell the person one line: which worker, its first
  line word for word, and what happens next. The full result stays with the
  lead, or in the file it names.
- A decision that is the person's comes up through the lead to the person;
  neither the worker nor the lead makes it for them.
- Background maintenance (kit upgrades, foundry runs) follows the same rule:
  one line to the person, the full report in a file.

## Worktree start point

- A writer's worktree starts from the trunk, not from the lead's working
  tree: `python3 tooling/agent-kit/worktree.py start <name>`.
- To build on the lead's work, commit it, then start from that commit:
  `worktree.py start <name> --from HEAD` (or name the commit). Uncommitted
  changes are not carried, and ignored files (`.env`, build output, local
  caches) are absent in a new worktree.
- The lead lands the result. A worker never pushes, merges, bumps a version,
  or deletes what it did not create.

## Background maintenance

Kit upgrades and Foundry runs are jobs of the DeepSeek Harness bundle
(`/kit upgrade`, `/kit optimize`, `/kit replay`), started from an
enrolled main session; nothing runs headless:

- The Host issues each agent a job needs as a step (`nested_steps.py`,
  `dsh_steps.py`): its role, brief, tree, deadline and budget, on the
  session's provider, model and effort. A step works only in its own tree,
  never pushes and messages no other session; its result is checked against
  its record.
- Only the job's Python lands what a step committed, once the gates pass,
  and only after the person's explicit publish command.
- Every job and agent runs on the session's provider, model and effort; no
  agent file or config chooses another (a file that pins a model is refused
  and `.agents/models.json` is not read). `jobBudgetTokens` in the plugin's
  configuration (default 2,000,000) caps a job and its descendants in tokens;
  missing usage is unknown, not zero.
- `/kit status` says whether this checkout is enrolled;
  `/kit recover` closes the records of a Host that died. Each job's
  `status` command names its report.

## How workers run

On DeepSeek Harness, `subagent` starts a worker that runs in the background
and notifies the lead when it ends; `send_message` steers or resumes it.
Start independent workers in one message. Without notified workers, do the
work in the lead, step by step, or report the blocker; never start a
detached worker and poll it.

The kit refreshes this block on every install; text outside the block is
the repository's own. The kit ships only generic or kit-job agents, all
kit-managed (`kit-` prefix; the upgrade agents protected, the rest evolvable
by Foundry), such as `kit-skill-builder` (builds and evaluates a skill); a
repository's workers are its own roles.

The committed `tooling/agent-kit/upgrade.conf` names the repository's agent
for a role: `worker.scout=<agent>` (`worker.builder`, `worker.reviewer`);
`workers=off` keeps the lead from handing work to a general subagent. Each
setting gets a line below, and the lead briefs the agent it names for that
role, with the role's brief and result.
<!-- agent-kit:orchestration:end -->
