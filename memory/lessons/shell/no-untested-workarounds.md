# no-untested-workarounds

- **Domain:** shell
- **Date:** 2026-12-28
- **Pattern-Key:** shell/untested-workaround
- **Confidence:** high
- **Evidence:** daily/2026-12-25/stdin-guide.md
- **Status:** active

<!-- agent-kit:context:begin -->
Branch: v1.0
Revision: 21798b32bddc84158a472b6407c249303bcaf75d
Scope: checkout
Verification: observed in the sessions of 2026-12-24 to 2026-12-26; not rerun for this record
Integration: unknown
Target: unknown
Integration-evidence: none
Deployment: unknown
Owner: repository
<!-- agent-kit:context:end -->

## Situation

Another session needed a way around prompt markers. It was told to send scripts with `bash -s` and `--stdin`, marked as untested.

## Decision

Withdraw the advice as soon as a test showed that the remote shell executes the part of a script that `bash -s` leaves unread. Rejected: leaving it, because it was marked as untested.

## Reasoning

Agents act on advice for real servers. "Untested" does not stop them.

## Outcome

The session had not used it. Others had used the same pattern on real servers on their own.

## Lesson

Test a workaround on a throwaway server before you recommend it, even when somebody waits for it.
