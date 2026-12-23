# Lanes

## Chain

- Up: `../AGENTS.md`
- Down: (none)

## Rules

Each worker of this repository is a lane: a key, settings in `lanes.json` beside this
file (`lanes.py new` creates it) and a home `memory/lanes/<KEY>/`. Lanes differ only by settings, never by folder names
or kinds. Tool and rules: `docs/PARALLEL.md` § Lanes; `python3 tooling/agent-kit/lanes.py --help`.

- Your lane: `python3 tooling/agent-kit/lanes.py own` (`git config agent-kit.lane <KEY>`,
  else the clone folder's name when registered).
- Read the shared rules, then your own home. Another lane's home is private: read only
  its `NOTICES.md`, unless your lane has `observer` on (then read-only).
- Write only your own home. To tell other lanes something, append to your
  `NOTICES.md`: `- YYYY-MM-DD <what changed>; <what other lanes must do>`.
- Facts and rules for every lane belong in `memory/` (MEMORY, DECISIONS, LESSONS), not
  in a lane's home.
- New lane: `python3 tooling/agent-kit/lanes.py new <KEY> "<title>" [--tracker <id>] [--no-branches] [--observer]`.
