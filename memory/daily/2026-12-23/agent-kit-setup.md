# 2026-12-23 — agent-kit-setup

## Context e6792cbdd835

<!-- agent-kit:context:begin -->
Branch: v1.0
Revision: e6792cbdd8355fb6103b6e4eb4d4a57978d086cc
Scope: checkout
Verification: not-recorded
Integration: unknown
Target: unknown
Integration-evidence: none
Deployment: unknown
Owner: repository
<!-- agent-kit:context:end -->

- [branch: v1.0] [rev: e6792cbdd835] Installed agent-kit 3.13.1; rewrote the AGENTS.md chain; wrote docs/QUALITY.md with its checker.
- [branch: v1.0] [rev: e6792cbdd835] Grouped src/ssh by concern, replaced src/utils, deleted dead SSHConnection code, moved Husky checks to .githooks.
- [branch: v1.0] [rev: e6792cbdd835] Verified: lint, build, 754 unit tests, 4 of 4 e2e shards. The 21 fewer tests are the deleted SSHConnection tests.
- [branch: v1.0] [rev: e6792cbdd835] Memory: reviewed; updated.
- [branch: v1.0] [rev: e6792cbdd835] Lessons: reviewed; updated.
- [branch: v1.0] [rev: e6792cbdd835] Decisions: reviewed; updated.
- [branch: v1.0] [rev: e6792cbdd835] Proved the quality gate in a disposable clone: size, loose file, generic name, missing control file and stale review are refused with --no-verify; a valid commit passes.

## Context 463071c97616

<!-- agent-kit:context:begin -->
Branch: v1.0
Revision: 463071c976163ee9310861d3e041cc1588f5fdb9
Scope: checkout
Verification: not-recorded
Integration: unknown
Target: unknown
Integration-evidence: none
Deployment: unknown
Owner: repository
<!-- agent-kit:context:end -->

- [branch: v1.0] [rev: 463071c97616] Windows CI failed before and after 463071c: cmd.exe broke the esbuild banner quoting. scripts/bundle.mjs now calls the esbuild API; the bundle is compared byte for byte on macOS.
- [branch: v1.0] [rev: 463071c97616] Memory: reviewed; unchanged.
- [branch: v1.0] [rev: 463071c97616] Lessons: reviewed; no new lessons.
- [branch: v1.0] [rev: 463071c97616] Decisions: reviewed; no new decisions.
