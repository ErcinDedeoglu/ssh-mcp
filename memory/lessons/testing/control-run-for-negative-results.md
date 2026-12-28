# control-run-for-negative-results

- **Domain:** testing
- **Date:** 2026-12-28
- **Pattern-Key:** testing/control-run
- **Confidence:** high
- **Evidence:** daily/2026-12-24/release.md and the 1.7.1 release check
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

A check of the installed 1.7.1 counted zero forwarding requests. The throwaway server had crashed at start, so zero meant nothing.

## Decision

Repeat the check, confirm that the server is up, and run the faulty old version as a control. Rejected: trusting the zero because it was the expected result.

## Reasoning

"Nothing happened" looks the same when the feature works and when the test is broken.

## Outcome

The control 1.7.0 showed one request and the fixed 1.7.1 none, so the result meant something.

## Lesson

When a test passes because something did not happen, first show that the same test fails on the faulty version.
