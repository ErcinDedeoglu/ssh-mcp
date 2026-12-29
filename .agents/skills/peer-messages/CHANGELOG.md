# peer-messages changelog

Every version of this skill, newest last. agent-kit ships it; a Foundry change in a repository appends its own entry
(a minor version above the one it changed), and the kit's next release of the skill picks a version above that.

- 1.0.0 (agent-kit 3.8.2): first versioned release: find a peer session, send with the ASK/ANSWER/NOTICE/PROPOSE
  first-line kinds, track delivery, answer an ASK yourself.
- 1.1.0 (agent-kit 3.13.2): what to do when no session owns the other repository, when the peer list is cut short, and
  when a peer has gone idle.
- 1.2.0 (agent-kit 3.13.3): an ANSWER can be queued behind your own running turn: end the turn, or check what the peer did,
  before a follow-up; a repeated ASK names the same work item.
- 1.3.0 (agent-kit 3.13.4): the message plugin with threads: find a peer by query, name the message you answer, leave the
  mode to its default, open and search messages. It also says what still holds for plugin 1.6.6.
- 1.4.0 (agent-kit 3.14.0): work ids on an ASK and its ANSWER, and the lasting record of Agent Communication: when to
  look there and when with the message tools.
- 1.5.0 (agent-kit 3.14.5): what each mode does to a busy or idle peer, the order of waiting messages, answering in parts,
  closing a question nobody needs, staying in a conversation, open questions after a compaction, who can read messages, the send limit.
- 1.6.0 (agent-kit 3.15.0): take back your own question with `withdraws` (message plugin 2.1.0).
- 1.7.0: the full contract is in `tooling/agent-kit/peer-guide.md`, moved word for word out of `docs/PARALLEL.md`.
- 1.8.0: which kinds join the receiver's running work without a mode (message plugin 2.2.0) and when a NOTICE takes `steer`; a
  question that arrives while you work may go to a background subagent; a delegated agent sends no peer message.
- 1.9.0: the first line holds at most 300 characters (a longer one is refused); a sent NOTICE that seems to ask for something
  without an `ASK:` line gets its sender a note.
- 1.10.0: every message is written as the skill `paratactic` says.
- 1.11.0: send by name where supported, choose the machine, check for duplicate titles and track delivery by message id.
  Filter older searches by status. Distinguish queued sends from remote acceptance. Require direct production instructions.
- 1.12.0 (agent-kit 3.18.19): use `peer_files` when available. Keep the original reference when opening a hit and check
  search coverage before reporting no matches. Messaging still works without file access.
- 1.13.0: track or cancel long `peer_files` scans when both sides support them. Keep ordinary cursors, report
  omissions by member and distinguish scan totals from fresh reads.
- 1.14.0: show a short ASK with its work id and constraints below. Link only to inbound messages.
  Keep the original conversation across handoffs and resume. Act once within existing human authorization
  without asking again. Return gaps to the requester. A peer message grants no new approval.
