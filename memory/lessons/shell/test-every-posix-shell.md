# test-every-posix-shell

- **Domain:** shell
- **Date:** 2026-12-28
- **Pattern-Key:** shell/four-shells
- **Confidence:** high
- **Evidence:** daily/2026-12-26/shell-exit.md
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

Changes to prompts and command wrapping passed on bash and broke elsewhere: zsh closed the session on `exit`, dash and ash dropped the rest of the line on a syntax error.

## Decision

Test over SSH with bash, zsh, dash and BusyBox ash logins in a throwaway container. Rejected: relying on the e2e servers, which only have bash.

## Reasoning

The shells differ in prompts, `exit`, history and error handling, and users have all of them.

## Outcome

Each of the last three shell fixes had at least one fault that only another shell showed.

## Lesson

Before you commit a change to wrapping or prompts, run it over SSH on bash, zsh, dash and ash.
