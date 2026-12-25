# 2026-12-25 — safe-stdin

## Context abee2916cd1d

<!-- agent-kit:context:begin -->
Branch: v1.0
Revision: abee2916cd1dbff701daa18a35da2ab6ae1a1e92
Scope: checkout
Verification: not-recorded
Integration: unknown
Target: unknown
Integration-evidence: none
Deployment: unknown
Owner: repository
<!-- agent-kit:context:end -->

- [branch: v1.0] [rev: abee2916cd1d] POSIX stdin now travels as base64 inside the command, so unread input is never executed; commands run through eval, so trailing comments, heredocs and line breaks no longer hang.
- [branch: v1.0] [rev: abee2916cd1d] Verified: lint, build, 814 unit tests (wrapping run in a real local sh), 4 of 4 e2e shards, and SSH logins with bash, zsh, dash and ash including binary and 1 MB input. Windows shells unchanged and untested. Syntax errors on dash and ash still stall, as in 1.7.1. Not released: waiting for the user.
- [branch: v1.0] [rev: abee2916cd1d] Memory: reviewed; unchanged.
- [branch: v1.0] [rev: abee2916cd1d] Lessons: reviewed; no new lessons.
- [branch: v1.0] [rev: abee2916cd1d] Decisions: reviewed; no new decisions.
