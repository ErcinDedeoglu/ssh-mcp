# 2026-12-26 — shell-exit

## Context e452bf3dc394

<!-- agent-kit:context:begin -->
Branch: v1.0
Revision: e452bf3dc394b81d81a636091b078ce6a365e402
Scope: checkout
Verification: not-recorded
Integration: unknown
Target: unknown
Integration-evidence: none
Deployment: unknown
Owner: repository
<!-- agent-kit:context:end -->

- [branch: v1.0] [rev: e452bf3dc394] A command that ends the shell now returns JSON with its exit code; reported by session-4477dc20 and reproduced with 1.7.2 on bash, zsh, dash and ash.
- [branch: v1.0] [rev: e452bf3dc394] Verified: lint, build, 818 unit tests, 4 of 4 e2e shards, SSH logins with four shells including timeouts in MCP mode; a killed connection or shell is still an error. Not released.
- [branch: v1.0] [rev: e452bf3dc394] Memory: reviewed; unchanged.
- [branch: v1.0] [rev: e452bf3dc394] Lessons: reviewed; no new lessons.
- [branch: v1.0] [rev: e452bf3dc394] Decisions: reviewed; no new decisions.
