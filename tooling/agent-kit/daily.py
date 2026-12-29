#!/usr/bin/env python3
"""Per-stream daily evidence: append notes, and repair the shapes merges and moved HEADs leave.

  daily.py note   [--stream S] [--module PATH | --project ID] [--date D] [--reviewed] [--stage] --note TEXT ...
  daily.py repair [--staged] [--write] [--stage]

A stream is the writer's work stream (kebab-case: a ticket or issue key, `release-2`,
`docs`), not a session. Each stream writes its own <owner>/daily/<date>/<stream>.md, so
parallel sessions, worktrees and clones never append to one file. The stream comes from
--stream, else AGENT_KIT_STREAM, else `git config agent-kit.stream` (set once per clone or
worktree), else the checkout's branch in kebab-case (`main` on a detached HEAD), said on stderr (G220). A stream file near a docs hard cap (MAX_LINES, MAX_BYTES or MAX_WORDS) continues in
<stream>-2.md, -3, ... with its own title and context block. In a checkout with a lane
(lanes.py), stream S is written as `<lane-key>-S` and the lane key alone is the default.

note: appends a checkout-context block whenever the file's last block is not the current
checkout's (HEAD moved, a merge brought another block in, a union merge fused two blocks),
then one tagged top-level bullet per non-blank note line. --reviewed also appends the
Memory/Lessons/Decisions review declarations once per context (including the child pin): the caller's word that it
reviewed the owner's MEMORY.md, LESSONS.md and DECISIONS.md. A record changed in the index
or the working tree against HEAD (as the knowledge gate counts a change) is declared
`<Record>: reviewed; updated.`, any other `unchanged` / `no new lessons` / `no new decisions`;
with --stage only the index counts, and a record changed only in the working tree is named. A re-run at the same
context replaces that context's declaration of a record it now declares otherwise (#409: `git add` the record, then
note again), so a context never says both `updated` and `no new ...` of one record. Other existing content is never
changed. --stage also stages the one log it wrote (`git add` of that file only, inside a
git work tree), for a note the next commit takes; without it the index is never touched (worktree.py carry and
anything else that must leave the shared clone's index alone write the plain way).

repair: daily_repair.py (the pre-commit hook's context repair).
"""

import importlib.util
import argparse
import datetime
import os
from pathlib import Path
import re
import subprocess
import sys

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]
BLOCK, KEYS, fields, fresh_lines, matches, split_fused = kit.names("daily_context_blocks", "BLOCK KEYS fields fresh_lines matches split_fused")
BEGIN, END, entry_tag, fenced, render = kit.names("knowledge_context", "BEGIN END entry_tag fenced render")
DATE, STREAM, Tree, is_daily, resolve = kit.names("knowledge_layout", "DATE STREAM Tree is_daily resolve")
load_projects = kit.load("project_layout").load

MAX_LINES, MAX_BYTES, MAX_WORDS = 600, 32768, 4000  # the handwritten-docs hard maximum (references/quality.md)
ROLLOVER = 0.9
REVIEWS = (("Memory", "MEMORY.md", "unchanged"),  # the knowledge gate's markers for a record left as it was
           ("Lessons", "LESSONS.md", "no new lessons"),
           ("Decisions", "DECISIONS.md", "no new decisions"))


def lane_key(root):
    """This checkout's lane (lanes.py), or None when the repository has no lanes."""
    if not (Path(root) / "memory" / "lanes" / "lanes.json").is_file():
        return None
    lanes = kit.load("lanes")  # only repositories with lanes need it
    try:
        return lanes.own_key(root)
    except (lanes.LaneError, ValueError) as e:
        raise SystemExit(f"daily: {e}")


def branch_stream(root):
    """(stream, why) when none is set (G220): the checkout's branch in kebab-case, else `main`."""
    branch = subprocess.run(["git", "-C", str(root), "symbolic-ref", "-q", "--short", "HEAD"], capture_output=True,
                            text=True).stdout.strip()
    stream = "-".join(re.findall(r"[a-z0-9]+", branch.lower()))
    if stream:
        return stream, f"from the branch {branch}"
    return "main", "a detached HEAD" if not branch else f"the branch {branch} has no kebab-case name"


def stream_name(root, explicit):
    stream = explicit or os.environ.get("AGENT_KIT_STREAM") or subprocess.run(
        ["git", "-C", str(root), "config", "--get", "agent-kit.stream"], capture_output=True, text=True).stdout.strip()
    key = lane_key(root)
    if key:
        lanes = kit.load("lanes")
        if stream and not STREAM.fullmatch(stream):
            raise SystemExit(f"daily: stream must be kebab-case [a-z0-9-]: {stream!r}")
        stream = lanes.lane_stream(key, stream)
    if not stream:
        stream, why = branch_stream(root)
        print(f"daily: stream {stream} ({why}; --stream, AGENT_KIT_STREAM or `git config agent-kit.stream <name>` "
              "choose another)", file=sys.stderr)
    if not STREAM.fullmatch(stream):
        raise SystemExit(f"daily: stream must be kebab-case [a-z0-9-]: {stream!r}")
    return stream


def reviews(tree, base, stage=False):
    """The review declarations for BASE's records: `updated` for one the working tree or the index changes against
    HEAD (Tree.changed, the gate's own test, so a merge's record taken as is stays unchanged), else its marker. With
    STAGE (a note for the next commit) only the index counts: an edit left unstaged is for a later commit, and the
    commit's gate would refuse `updated` for it; those records come back as the second value."""
    staged, lines, later = Tree(tree.root, index=True), [], []
    for title, record, marker in REVIEWS:
        path = f"{base}/{record}"
        now, work = staged.changed(path), tree.changed(path)
        if stage and work and not now:
            later.append(path)
        lines.append(f"{title}: reviewed; {'updated' if now or (work and not stage) else marker}.")
    staged.close()
    return lines, later


def fits(text):
    """Whether TEXT stays under the rollover mark of every handwritten-docs hard cap (lines, bytes, words; #604)."""
    return (text.count("\n") < ROLLOVER * MAX_LINES and len(text.encode()) < ROLLOVER * MAX_BYTES
            and len(text.split()) < ROLLOVER * MAX_WORDS)


def part(folder, stream, render_append):
    """(path, name) of the latest part, or the next one when the append would take it past the rollover mark. An
    earlier part never grows again once a later one exists (one split by hand included, #604)."""
    n = 1
    while (folder / f"{stream}-{n + 1}.md").exists():
        n += 1
    while True:
        name = stream if n == 1 else f"{stream}-{n}"
        path = folder / f"{name}.md"
        text = path.read_text() if path.exists() else ""
        if not text or fits(text + render_append(text, name)):
            return path, name
        n += 1


def note(args):
    top = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True).stdout.strip()
    root = Path(top or ".")
    tree = Tree(root)
    if args.module and args.project:
        raise SystemExit("daily: choose --module or --project, not both")
    if not DATE.fullmatch(args.date):
        raise SystemExit(f"daily: --date must be YYYY-MM-DD: {args.date!r}")
    if args.module:
        sidecars = resolve(tree)["sidecars"]
        if args.module not in sidecars:
            raise SystemExit(f"daily: not a mapped submodule: {args.module}")
        base = sidecars[args.module]
    elif args.project:
        projects = load_projects(tree, resolve(tree)["sidecars"])
        if args.project not in projects:
            raise SystemExit(f"daily: not a mapped project: {args.project}")
        base = projects[args.project]["memory"]
    else:
        base = "memory"
    stream = stream_name(root, args.stream)
    ctx = render(tree, args.module, args.project).rstrip()
    tag = entry_tag(tree)
    current = fields(BLOCK.search(ctx + "\n").group(1))
    rev = current.get("Revision", "unborn")[:12]
    notes = [re.sub(r"^\s*(?:[-*+]\s+)?", "", line).rstrip() for n in args.note for line in n.splitlines()]
    notes = [n for n in notes if n]
    if not notes and not args.reviewed:
        raise SystemExit("daily: nothing to write; pass --note and/or --reviewed")
    declared, later = reviews(tree, base, bool(args.stage and top)) if args.reviewed else ([], [])
    for path in later:
        print(f"daily: {path} has unstaged changes, declared reviewed, not updated, for the next commit; to "
              f"commit them now, `git add {path}` and run the note again (its `updated` replaces this declaration)",
              file=sys.stderr)

    forms = {f"- {tag} {t}: reviewed; {m}." for t, _, marker in REVIEWS for m in (marker, "updated")}

    def live_reviews(text, name):
        """Line numbers and declarations for the last live block, or None if we need a new header."""
        lines = text.splitlines()
        code = fenced(lines)
        prose = {i: line for i, line in enumerate(lines) if i not in code}
        blocks = BLOCK.findall("\n".join(prose.values()))
        if not blocks or not matches(blocks[-1], current):
            return None
        present = {}
        for i, line in prose.items():
            if line == END:
                present.clear()
            elif line in forms:
                present[i] = line
        if declared and present:
            # Never replace or deduplicate against a review inherited at the same checkout tag.
            path = f"{base}/daily/{args.date}/{name}.md"
            fresh = fresh_lines(tree, path, text, current)
            # Only the appended copies belong to this writer, even in a shared block.
            own = {}
            for i, line in reversed(present.items()):
                if fresh[line] > 0:
                    own[i] = line
                    fresh[line] -= 1
            return own or None
        return present

    def settle(text, name):
        """TEXT without this revision's declarations that DECLARED now changes (the last block is this checkout's)."""
        if not declared or not (present := live_reviews(text, name)):
            return text
        stale = forms - {f"- {tag} {r}" for r in declared}
        return "".join(line for i, line in enumerate(text.splitlines(True)) if present.get(i) not in stale)

    def append(text, name):
        out = "" if text else f"# {args.date} — {name}\n"
        present = live_reviews(text, name)
        if present is None:
            out += f"\n## Context {rev}\n\n{ctx}\n\n"
        lines = [f"- {tag} {n}" for n in notes]
        existing = (present or {}).values()
        lines += [f"- {tag} {r}" for r in declared if f"- {tag} {r}" not in existing]
        return out + "".join(line + "\n" for line in lines)

    path, name = part(root / base / "daily" / args.date, stream, append)
    text = path.read_text() if path.exists() else ""
    kept = settle(text, name)
    out = append(kept, name)
    if kept and not kept.endswith("\n"):
        out = "\n" + out
    path.parent.mkdir(parents=True, exist_ok=True)
    if kept != text:
        path.write_text(kept + out)
    else:
        with path.open("a") as fh:
            fh.write(out)
    print(path.relative_to(root))
    if args.stage and not top:
        print("daily: not in a git work tree; nothing staged", file=sys.stderr)
    elif args.stage:
        rel = path.relative_to(root).as_posix()  # a deny-by-default .gitignore hides it (G911); a line naming it decides
        if line := kit.load("release_files").kept_out(root, [rel]).get(rel):
            print(f"daily: not staged: .gitignore keeps {rel} out (`{line}`)", file=sys.stderr)
        else:
            subprocess.run(["git", "-C", str(root), "add", "-f", "--", rel], check=True)
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    n = sub.add_parser("note")
    n.add_argument("--stream")
    n.add_argument("--module")
    n.add_argument("--project")
    n.add_argument("--note", action="append", default=[])
    n.add_argument("--date", default=datetime.date.today().isoformat())
    n.add_argument("--reviewed", action="store_true")
    n.add_argument("--stage", action="store_true", help="stage the daily log it wrote (only that file)")
    r = sub.add_parser("repair")
    r.add_argument("--staged", action="store_true")
    r.add_argument("--write", action="store_true")
    r.add_argument("--stage", action="store_true")
    args = parser.parse_args()
    try:
        return note(args) if args.command == "note" else kit.load("daily_repair").repair(args)
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        print(f"daily: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
