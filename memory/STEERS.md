# Repository steers

Explicit user direction for this repository: corrections and confirmations, newest
first. Record the user's own words with date and scope; do not turn a paraphrase
into authority. Redact secrets. Mark superseded directions and link replacements.
Standing wishes also become repository rules, at once (K11).

<!--
- Rule: <imperative>
  Why: user, <YYYY-MM-DD>: "<verbatim quote>"
  Applies: <scope and trigger>
  Evidence: <conversation or user-approved record>
-->

- Rule: security fixes must not get in the way of normal use.
  Why: user, 2026-12-24, on the missing host key check: "propose a solution without distrupting the user experience."
  Applies: host key check design; worth asking of every security change
  Evidence: [decision](DECISIONS.md), "Trust host keys on first use"
- Rule: find out whose fault a problem is; report it if it is Agent Kit's, fix it if it is ours.
  Why: user, 2026-12-24, on the hook setup of new clones: "if agent kit, report it. they should fix it. if our repo problem, you should find way to fix it."
  Applies: problems at the border between this repository and the kit
  Evidence: conversation of 2026-12-24
- Confirmed: every npm release so far was approved one by one: 1.7.0 "gogo", 1.7.1 "go", 1.7.2 "Release 1.7.2 now". None of them allows the next release.
