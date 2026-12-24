# Agent Communication (AC)

What sessions write each other about work is recorded by itself, in Git, on both sides, and can be searched from either.
**The records are not among the files:** they are in the clone's own ref `refs/agent-kit/ac`. `ac.py show` and `ac.py search`
are how to look at them.
You ask, answer and work as before: AC adds no approval, no acknowledgement and no refusal. A person asks an agent
directly without any of this.

## Ask

Put the work id on a line of its own under the first line. A message without one is sent and recorded all the same.

```text
ASK: <what you need, for which target>
AC <work-uuid> r1
Answer with result, proof and what remains. Guide: <path of this file>
```

- `python3 tooling/agent-kit/ac.py id` prints an id. One id per outcome you want. A changed request is the next revision
  (`r2`); sending the same request again keeps id and revision.
- The messageId the transport returns names one delivery. The work id names the work.

## Answer

Start with `ANSWER: AC <work-uuid> r<n>`, with the id and revision you were given, then three things:

1. **Result:** what is true now, and for which target. Name the last step you proved: *prepared* (local), *published*
   (remote), *applied* (the target changed) or *verified* (you saw it work).
2. **Proof:** the smallest thing the other side can check: file and lines, commit, run and attempt, or what you saw and
   when. No keys, no private text, no raw logs.
3. **Remaining:** what is uncertain, failed or skipped, and who does it next. Nothing left: say so.

```text
ANSWER: AC <work-uuid> r1: <result and target>
Proof: <reference> shows <what>
Remaining: <nothing, or the gap and its owner>
```

A question of fact needs one sentence and its source. If you cannot tell whether something already happened, look at the
target before doing it again. An accepted message or a green build does not prove that anything was applied.

## Look it up

Run `python3 tooling/agent-kit/ac.py`; `--repo <path>` before the command reads another repository on this computer, also
one without the kit.

```sh
ac.py search 'who repeats a job twice' --peers           # by meaning and words, also in the repositories of your peers
ac.py search --from <name or id> --to <name or id> --since 2026-01-31 --until 2026-02-02 --timezone Asia/Tokyo
ac.py search --work <uuid> --revision 1 --full           # one request and its answers; --message <id>, --kind, --project
ac.py phonebook 'who sets up machines?'                  # sessions by name, repository, role or what they were asked
ac.py workbook --state answered                          # what you asked for: owner, revision, delivery, outcome
ac.py inbox                                              # what you were asked, and whether you answered
echo '<proof>' | ac.py update --work <uuid> --state verified     # the outcome: reported, blocked, unknown, cancelled too
echo '<what it does>' | ac.py role --session <name or id>
ac.py show                                               # the newest records, whole; `show <id>`: those of a message or work
ac.py status                                             # whether text is stored here and why, and what is only here
ac.py export <new folder>                                # every record as a file
```

Dates are whole days in `--timezone` (UTC unless given); full times need an offset. The `engine` field says how a query
was ranked: sentence vectors need macOS with Apple's on-device English model, and everywhere else the search goes on with
words and related words. `workbook` gives a new revision's older one as replaced, and marks with `reconcile` what must be
checked before anyone repeats it. In `inbox`, only the claim `new` starts work: `repeat` is the same request again. An
answer belongs to the message it replies to (`inReplyTo`, where the message tool has it), else to the work id it names; one
with neither is matched to the newest open request between the two sessions and marked `guess`. A record keeps the
message's `threadId` too; threads and work ids are separate.

## What is stored

| Where | What |
|-------|------|
| the sender's clone | each accepted message, with its text where that is allowed |
| the receiver's clone | who sent which message, for which work; never the text |
| `refs/agent-kit/ac`, in Git | the records, one small file each, never changed; one ref for all worktrees of the clone |
| the clone's Git folder, `agent-kit/ac/` | drafts, names and paths of the sessions met, and a record Git could not take yet |

Records are in no branch and in no commit of yours. `git status`, commits, merges and hooks never meet them. With Git
alone: `git log refs/agent-kit/ac`, `git show refs/agent-kit/ac:<record>`. `git log --all` lists the ref too.

**Sharing.** `git clone`, `fetch`, `pull` and a plain `push` leave the records out, so each clone has its own until you run
`ac.py sync` (`--remote <name>`, else origin). It takes the remote's records, joins them with yours and pushes the result to
the same ref there, through your own Git and never by force; run it in the other clone too. Every record is a file of its
own, so nothing can conflict: when two clones wrote an outcome for one work, both stay, the first that closed it holds, and
`reconcile` marks a contradiction. Nothing is sent on its own; `ac.py status` says how many records are only here.
`git push --mirror` sends every ref, this one too, and asks nobody about text.

**Privacy.** Text is stored where only you can read it: a repository without a remote, or private on GitHub (asked through
your own `gh`, at most once a day). `ac.py sync` asks again each time: it publishes text only on an answer from that moment. In any other repository, or when that cannot be told, a record holds ids, times and
kind only, and an outcome or role no words. The owner decides otherwise with `git config agent-kit.ac-bodies on` (or
`off`), or for every clone with `ac-bodies=on` in the committed `tooling/agent-kit/upgrade.conf`. `sync` sends nothing while
any record, an older one too, holds text and text is off or nobody knows who reads the remote. Then the owner turns text
on, or `ac.py strip-text` begins the records anew without text and names; Git deletes the old ones here with its next
cleanup, and what was pushed before stays there. A message that looks like it holds a key or a password is never stored
with its text. That check is a safety net and cannot know every key, so do not send any. `git config agent-kit.peers off`
turns recording off for a clone.

## Without the kit plugin

Where nothing records by itself (another harness), do it by hand. `ac.py prepare` reserves a request once and prints the
message to send; `ac.py accept` records that it was sent. `ac.py record` takes any message as JSON, and `ac.py receive`
takes a request from its sender's repository and says whether it is yours to start. `ac.py <command> --help` has the rest.
If you do not know whether a message went out, check with the other side; never send it again just to have a record.

Records of the earlier prototype (files in `memory/ac/logbook` and its sisters and in `memory/kac`, headers
`KAC <uuid> r<n>`) stay where they are, committed or staged, and are read with the new ones.
