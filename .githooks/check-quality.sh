#!/usr/bin/env bash
# Quality gate for docs/QUALITY.md. Judges the staged snapshot; --all judges every file in the index.
exec python3 -B "$(git rev-parse --show-toplevel)/tooling/quality/check_quality.py" "$@"
