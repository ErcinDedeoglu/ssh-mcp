# {{DATE}}

Append-only raw log. Do not load into AGENTS.md. Distill into `lessons/` only after verification.

Append checkout context from `knowledge_context.py` per session/revision (sidecar:
`--module <path>`; project: `--project <id>`). Tag each new bullet with branch/revision
from `knowledge_context.py . --entry-tag`. Describe working/index changes and actual checks; unknown merge
intent stays unknown. Local verification does not establish merge or deployment.
Write your own stream file, `daily/<YYYY-MM-DD>/<stream>.md`, through
`python3 tooling/agent-kit/daily.py note --note "..."`; never another session's file
and never a session-ID directory. Re-read current content before changing it.

- 
