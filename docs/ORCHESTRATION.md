# Orchestration contract

<!-- agent-kit:orchestration:begin -->
## Lead and workers

The session the person talks to is the lead; a worker is a subagent it hands work
to. The skill `use-subagents` (`.agents/skills/use-subagents/SKILL.md`) says when
to hand work out, with which tool and brief, and what to do until it is landed:
load it first. This file holds what both sides rely on: the roles, the result,
the worktree and this repository's own agents.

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
   fits.
2. Else a general subagent, with the role's work and result in its brief.
3. A role the repository needs again and again: write it as
   `.dsh/agents/<name>.md`; Foundry's optimizer improves it from
   observed failures, on request.

A skill's agents are never repository workers. The supervisors and workers
of `/kit upgrade` and of Foundry's runs do only their skill's job: the
DeepSeek Harness Host starts each only as a step that job issued, and refuses
any other start of one.

## The result

- The first line is a status: READY or NOT READY (a build), SHIP or NO-SHIP
  (a review), FOUND, NOT FOUND or PARTIAL (a search).
- Then the evidence: what was checked, how (commands, `path:line`), and what
  it showed, in about 1-2k tokens.
- Anything bigger (lists, logs, transcripts) goes to a file the result names.
- It is written as `.agents/skills/paratactic/SKILL.md` says (K14).
- Failures are stated as failures: a skipped check, a red test, a guess. A
  worker never reports done for work it did not verify.
- A worker records no standing rule. When the person's own words reach it, it
  returns them, and its lead records them (K11).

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

## Worker settings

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
