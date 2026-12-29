# use-subagents changelog

Every version of this skill, newest last. agent-kit ships it; a Foundry change in a repository appends its own entry
(a minor version above the one it changed), and the kit's next release of the skill picks a version above that.

- 1.0.0: first version: what to give away and what to keep, which tool, the brief with an example, working while
  subagents run, checking and landing a result, and what to do when one is refused or stops part way.
- 1.1.0: a question from another session may go to a subagent; the skill `peer-messages` says when.
- 1.2.0: a brief and its follow-ups are written as the skill `paratactic` says, the brief names that file for the report, and the
  example follows it.
- 1.3.0: distinguish a failed start from partial work, keep worker settings in force, check the index around gates
  and route worker updates through the requesting conversation.
- 1.4.0: distinguish waiting for child agents from collecting shell jobs. Workers must report results before they
  return. A missing required result means NOT READY for a builder.
