#!/usr/bin/env python3
"""The daily logs' repair for `daily.py repair [--staged] [--write] [--stage]` (pre-commit runs it).

repair: for daily logs this commit changes (--staged: the index, else changed and untracked
files), splits context blocks fused by a union merge, retags the bullets this checkout
added with the current checkout and moves them under a current context block. Bullets
under another child pin stay there and use that block's parent tag, even when repair
fixes indentation, a marker or a stale tag (G1157). Code inside fences and a document
kept beside the logs stay as written (G997). It never
writes review declarations and never touches a log taken as is from a merged branch or a
staged log with unstaged edits. Dry run unless --write; --stage also stages what it wrote
(into GIT_INDEX_FILE when a hook set one). Exit 0 nothing to do or written, 1 repairs
pending (dry run), 2 error.
"""

import importlib.util
import difflib
from pathlib import Path
import re
import subprocess
import sys
from urllib.parse import quote

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]
BLOCK, fields, matches, split_fused = kit.names("daily_context_blocks", "BLOCK fields matches split_fused")
BEGIN, END, entry_tag, fenced, is_log, render = kit.names("knowledge_context", "BEGIN END entry_tag fenced is_log render")
Tree, is_daily, resolve = kit.names("knowledge_layout", "Tree is_daily resolve")
load_projects = kit.load("project_layout").load

TAGGED = re.compile(r"^- \[branch: ([^\]]+)\] \[rev: ([0-9a-f]{12,64}|unborn)\] (.+)$")
BULLET = re.compile(r"^(\s*)[-*+] (.*)$")


def owners(tree):
    """{daily base: (module, project)} for the repository, every sidecar and every project."""
    sidecars = resolve(tree)["sidecars"]
    bases = {"memory": (None, None)}
    bases.update({base: (module, None) for module, base in sidecars.items()})
    bases.update({entry["memory"]: (None, name) for name, entry in load_projects(tree, sidecars).items()})
    return bases


def owner_of(path, bases):
    for base in sorted(bases, key=len, reverse=True):
        if is_daily(path, base):
            return base, bases[base]
    return None, None


def pinned_tag(block, current, tag):
    """A change of child is not a replay: normalize against the original parent."""
    if not current.get("Child-revision"):
        return None
    if matches(block, current):
        return tag
    prior = fields(block)
    if not prior.get("Child-revision") or prior["Child-revision"] == current["Child-revision"]:
        return None
    if not prior.get("Branch") or not prior.get("Revision"):
        return None
    # Same spelling as knowledge_context.entry_tag, but for the recorded checkout.
    return f"[branch: {quote(prior['Branch'], safe='/._-')}] [rev: {prior['Revision'][:12]}]"


def repair_text(path, text, before, theirs, ctx, tag):
    """(new_text, notes) for one daily log; new_text is None when nothing changes."""
    original = text
    text = split_fused(text)
    notes = ["split a context block fused by a union merge"] if text != original else []
    lines = text.split("\n")
    added = set()
    for op, _, _, j1, j2 in difflib.SequenceMatcher(a=before.split("\n"), b=lines, autojunk=False).get_opcodes():
        if op in ("insert", "replace"):
            added.update(range(j1, j2))
    code = fenced(lines)
    added -= code
    if theirs is not None:
        kept = set(theirs.split("\n"))
        added = {i for i in added if lines[i] not in kept}
    current = fields(BLOCK.search(ctx + "\n").group(1))
    # Match the review gate: a fenced example cannot change the enclosing pin.
    examples = code if current.get("Child-revision") else set()
    prose = "\n".join(line for i, line in enumerate(lines) if i not in examples) if examples else text
    blocks = BLOCK.findall(prose)
    last_is_current = bool(blocks) and matches(blocks[-1], current)
    has_current = any(matches(b, current) for b in blocks)
    out, moved, inside, seen = [], [], False, 0
    pinned = None
    for i, line in enumerate(lines):
        if i in examples:
            out.append(line)
            continue
        if line == BEGIN:
            inside = True
        elif line == END:
            inside, seen = False, seen + 1
            pinned = pinned_tag(blocks[seen - 1], current, tag) if seen <= len(blocks) else None
        m = BULLET.match(line)
        if m and not inside and i in added:
            t = TAGGED.match(f"- {m.group(2)}")
            target = pinned or tag
            fixed = f"- {target} {t.group(3) if t else m.group(2)}"
            in_place = pinned is not None or (last_is_current and seen == len(blocks))
            if fixed != line:
                notes.append(f"line {i + 1}: {'indented ' if m.group(1) else ''}{'retagged' if t else 'untagged'} -> {target}")
            if not in_place:
                notes.append(f"line {i + 1}: moved under the current context")
                moved.append(fixed)
                continue
            line = fixed
        out.append(line)
    new = "\n".join(out)
    if moved or (new != before and added and not has_current):
        if not last_is_current:
            rev = current.get("Revision", "unborn")[:12]
            new = new.rstrip("\n") + f"\n\n## Context {rev}\n\n{ctx.rstrip()}\n"
            notes.append("appended a context block for the current checkout")
        new = new.rstrip("\n") + "\n" + "".join(f"{m}\n" for m in moved)
    return (new if new != original else None), notes


def repair(args):
    root = Path(subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True).stdout.strip() or ".")
    tree = Tree(root, index=args.staged)
    bases = owners(tree)
    if args.staged:
        paths = set(filter(None, tree.git("diff", "--cached", "--name-only", "-z", "--no-renames", "HEAD", optional=True).split("\0")))
        if not tree.git("rev-parse", "-q", "--verify", "HEAD", optional=True).strip():
            paths = set(tree.paths)
    else:
        paths = set(filter(None, tree.git("diff", "--name-only", "-z", "--no-renames", "HEAD", optional=True).split("\0")))
        paths |= set(filter(None, tree.git("ls-files", "--others", "--exclude-standard", "-z", optional=True).split("\0")))
    tag, pending, wrote = entry_tag(tree), 0, []
    for path in sorted(paths):
        base, owner = owner_of(path, bases)
        if not base:
            continue
        text = tree.read(path)
        if not text.strip() or not is_log(path, text, tree.before(path)):
            continue
        if args.staged and (root / path).is_file() and (root / path).read_text() != text:
            print(f"{path}: skipped: unstaged edits; stage or stash them, then repair")
            continue
        theirs = tree.merged(path)
        if theirs is not None and text == theirs:
            continue
        module, project = owner
        new, notes = repair_text(path, text, tree.before(path), theirs, render(tree, module, project), tag)
        if new is None:
            continue
        pending += 1
        for n in notes:
            print(f"{path}: {n}")
        if args.write:
            (root / path).write_text(new)
            wrote.append(path)
    tree.close()
    if wrote and args.stage:
        subprocess.run(["git", "-C", str(root), "add", "--", *wrote], check=True)
    if wrote:
        print("wrote: " + " ".join(wrote))
    return 0 if not pending or args.write else 1
