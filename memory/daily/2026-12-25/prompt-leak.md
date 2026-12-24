# 2026-12-25 — prompt-leak

## Context b7c8185913eb

<!-- agent-kit:context:begin -->
Branch: v1.0
Revision: b7c8185913eb9af0e2d69f59e6625efd7904c144
Scope: checkout
Verification: not-recorded
Integration: unknown
Target: unknown
Integration-evidence: none
Deployment: unknown
Owner: repository
<!-- agent-kit:context:end -->

- [branch: v1.0] [rev: b7c8185913eb] Fixed internal prompt markers in the output of multi-line commands, reported by session-4477dc20 and reproduced on Docker sshd first. Both prompts are now silent.
- [branch: v1.0] [rev: b7c8185913eb] Verified: lint, build, 800 unit tests, 4 of 4 e2e shards with new multi-line cases; real logins with bash, zsh, dash and ash. ksh only in a local terminal. Windows shells unchanged and untested. Not released.
- [branch: v1.0] [rev: b7c8185913eb] Memory: reviewed; unchanged.
- [branch: v1.0] [rev: b7c8185913eb] Lessons: reviewed; no new lessons.
- [branch: v1.0] [rev: b7c8185913eb] Decisions: reviewed; no new decisions.
