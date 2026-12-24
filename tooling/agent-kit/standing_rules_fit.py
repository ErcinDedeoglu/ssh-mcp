"""The standing rules' own budget. The two JSONL files are the source of truth: AGENTS.md's agent-kit:rules block is
one pointer line, kit-owned and left out of the repository's caps (own()). The effective rule lines (Rules.body():
one `- [UID] text` per effective rule) count against the kit's budget (BUDGET: 60 lines, 16384 bytes, 2500 words;
over()), never against the repository's caps. Those measure only the repository's own text (own()): check.sh's 80
lines, the lines, bytes and words docs/QUALITY.md sets for the root agent entry file, instruction_caps.py's notices
and init's warnings, and the quality checker (instruction_caps.py --own). standing_rules.py check measures the
effective rule lines (over()).

agent-kit 1.13.18 moved the rules to RETIRED_FILE, with RETIRED_POINTER as the block's one line, when the block
would take AGENTS.md past the repository's caps. The person rejected that: steering rules are never sacrificed. So
render moves them back and deletes that file when the kit generated it (retired()); standing_rules.py check fails on
one left over.
"""

from pathlib import Path

BEGIN, END = "<!-- agent-kit:rules:begin -->", "<!-- agent-kit:rules:end -->"
BUDGET = (("lines", 60), ("bytes", 16384), ("words", 2500))  # the effective rule lines: generous, set here, never by a host
# AGENTS.md's Standing rules block holds only this one pointer line; the rules themselves stay in the two files.
# No longer than the one before it: a checker of the repository's own may still count it.
POINTER = ("The standing rules are in `tooling/agent-kit/rules.jsonl` (the kit's) and "
           "`tooling/agent-kit/repo-rules.jsonl` (this repository's): read both and follow every rule. This repository's "
           "agent maintains the second: it records the person's standing wishes there at once (K11). Foundry's reviewed "
           "path may change it too. Skills: `.agents/skills/INDEX.md`.")
RETIRED_FILE = "tooling/agent-kit/standing-rules.md"
RETIRED_POINTER = (f"The standing rules are in `{RETIRED_FILE}`, kept out of this file to fit its size caps: read it "
                   f"before anything else and follow every rule there as part of this file.")
RETIRED_HEAD = "# Standing rules\n\nPart of the root `AGENTS.md`, which points here: follow every rule as its own."


def split(data):
    """(the repository's own bytes, the block's bytes) of an agent entry file's DATA: the block runs from a line that
    is the begin marker to the next line that is the end marker, both included, with the blank line render puts
    before it. Only the exact current pointer earns an exemption; migration handles legacy content separately."""
    lines = data.splitlines(keepends=True)
    marks = [line.strip() for line in lines]
    if marks.count(BEGIN.encode()) != 1 or marks.count(END.encode()) != 1:
        return data, b""
    a, b = marks.index(BEGIN.encode()), marks.index(END.encode())
    if b != a + 2 or [line.rstrip(b'\r\n') for line in lines[a:b + 1]] != [BEGIN.encode(), POINTER.encode(), END.encode()]:
        return data, b""
    a -= a > 0 and not lines[a - 1].rstrip(b'\r\n')
    return b"".join(lines[:a] + lines[b + 1:]), b"".join(lines[a:b + 1])


def own(data):
    """The repository's own text of an agent entry file: its bytes without the standing rules block."""
    return split(data)[0]


def sizes(data):
    return {"lines": data.count(b"\n"), "bytes": len(data), "words": len(data.decode("utf-8", "replace").split())}


def over(data):
    """(each cap of the kit budget the effective rule lines DATA are past, as `<now>/<cap> <unit>`; the lines' sizes
    against the whole budget, the same way). DATA is standing_rules.Rules.body() (text or bytes)."""
    text = data.decode("utf-8", "replace") if isinstance(data, (bytes, bytearray)) else str(data)
    now = {"lines": len(text.splitlines()), "bytes": len(text.encode("utf-8")), "words": len(text.split())}
    return ([f"{now[unit]}/{cap} {unit}" for unit, cap in BUDGET if now[unit] > cap],
            [f"{now[unit]}/{cap} {unit}" for unit, cap in BUDGET])


def retired(root):
    """RETIRED_FILE's path when it is there and the kit generated it, else None."""
    path = Path(root) / RETIRED_FILE
    try:
        return path if path.read_text().startswith(RETIRED_HEAD) else None
    except (OSError, UnicodeError):
        return None
