# 2026-12-24 — host-key-check

## Context 6ff40a05479a

<!-- agent-kit:context:begin -->
Branch: v1.0
Revision: 6ff40a05479a200497b8edaa3d1093ee80cf3896
Scope: checkout
Verification: not-recorded
Integration: unknown
Target: unknown
Integration-evidence: none
Deployment: unknown
Owner: repository
<!-- agent-kit:context:end -->

- [branch: v1.0] [rev: 6ff40a05479a] Added the SSH host key check (trust on first use, changed key refused before authentication) and ssh-mcp trust.
- [branch: v1.0] [rev: 6ff40a05479a] Verified: lint, build, 793 unit tests including real handshakes against an in-process server, 4 of 4 e2e shards, and the trust prompt in a real terminal (no, yes).
- [branch: v1.0] [rev: 6ff40a05479a] Found, not fixed: Windows CI runs no unit tests; tests/integration is run by nothing and has one test that already failed at 6ff40a0.
- [branch: v1.0] [rev: 6ff40a05479a] Memory: reviewed; updated.
- [branch: v1.0] [rev: 6ff40a05479a] Lessons: reviewed; no new lessons.
- [branch: v1.0] [rev: 6ff40a05479a] Decisions: reviewed; updated.
