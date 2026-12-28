# Repository lessons

Index of verified reusable findings. Canonical lesson bodies live in
[lessons/](lessons/), grouped by domain; do not duplicate them here or in MEMORY.
Include Pattern-Key, confidence, and an evidence pointer in each index entry.

- [control-run-for-negative-results](lessons/testing/control-run-for-negative-results.md) — testing/control-run — high confidence — When a test passes because something did not happen, first show that the same test fails on the faulty version.
- [test-every-posix-shell](lessons/shell/test-every-posix-shell.md) — shell/four-shells — high confidence — Before you commit a change to wrapping or prompts, run it over SSH on bash, zsh, dash and ash.
- [no-untested-workarounds](lessons/shell/no-untested-workarounds.md) — shell/untested-workaround — high confidence — Test a workaround on a throwaway server before you recommend it, even when somebody waits for it.
