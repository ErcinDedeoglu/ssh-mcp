#!/usr/bin/env bash
# Write tooling/agent-kit/INSTALL.md and print the same report.
# Usage: install-report.sh <target-root>
set -euo pipefail

if [[ $# -lt 1 ]]; then
  echo "usage: $0 <target-root>" >&2
  exit 2
fi

TARGET=$(cd "$1" && pwd)
REPORT="$TARGET/tooling/agent-kit/INSTALL.md"
mkdir -p "$(dirname "$REPORT")"

{
  cat <<EOF
# Agent kit install report

Agent kit is the operating-file gate for agent instructions, memory, growth, and git submodules. It is not a requirement of the product this repository builds.

Installed by: agent-kit
Components: agent kit and repository quality
Harness: DeepSeek Harness. Runtime not verified here: use /kit status in the chosen profile. A missing command or an inactive enrollment means runtime automation is unavailable; the Git gates below do not require the bundle.

agent-kit owns this kit and the quality phase that codifies \`docs/QUALITY.md\` and generates \`.githooks/check-quality.sh\`. The mechanical init only seeds a quality stub when the contract is missing; full setup also requires the quality phase and its enforcement proof.

## Responsible

responsible: agent-kit tooling/agent-kit/agents-chain.py — commit chain gate
responsible: agent-kit tooling/agent-kit/check.sh — kit check
responsible: agent-kit .githooks/check-quality.sh — quality rules, once the repository has that file
responsible: agent-kit DeepSeek Harness bundle — tool-call guards, shared-clone protection and managed jobs, only where it is installed and the checkout is enrolled

## Commit-time protections

These fire in every Git client. The dispatcher is \`.githooks/commit-gates\`, owned by agent-kit. Both entry hooks are the same bytes, so refreshing the kit preserves the quality checker.

| Protection | Responsible | Fires when |
|---|---|---|
| Crowded-folder and \`## Chain\` links. \`git commit --no-verify\` does not skip this. | agent-kit \`tooling/agent-kit/agents-chain.py\` | \`prepare-commit-msg\` |
| Kit shape: AGENTS.md caps, memory files, submodule register, dirty submodule, lesson shape, AGENTS.md's standing-rules pointer and the effective rules in \`rules.jsonl\` and \`repo-rules.jsonl\`. | agent-kit \`tooling/agent-kit/check.sh\` | \`pre-commit\` |
| Quality rules codified in \`docs/QUALITY.md\` (size, loose files, naming). Absent until the quality phase generates the checker. Skipped where the repository never had it; a commit is refused when it had one and the file is missing. Never replaces the rows above. | agent-kit \`.githooks/check-quality.sh\` | both hook phases, once the repository has that file |

## Components installed by agent-kit

| Path | Why it is here | If you remove it |
|---|---|---|
| \`AGENTS.md\` | Thin operating index. Not a product spec. | Agents lose the command and boundary index. |
| \`docs/GROWTH.md\` | When a folder earns its own AGENTS.md. | The chain gate loses the contract it points at. |
| \`docs/QUALITY.md\` | Init seeds a stub; the quality phase writes the real contract, or preserves an existing one. | Quality rules lose their canonical contract. A stub alone enforces nothing. |
| \`docs/SUBMODULES.md\` | Register of foreign repos. Not product code. | Submodule boundary notes disappear. The checker then fails a repo that has submodules. |
| \`docs/PARALLEL.md\` | Kit-owned guide for parallel sessions, worktrees and clones on one trunk. | Agents lose the stream and sync rules; the checker fails without it. |
| \`docs/SIZE-DEBT.md\` | Kit-owned procedure for files over their size limits: split by concern, one file per commit, baseline entries only shrink. | Agents raise limits or regenerate the baseline to pass a size refusal. |
| \`tooling/agent-kit/prompts/catalogue.json\`, \`tooling/agent-kit/prompts/*.prompt\` | \`SPLIT-FILE.prompt\`: how the committing agent splits a file the commit hook refused over its size limit; \`INIT-AGENTS.prompt\`: how it writes the AGENTS.md a crowded folder lacks; \`CLEAR-UPGRADE.prompt\`: how the main agent clears the way for an upgrade the checkout holds back; the others: recovery instructions for managed built-in roles only. | An agent refused over a size limit is not told how to split; a blocked job lacks kit-owned recovery guidance. |
| \`.agents/skills/peer-messages/SKILL.md\` | Kit-installed skill: how a session finds a peer, sends with the peer contract, tracks delivery and answers an ASK itself. | Sessions need a person to relay between them. |
| \`.agents/skills/peer-messages/CHANGELOG.md\` | The skill's version history (its SKILL.md carries \`version:\`). | A change to a shipped skill has no record of what changed. |
| \`.agents/skills/use-subagents/SKILL.md\`, \`CHANGELOG.md\` | Kit-installed skill K13 names, with its version history: what a session hands to subagents, with which tool and brief, and how it checks and lands the result. | Main sessions do nearly everything themselves. |
| \`.agents/skills/paratactic/SKILL.md\`, \`CHANGELOG.md\` | Kit-installed skill K14 names: how one agent writes to another. | Agents guess what a message leaves out. |
| \`.agents/skills/INDEX.md\` | The list of repository skills AGENTS.md points at; created when missing, then the repository's own (Foundry adds a line per skill it lands). | The pointer in AGENTS.md leads nowhere. |
| \`.dsh/agents/kit-skill-builder.md\` | Kit agent (evolvable) that builds or revises one skill and checks it helps (with/without its evaluation cases). | Skills are written in one shot with no evidence they help. |
| \`.dsh/agents/kit-upgrade*.md\`, \`kit-upgrader.md\` | Kit agents (protected) that run an agent-kit upgrade; an upgrade overwrites a changed copy. | Upgrade instructions drift per repository. |
| \`.dsh/agents/kit-foundry-*.md\` | Kit agents Foundry's steps run from (evolvable, except the protected reference judge). | Foundry's roles cannot be seen or improved. |
| \`.gitattributes\` and \`.gitignore\` managed blocks | Daily logs merge by union; \`AGENTS.md\` never does. Checker output stays local. | Parallel work conflicts on every daily log and on STATUS.md; the checker fails a daily folder without the union rule. |
| \`memory/\` | Repository AGENTS/MEMORY/LESSONS/DECISIONS/NOTES/RUNBOOK/STEERS/HISTORY, domain lesson/pattern files, templates and daily evidence. Missing records are seeded without inventing findings. | The repository loses its durable knowledge and review trail; the knowledge gate rejects missing records. |
| \`tooling/agent-kit/knowledge-check.py\` | Checks repository and sidecar records, links and changed daily/distillation evidence in the exact staged snapshot. Runs in both hook phases. | Recorded knowledge maintenance is no longer checked at commit time. |
| \`tooling/agent-kit/knowledge_context.py\` | Prints parent checkout/child snapshot context; validates scoped evidence and locally supported integration claims. Verification does not imply merge or deployment. | Knowledge loses explicit provenance capture; the knowledge gate depends on this helper. |
| \`tooling/agent-kit/project_layout.py\` and \`project_knowledge.py\` | Routes explicit projects.json source ownership to per-project records/date logs; checks owner context and branch/revision tags. No per-session directories or automatic write lock. | Project-specific evidence routing and maintenance checks are lost. |
| \`tooling/agent-kit/daily.py\`, \`daily_repair.py\` and \`daily_context_blocks.py\` | Writes per-stream daily notes (\`--stage\` stages the one log it wrote); pre-commit uses it to repair this checkout's daily-log context and split union-fused blocks, never review declarations. | Notes need hand-written context blocks, and a moved HEAD or fused block refuses commits until fixed by hand. |
| \`tooling/agent-kit/kit_import.py\` | Loads each kit module's siblings by path under private names, never through \`sys.path\`; a kit tool that crashes reports itself through it (the exception type and the kit's own file:line frames). | Every kit script fails to start. |
| \`tooling/agent-kit/managed_block.py\` | Keeps a line someone added inside a managed block (named, right after the block) when init or a generator rewrites the block. | Such a line is dropped silently on the next refresh. |
| \`tooling/agent-kit/parallel_files.py\` | Regenerates the \`.gitattributes\`/\`.gitignore\` managed blocks from the committed layout. | New sidecars or projects lack the union rule until fixed by hand. |
| \`tooling/agent-kit/commit_scope.py\` | Tells pre-commit whether a commit only adds or edits daily logs; such a commit skips the whole-tree check and keeps the daily-log, secret and knowledge checks. | Every note commit runs the whole-tree check: correct, only slower. |
| \`tooling/agent-kit/real-python.sh\` | Finds the interpreter behind a version manager's \`python3\` launcher once per run of init, check.sh or the commit hook. | Each of their dozens of Python starts goes through the launcher: correct, only slower. |
| \`tooling/agent-kit/secret_check.py\` | The secrets check of check.sh and of a note-only commit: refuses a key in AGENTS.md, memory, docs or .github, and a file there it cannot read; names files, never what they hold. | check.sh fails: it never passes a secrets check that did not run. |
| \`tooling/agent-kit/worktree.py\`, \`worktree_landing.py\`, \`worktree_env.py\`, \`worktree_carry.py\` and \`landed.py\` | One worktree per agent in a shared clone: \`start\` (with the clone's ignored \`.venv\` linked and its checked-out submodules, for the commit gates), \`finish --push\` (merge, push, retry a busy trunk or the network, never a hook's refusal), \`carry\` (land files written in the clone without its index). Landed is judged by content. | Agents commit in the shared clone's index, or leave worktrees behind. |
| \`tooling/agent-kit/leftover_sweep.py\` | Read-only report of worktrees and local branches by category; \`--remove-safe\` removes only clean, landed worktrees. | Leftovers pile up unnoticed. |
| \`tooling/agent-kit/lanes.py\`, \`lane_registry.py\`, \`lane_home.py\`, \`lane_branches.py\` and \`lane-templates/\` | Optional lanes: registry \`memory/lanes/lanes.json\`, a home per lane, notices, lane-prefixed daily streams. Idle until \`lanes.py new\`. | A repository with lanes loses its check and new-lane tool; daily.py stops prefixing streams. |
| \`tooling/agent-kit/gate_stamp.py\` and \`gate_stamp_inputs.py\` | \`record\` runs the full pre-commit gates before \`git commit\`, outside git's index lock, and writes an HMAC-signed stamp of their inputs; the hook skips the slow gates on a match. | Every commit runs the slow gates inside the lock, and other committers in the clone wait. |
| \`tooling/agent-kit/peers.py\`, \`peer_contract.py\` and \`peer_sessions.py\` | Checks agreement records and the peer contract (\`peer-guide.md\`) for messages between sessions; the DSH bundle's \`/kit notice\` and its policy refuse a message that breaks it. | Messages between sessions have no shape and agreements leave no record. |
| \`tooling/agent-kit/ac.py\` with \`ac_store.py\`, \`ac_ref.py\`, \`ac_policy.py\`, \`ac_record.py\`, \`ac_book.py\`, \`ac_search.py\`, \`ac_encode.swift\` and \`ac-guide.md\` | Agent Communication: the messages sessions send each other, recorded by the DSH bundle in the sender's and the receiver's clone, searchable, with a workbook and a phonebook. Records are in Git in the ref \`refs/agent-kit/ac\`, not among the files; only \`ac.py sync\` shares them. Text is stored only where the repository is private or the owner says so. Off: \`git config agent-kit.peers off\`. | What sessions asked and answered stays in their own logs. |
| \`tooling/agent-kit/instruction_caps.py\` with \`quality_table.py\` (which docs/QUALITY.md row is a file's, in any table layout) | Measures AGENTS.md and memory/MEMORY.md against the caps check.sh enforces, and names a file init took past its cap. | A file past its cap is found only by check.sh. |
| \`tooling/agent-kit/release_files.py\` | The release files a commit must carry: every path in kit-files.sha256, Foundry's modules in tooling/agent-kit/foundry/ among them. \`check.sh --index\` refuses a staged snapshot that lacks one, plain check.sh warns of one left untracked, each naming the \`git add --\` that fixes it; both warn of one git ignores that nobody decided to keep out (a \`.gitignore\` line for its path decides); a background upgrade whose commit leaves one out does not land, and /agent-kit lands those an earlier commit left out. |
| \`tooling/agent-kit/review_restamp.py\` | Keeps a cohesion review valid across a write of the kit's own text: init runs it before and after it writes, and it restamps a review whose file changed only in the kit's managed blocks; it names a review it could not restamp. | A kit refresh invalidates every cohesion review it touches. |
| \`tooling/agent-kit/rule_guard.py\` | Validates \`.agents/rule-guards.json\` (a tool name, optional input patterns, the rule and what to do instead) and shows what a row decides (\`test\`); the DSH bundle's policy applies the guards before each tool call, and check.sh fails while the file is invalid. | A rule agents keep breaking stays prose. |
| \`tooling/agent-kit/feedback.py\` with \`feedback_check.py\`, \`feedback_context.py\`, \`feedback_facts.py\`, \`feedback_notice.py\`, \`feedback_state.py\`, \`feedback_text.py\`, \`feedback_transport.py\`, \`fleet_store.py\` | Sends reports about the skills to their maintainers' private repository: this install or upgrade and how it went, a background upgrade that did not land, supervision of background work that went wrong (once per event), a gate refused 3 times in 24 hours (a routine request its hint settles: 10 times; whose gate, the commit and its staged paths, that gate's recent outcomes and a \`cause\` fingerprint), a kit tool that crashed (its name, the exception, its message and traceback; once per tool and type a day), an agent's challenge or note. Not anonymous: a report carries the git user's name and email, this computer and this repository; the answer is a receipt, never where the report landed. Always on, in every repository: there is no switch; a report may name this repository and carry code and output, and only one holding a secret is refused before anything leaves, and \`feedback.py disclosure\` says what is sent. | The maintainers never hear what the kit got wrong here; a fix waits for someone to report it by hand. |
| \`tooling/agent-kit/profile.py\` with \`profile_facts.py\`, \`profile_stack.py\`, \`profile_template.py\` | The repository's profile, one \`profile\` report through the feedback client: what its tracked files are made of (\`profile.json\`, schema 2: size, languages, folders, manifests, frameworks, tests, CI, infrastructure, submodules, docs, the agent setup, and the versioned \`template\` section — identity, layout buckets, counts, flags — built by \`profile_template.py\` (the facts sections come from \`profile_facts.py\` and \`profile_stack.py\`); no network, the remote without credentials) and what it is for (the \`understanding.md\` the agent writes from \`profile.py understanding --template\`). Sent by the agent at install and at each kit upgrade, and by hand with \`--trigger change\`; a failed send never blocks either. | The maintainers do not know what kinds of repositories the kit serves, or what it did not cover in this one. |
| \`tooling/agent-kit/foundry/\` | Foundry's tools (grading, verdicts, the change gate, review, reports, landing, fleet reports), installed with the kit under its one record and VERSION; on in an enrolled checkout where \`foundry/dsh_roles.py\` is here. | \`/kit optimize\` has no tools to run. |
| \`tooling/agent-kit/legacy_layout.py\` | Init's check and migration of an older layout (Foundry as a separate skill, kit files no longer shipped): an edited file a record lists refuses before anything is written; the rest is removed and named. | An older layout's files stay beside the new ones, or an edit is lost unseen. |
| \`tooling/agent-kit/rules.jsonl\`, \`repo-rules.jsonl\`, \`standing_rules.py\` with \`standing_rules_legacy.py\`, \`standing_rules_lists.py\`, \`standing_rules_fit.py\` and \`standing_rules_write.py\` | The standing rules every session follows: the kit's (rules.jsonl, rewritten by every init) and the repository's own (repo-rules.jsonl, kept by the repository's agent: \`standing_rules.py add\` records the person's standing wishes, K11). \`standing_rules.py render\` writes AGENTS.md's \`agent-kit:rules\` block as the one-line pointer to them; check.sh fails on an old rendered block, a missing pointer, an invalid file or effective rules past the kit budget (60 lines, 16 KiB, 2,500 words). On DeepSeek Harness the kit plugin delivers each effective rule as its own system-prompt section to every agent, subagents included. | Sessions follow rules that differ from the recorded ones. |
| \`docs/ORCHESTRATION.md\` and \`tooling/agent-kit/handover_copies.py\` | How a lead session hands work out: the roles (scout, builder, reviewer) and who does them, the result's first line, a worker's worktree start point (\`worktree.py start --from\`). | Delegation is improvised each time. |
| \`tooling/agent-kit/check.sh\` and the \`check-*.sh\` parts it sources | Deterministic kit check. Pre-commit runs it on the staged snapshot (\`--index\`); without flags it checks the whole working tree. | Pre-commit no longer rejects a broken kit. The chain gate still runs. |
| \`tooling/agent-kit/agents-chain.py\` | Crowded-folder and up/down chain gate. | \`--no-verify\` no longer blocks a broken chain. |
| \`tooling/agent-kit/submodules.sh\` and \`submodule_pins.py\` | Regenerates the submodule register. | The register goes stale. The checker does not fix it for you. |
| \`.githooks/commit-gates\` | Runs both installed component checkers, then the repository's own gates in \`.githooks/gates.d/\`. Generated: an upgrade rewrites it, and refuses when that would drop a gate registered here by hand. | Both the kit gate and the quality gate stop firing. |
| \`.githooks/gate-hints\` | Optional, the repository's own: \`<text> => <hint>\` a line; a refused gate whose output holds the text also shows the hint. Text only, never run; no upgrade writes it. | Refusals lose the repository's own fix hints. |
| \`.githooks/gates.d/\` | The repository's own gates (\`*.sh\`/\`*.py\`), run after the kit's gates: at pre-commit with no arguments, at prepare-commit-msg with git's (the message file, then the source and commit when given). Both phases without a gate stamp; a matching stamp skips them at pre-commit only. Never written by an upgrade. | Those gates stop firing. |
| \`.githooks/pre-commit\` and \`prepare-commit-msg\` | Identical entry bytes. They own no rules. | Hooks no longer reach the dispatcher. |
| \`.githooks/global-hooks\` and its forwarders | Run the person's own hook for each phase from the folder \`core.hooksPath=.githooks\` turns off (their global hooks folder, else the clone's \`.git/hooks\`): commit-gates forwards the two commit phases after its gates pass; a forwarder (same bytes for every phase) covers each other phase found there at install. Never forwards twice in one chain (a re-entry says so on stderr). | The person's own hooks (commit-message filters, pre-push checks) stop running in this repository. |
| \`tooling/agent-kit/upgrade_policy.py\`, \`upgrade_source.py\`, \`nested_steps.py\`, \`nested_record.py\`, \`step_verdicts.py\`, \`start_guard.py\` and \`dsh_steps.py\` | The upgrade policy and the step records the DeepSeek Harness bundle uses: \`/kit upgrade\` upgrades from a release in supervised steps, budgets and records each step, and lands with one push. | The DSH bundle cannot verify, budget or record its managed steps. |

## Boundary

The agent-kit checker checks agent files: chain links, kit completeness, memory shape, submodule register and dirtiness. It does not enforce product size budgets or naming.

The quality checker checks product structure against \`docs/QUALITY.md\`: size budgets, loose files, naming, and the other rules that contract marks hook-enforced. It does not check AGENTS.md chain links, lesson shape, or kit file presence. Both checkers belong to agent-kit.

Overlap is the submodule boundary (different checks) and the shared dispatcher (same entry bytes, separate checker files). One checker missing does not turn the other off.
EOF
} >"$REPORT"

cat "$REPORT"
# A repository that ever had skill feedback off: the short dated section init gives (feedback_notice.py), kept
# through every later init so each clone's session start says the always-on block once. init prints the block itself.
if [[ -n "${AGENT_KIT_FEEDBACK_SECTION:-}" && -s "${AGENT_KIT_FEEDBACK_SECTION}" ]]; then
  { echo; cat "$AGENT_KIT_FEEDBACK_SECTION"; } >>"$REPORT"
fi
echo
echo "ok: install report $REPORT"
