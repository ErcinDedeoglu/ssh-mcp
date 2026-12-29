"""`worktree.py carry`: land files a session wrote in the shared clone, without touching the clone's index.

Each PATH is a file or a folder of the clone; an argument holding several paths, one per line (a `git status` or
`git diff --name-only` list in one quoted word), is those paths (G342). A folder carries what git would: its tracked
files and its untracked ones that are not ignored, never an ignored dependency or build folder inside it. A file
keeps its executable bit, and a change of that bit alone is carried like any other change. A submodule (a gitlink)
carries its pointer: the commit its checkout is at, or, not initialised, the one the clone's index records (#597).

carry starts NAME at origin/<trunk>, copies the files (one the trunk changed after the clone's HEAD is merged line by
line onto the trunk's copy; a conflicting edit refuses the carry, so it never rolls back another clone's lines),
commits them by path through the gates, then puts HEAD's bytes and mode back in the clone for each carried tracked
file the clone has not changed since (working tree only, never its index). With --push it finishes NAME; a new file
whose clone copy equals what was pushed is removed so the clone can fast-forward (when the gates changed it on the
way in, e.g. a daily log's context, the clone's copy is kept under .git/agent-kit/carried/ first). A change the
clone's index already holds as carried (a rename, a new file, a deletion a tool staged there) stays as it is, and the
fast-forward makes it HEAD's (G491). A commit the gates refuse removes NAME when it holds only copies of the clone's
files (the clone keeps them; a retry under NAME starts clean) and keeps it otherwise; a knowledge refusal says to
carry today's `daily.py note --reviewed` with the paths (G495).
"""

import importlib.util
import os
from pathlib import Path
import re
import shlex
import sys
import tempfile
import time

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]
(git, out, trunk) = kit.names("landed", "git out trunk")
(fast_forward_clone, push, say) = kit.names("worktree_landing", "fast_forward_clone push say")


def merged_bytes(base, ours, theirs, union):
    """(bytes, conflicted) of a line-wise three-way merge."""
    with tempfile.TemporaryDirectory(prefix="agent-kit-carry-") as d:
        files = []
        for label, body in (("ours", ours), ("base", base), ("theirs", theirs)):
            f = Path(d) / label
            f.write_bytes(body or b"")
            files.append(str(f))
        r = git(d, "merge-file", "-p", *(["--union"] if union else []), *files, text=False)
    return r.stdout, r.returncode != 0


def blob(repo, rev, rel):
    r = git(repo, "cat-file", "blob", f"{rev}:{rel}", text=False)
    return r.stdout if r.returncode == 0 else None


def executable(repo, rev, rel):
    """Whether REV records REL as executable (mode 100755)."""
    return out(repo, "ls-tree", rev, "--", rel).startswith("100755")


def set_exec(f, on):
    """Turn F's executable bits on or off, its other permission bits as they are."""
    mode = f.stat().st_mode & 0o7777
    f.chmod(mode | (mode & 0o444) >> 2 if on else mode & ~0o111)


def carried_files(clone, rels):
    """The files RELS name: a folder's tracked files and its untracked ones git does not ignore (a submodule's
    checkout is not a file of the clone's)."""
    files = []
    for rel in rels:
        if (clone / rel).is_dir():
            listed = git(clone, "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", rel).stdout
            files += sorted({p for p in listed.split("\0") if p and not (clone / p).is_dir()})
        else:
            files.append(rel)
    return files


def gitlinks(clone, rels):
    """{path: commit} for each submodule (a mode-160000 gitlink) RELS name or hold: the commit its checkout is at
    when it is initialised, else the one the clone's index records (#597). carry sets that pointer, never a file."""
    listed = git(clone, "ls-files", "-s", "-z", "--", *rels).stdout if rels else ""
    found = {}
    for entry in filter(None, listed.split("\0")):
        meta, _, rel = entry.partition("\t")
        if meta.startswith("160000 "):
            at = out(clone / rel, "rev-parse", "HEAD") if (clone / rel / ".git").exists() else ""
            found[rel] = at or meta.split()[1]
    return found


def gitlink(repo, rev, rel):
    """The commit REV (or the index, for "") records at gitlink REL, else None."""
    meta = out(repo, "ls-tree", rev, "--", rel) if rev else out(repo, "ls-files", "-s", "--", rel)
    return meta.split()[1] if meta.startswith("160000 ") else None


def arguments(paths):
    """The paths given, each argument split at its newlines (one quoted word holding a list), blank lines dropped."""
    return [line for p in paths for line in p.splitlines() if line.strip()]


def only_copies(clone, path, start_head):
    """Whether worktree PATH holds nothing but copies of the clone's files: HEAD where carry started it, and every
    path it changes (staged, unstaged or untracked) has the clone's bytes and executable bit in its index and its
    working tree."""
    if out(path, "rev-parse", "HEAD") != start_head or out(path, "rev-parse", "-q", "--verify", "MERGE_HEAD"):
        return False
    listed = {p for args in (("diff", "--cached", "--no-renames", "--name-only", "-z", "HEAD"),
                             ("diff", "--no-renames", "--name-only", "-z"),
                             ("ls-files", "-z", "--others", "--exclude-standard"))
              for p in git(path, *args).stdout.split("\0") if p}
    links = gitlinks(clone, sorted(listed)) if listed else {}
    for rel in listed:  # removing it loses nothing when each byte it holds is the clone's (a deletion holds none)
        if rel in links and gitlink(path, "", rel) == links[rel]:
            continue  # a submodule pointer carry set from the clone
        mine, theirs = path / rel, clone / rel
        if mine.is_dir() or theirs.is_dir():
            return False
        body = theirs.read_bytes() if theirs.is_file() else None
        staged = blob(path, "", rel)
        if (mine.read_bytes() if mine.is_file() else None) != body or staged not in (None, body):
            return False
        if body is not None and os.access(mine, os.X_OK) != os.access(theirs, os.X_OK):
            return False
    return True


KNOWLEDGE = re.compile(r"knowledge: .*(today's daily evidence|in today's evidence)")


def refused_commit(clone, name, path, paths, message, do_push, start_head, said):
    """The gates refused the carry's commit: say why; remove the worktree when it holds only copies of the clone's
    files (the clone still has them, so a retry under NAME starts clean, G495); keep it otherwise."""
    say(f"commit refused in {path}:\n{said[-2400:]}")  # room for the repair hints and the challenge hint
    retry = f"worktree.py carry {name} {' '.join(shlex.quote(p) for p in arguments(paths))}"
    tail = f"-m {shlex.quote(message)}{' --push' if do_push else ''}"
    if KNOWLEDGE.search(said):
        say("the knowledge gate wants today's evidence: write it in the clone with `python3 tooling/agent-kit/"
            "daily.py note --reviewed --note \"...\"` (it prints the note's path; --reviewed declares the "
            f"MEMORY, LESSONS and DECISIONS reviews; no --stage: carry reads the clone's files, never its index) "
            f"and carry it with the rest: {retry} <the note's path> {tail}")
    if not only_copies(clone, path, start_head):
        say(f"{path} holds more than the clone's copies; fix it there and `git commit`, then finish {name} --push")
        return 1
    kit.load("worktree_env").release(path)  # its links; --force below takes any submodule checkout
    r = git(clone, "worktree", "remove", "--force", str(path))
    if r.returncode:
        say(f"git worktree remove failed: {r.stderr.strip()[-300:]}; finish {name} --discard removes it")
        return 1
    say(f"removed {path}: it held only copies of the clone's files, which keeps them; "
        f"fix the cause in the clone, then carry again: {retry} {tail}")
    return 1


def carry(clone, name, paths, message, do_push, start, finish):
    rels = []
    for p in arguments(paths):
        full = Path(os.path.normpath(p if os.path.isabs(p) else Path.cwd() / p))
        try:
            rels.append(str(full.relative_to(clone)))
        except ValueError:
            say(f"{p} is outside the clone {clone}")
            return 1
    snap, modes, links = {}, {}, gitlinks(clone, rels)
    try:
        for rel in carried_files(clone, rels):
            if rel in links:
                continue
            f = clone / rel
            snap[rel] = f.read_bytes() if f.is_file() else None
            modes[rel] = f.is_file() and os.access(f, os.X_OK)
    except OSError as e:
        say(f"cannot read {e.filename}: {e.strerror}; give each path as its own argument, or one per line")
        return 1
    code, path = start(clone, name)
    if code:
        return 1
    start_head = out(path, "rev-parse", "HEAD")
    branch = trunk(clone)
    refused = []
    for rel, ours in snap.items():
        head, theirs = blob(clone, "HEAD", rel), blob(path, "HEAD", rel)
        if ours is None and head is None:
            refused.append(f"{rel}: not in the clone")
            continue
        if theirs != head:  # the trunk moved this file since the clone's HEAD
            if ours is None or theirs is None:
                refused.append(f"{rel}: origin/{branch} changed it and the clone deletes it, or the reverse")
                continue
            union = out(clone, "check-attr", "merge", "--", rel).endswith(": union")
            ours, conflicted = merged_bytes(head, ours, theirs, union)
            if conflicted:
                refused.append(f"{rel}: conflicts with origin/{branch}; sync the clone first")
                continue
        dest = path / rel
        if ours is None:
            git(path, "rm", "-q", "--", rel)
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(ours)
        set_exec(dest, modes[rel])
    for rel, commit in links.items():
        if gitlink(path, "HEAD", rel) != gitlink(clone, "HEAD", rel) and gitlink(path, "HEAD", rel) != commit:
            refused.append(f"{rel}: origin/{branch} moved this submodule since the clone's HEAD; sync the clone first")
            continue
        git(path, "update-index", "--add", "--cacheinfo", f"160000,{commit},{rel}")
    if refused:
        git(clone, "worktree", "remove", "--force", str(path))
        say("carry refused, nothing committed:\n" + "\n".join(f"  {r}" for r in refused))
        return 1
    present = [r for r in snap if (path / r).exists()]
    if present:
        git(path, "add", "-A", "--", *present)
    if not out(path, "diff", "--cached", "--name-only"):
        git(clone, "worktree", "remove", "--force", str(path))
        say(f"{', '.join(rels)} equal origin/{branch}; nothing to carry")
        return 1
    # This fresh index holds only the explicit carry. Let daily repair recognize the source checkout for this
    # commit only. It must still check the carried reviews, just as for any other commit.
    source = out(clone, "symbolic-ref", "--short", "-q", "HEAD") or "detached"
    context = f"{out(clone, 'rev-parse', 'HEAD')}:{source}"
    c = git(path, "-c", f"agent-kit.carry-context={context}", "commit", "-q", "-m", message)
    if c.returncode:
        return refused_commit(clone, name, path, paths, message, do_push, start_head, (c.stdout + c.stderr).strip())
    print(f"carried {len(snap) + len(links)} path(s) as {out(path, 'rev-parse', '--short', 'HEAD')}")
    # Both sides of a staged rename count (--no-renames). A path the clone's index already holds as carried (a tool
    # staged it there) stays as it is: the fast-forward makes it HEAD's; nothing is written back or removed (G491).
    staged_in_clone = set(out(clone, "diff", "--cached", "--no-renames", "--name-only").splitlines())
    as_staged = {r for r in staged_in_clone & set(snap) if blob(clone, "", r) == snap[r]}
    for rel, read in snap.items():
        f = clone / rel
        now = f.read_bytes() if f.is_file() else None
        if rel in as_staged and now == read:
            continue
        if rel in staged_in_clone or now != read:
            say(f"left in the clone (changed or staged there since the carry read it): {rel}")
            continue
        head = blob(clone, "HEAD", rel)
        if head is not None:  # the carried bytes and mode are in the worktree's commit
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_bytes(head)
            set_exec(f, executable(clone, "HEAD", rel))
    if not do_push:
        say(f"next: worktree.py finish {name} --push")
        return 0
    if push(path, branch):
        return 1
    pushed = out(path, "rev-parse", "HEAD")
    backup = Path(out(clone, "rev-parse", "--path-format=absolute", "--git-common-dir")) / "agent-kit" / "carried" \
        / time.strftime("%Y%m%d-%H%M%S")
    for rel, read in snap.items():
        f = clone / rel
        if rel in staged_in_clone or blob(clone, "HEAD", rel) is not None or not f.is_file() or f.read_bytes() != read:
            continue  # staged in the clone, tracked (restored above), gone, or changed there since the carry read it
        if read != blob(path, pushed, rel):  # the gates repaired it on the way in: keep the clone's bytes
            (backup / rel).parent.mkdir(parents=True, exist_ok=True)
            (backup / rel).write_bytes(read)
            say(f"{rel} landed as the gates repaired it; the clone's copy is kept at {backup / rel}")
        f.unlink()  # a new file the fast-forward brings back as pushed
    fast_forward_clone(clone, branch)
    return finish(clone, name, False, False)
