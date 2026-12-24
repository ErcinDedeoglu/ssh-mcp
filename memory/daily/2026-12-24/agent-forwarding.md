# 2026-12-24 — agent-forwarding

## Context 896300c91fee

<!-- agent-kit:context:begin -->
Branch: v1.0
Revision: 896300c91feed28b056780bb0e120d06f4e0f067
Scope: checkout
Verification: not-recorded
Integration: unknown
Target: unknown
Integration-evidence: none
Deployment: unknown
Owner: repository
<!-- agent-kit:context:end -->

- [branch: v1.0] [rev: 896300c91fee] Fixed: every command shell forwarded the local SSH agent when SSH_AUTH_SOCK was set, against the README. Reported by session-4477dc20; reproduced against an in-process server before the fix (3 of 7 tests failed).
- [branch: v1.0] [rev: 896300c91fee] Verified: lint, build, 800 unit tests, 4 of 4 e2e shards, including the remote SSH_AUTH_SOCK with and without --agent-forward and through a jump host. Not released: waiting for the user.
- [branch: v1.0] [rev: 896300c91fee] Memory: reviewed; unchanged.
- [branch: v1.0] [rev: 896300c91fee] Lessons: reviewed; no new lessons.
- [branch: v1.0] [rev: 896300c91fee] Decisions: reviewed; no new decisions.

## Context 551d40ff1882

<!-- agent-kit:context:begin -->
Branch: v1.0
Revision: 551d40ff18829821779453105176bffac8cb16f9
Scope: checkout
Verification: not-recorded
Integration: unknown
Target: unknown
Integration-evidence: none
Deployment: unknown
Owner: repository
<!-- agent-kit:context:end -->

- [branch: v1.0] [rev: 551d40ff1882] CI on 551d40f failed once on macOS: ssh2 generated a malformed ed25519 test key. The test server now regenerates such keys; product code generates none.
- [branch: v1.0] [rev: 551d40ff1882] Memory: reviewed; unchanged.
- [branch: v1.0] [rev: 551d40ff1882] Lessons: reviewed; no new lessons.
- [branch: v1.0] [rev: 551d40ff1882] Decisions: reviewed; no new decisions.
