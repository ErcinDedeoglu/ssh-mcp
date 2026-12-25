# 2026-12-25 — stdin-guide

## Context 9dae4791cc63

<!-- agent-kit:context:begin -->
Branch: v1.0
Revision: 9dae4791cc63321d428952218a959823c242c410
Scope: checkout
Verification: not-recorded
Integration: unknown
Target: unknown
Integration-evidence: none
Deployment: unknown
Owner: repository
<!-- agent-kit:context:end -->

- [branch: v1.0] [rev: 9dae4791cc63] Judged skills reports 895 and 893. Tested on Docker sshd with 1.7.1: unread stdin is executed by the remote shell, long lines are cut at 4096 bytes, --json exits 0 on remote failure. Docs corrected; the behavior is not fixed yet.
- [branch: v1.0] [rev: 9dae4791cc63] Memory: reviewed; unchanged.
- [branch: v1.0] [rev: 9dae4791cc63] Lessons: reviewed; no new lessons.
- [branch: v1.0] [rev: 9dae4791cc63] Decisions: reviewed; no new decisions.

## Context 5ea2f60cc76b

<!-- agent-kit:context:begin -->
Branch: v1.0
Revision: 5ea2f60cc76b8a274a54ecdbd01a725860870989
Scope: checkout
Verification: not-recorded
Integration: unknown
Target: unknown
Integration-evidence: none
Deployment: unknown
Owner: repository
<!-- agent-kit:context:end -->

- [branch: v1.0] [rev: 5ea2f60cc76b] A host key test failed once locally: its server restart met EADDRINUSE under load (1 of 288 stress runs). The test server now retries; the host key check itself was not at fault.
- [branch: v1.0] [rev: 5ea2f60cc76b] Memory: reviewed; unchanged.
- [branch: v1.0] [rev: 5ea2f60cc76b] Lessons: reviewed; no new lessons.
- [branch: v1.0] [rev: 5ea2f60cc76b] Decisions: reviewed; no new decisions.
