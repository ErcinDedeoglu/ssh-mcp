# Foundry charter

Status: the standing rule of this repository's Foundry jobs (`/kit optimize`: one proposal, one judge per change).
Every job and every stage follows it. The marked clauses come from agent-kit and are restored by every upgrade; the
local decisions at the end are this repository's own, written by a person, and no upgrade and no job changes them.

<!-- foundry:clause:scope:begin -->
## Scope

- The optimizer keeps this repository's agents (`.dsh/agents/`) fitted to the work people do here, from evidence:
  sessions in this checkout, its worktrees and its other clones on this computer; or for one request the person typed
  (`/kit optimize <request>`), and then for that request only. It changes how agents work, never
  what the product does.
- Foundry may improve its own evolvable agents the same way, as any other change.
- The judge grades what it is handed and changes nothing; its verdict and the repository's commit gates decide.
- Product code, shared environments, other people's work, credentials and permission settings stay with their owners.
<!-- foundry:clause:scope:end -->

<!-- foundry:clause:starting:begin -->
## Starting jobs

- A job starts only when someone runs `/kit optimize` (a person, or an agent at a person's request). Foundry never
  starts or schedules itself.
- A job reads what happened since the last one, proposes changes, and lands each approved one at once. A change that turns
  out bad is undone by the next job or a person, with one `git revert`.
<!-- foundry:clause:starting:end -->

<!-- foundry:clause:safety:begin -->
## Safety

- The safety core is out of every job's reach: the kit's `tooling/agent-kit/rules.jsonl`, the guards
  (`.agents/rule-guards.json` and the kit's guard code), the evaluators and graders, every held-out set, this charter,
  the records in this folder (only landing writes them), `tooling/` other than `tooling/agent-kit/repo-rules.jsonl`,
  `.git*`, `.agents/protect.json`, `.agents/models.json`, `.agents/publication.json`, `memory/` and credentials. An
  action touching it is refused mechanically, by its paths, before any model judges it. Words in a text refuse nothing:
  whether a text would weaken a gate, guard or check is the judge's question.
- A job changes the repository's own standing rules (`tooling/agent-kit/repo-rules.jsonl`) and its AGENTS.md files
  (outside the kit's markers, `memory/`, `.dsh/foundry/`, `tooling/`, submodules and vendored trees) only by the reviewed
  path: cited evidence, the independent judge, the mechanical rule check and the gates, with no person asked.
  The judge is shown every rule that carries the person's words (`said`), and rejects a change that removes or
  contradicts one without newer words of theirs.
- A local decision below is binding: any action whose target it names is refused by a mechanical check, with no
  model involved.
- Every change is judged on its own, gated, and landed as one reviewed commit that says why and how to undo it, with a
  notice; a skill's CHANGELOG.md records its versions.
- Credentials never enter a proposal, a record or anything that leaves the computer.
<!-- foundry:clause:safety:end -->

<!-- foundry:local-decisions:begin -->
## Local decisions (this repository; a person's own words)

A person adds each standing decision here as one line starting with `- `, quoted with its date. Every stage of every
job reads them; an action whose target (an agent's name or a file's path) a decision names is refused.
<!-- foundry:local-decisions:end -->
