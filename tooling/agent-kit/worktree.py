#!/usr/bin/env python3
"""One git worktree per agent in a shared clone: its own index and lock, the clone's objects and config.

  worktree.py start NAME [--from REF]               print the worktree path; work and commit there
  worktree.py finish NAME [--push] [--discard]      land it on the trunk, then remove it (--keep: leave it)
  worktree.py carry NAME PATH... -m MSG [--push]    land files written in the shared clone, without its index
  worktree.py list

start: fetches the trunk and adds `<clone>-<NAME>` beside the clone, detached at origin/<trunk> (no branch to
clean up). The trunk is `agent-kit.trunk`, else origin's HEAD, else main. --from REF (--base) starts it at REF as
the checkout you run it in resolves it: `--from HEAD` is your committed, unpushed work (uncommitted is not carried).
It links the clone's ignored `.venv` and checks out the submodules the clone has, for the commit gates (worktree_env.py).
finish: refuses while tracked changes are uncommitted. --push fetches, merges origin/<trunk> (the commit gates
judge the merge), pushes HEAD to the trunk and, on a push behind the trunk (another clone pushed first) or a
transient transport error, waits a growing, jittered backoff and lands again: at most 8 rounds within 480 s. Any
other refusal (a hook, a protected branch, auth) stops after one push, saying why it was not retried. A merge that
stops on a conflict is left for you to resolve in the worktree; one whose commit the gates refuse stays staged there,
and finish says how to conclude or abort it (G218). After a push the main clone fast-forwards when it is on the trunk and git allows it.
The worktree is removed when its work is landed (judged by content: landed.py); untracked files keep it unless
--discard. Unlanded commits are never dropped silently: finish without --push refuses unless --discard. --keep
lands as ever but leaves the worktree, for a shell that stands in it (a headless session's: G194); a later
`finish NAME` from the clone removes it.
carry: for files a session wrote in the shared clone (a subagent there lands its writes this way): files, folders
(what git would take, never an ignored file) or one argument holding a path per line, executable bits kept; it
commits them by path through the gates in NAME, off the clone's index (worktree_carry.py). A clone on the trunk
fast-forwards after a push, past its untracked copies of the files the push added with the same bytes.
A commit the gates refuse removes NAME when it holds only copies of the clone's files, so a retry can reuse it.
Exit 0 ok, 1 refused or failed, 2 usage.
"""

import importlib.util
import argparse
from pathlib import Path
import sys

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]
(git, landed, main_clone, out, trunk, worktree_path, worktrees) = kit.names("landed",
    "git landed main_clone out trunk worktree_path worktrees")
(DEADLINE_S, ROUNDS, backoff, fast_forward_clone, fetch, push, say) = kit.names("worktree_landing",  # the landing's names stay reachable here
    "DEADLINE_S ROUNDS backoff fast_forward_clone fetch push say")

NAME_OK = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_.")


def start(clone, name, base=None):
    path = worktree_path(clone, name)
    if path.exists():
        say(f"{path} exists; finish it first or pick another name")
        return 1, path
    branch = trunk(clone)
    base = base or f"origin/{branch}"
    if base.startswith("origin/"):
        fetch(clone, base.split("/", 1)[1])
    r = git(clone, "worktree", "add", "-q", "--detach", str(path), base)
    if r.returncode:
        say(f"git worktree add failed: {r.stderr.strip()[-400:]}")
        return 1, path
    for line in kit.load("worktree_env").prepare(clone, path):
        say(line)
    return 0, path


def finish(clone, name, do_push, discard, keep=False):
    path = worktree_path(clone, name)
    if not (path / ".git").exists():
        say(f"no worktree {path}")
        return 1
    tracked = out(path, "status", "--porcelain", "--untracked-files=no")
    if tracked and not discard and out(path, "rev-parse", "-q", "--verify", "MERGE_HEAD"):
        say(f"a merge of origin/{trunk(clone)} is in progress in {path}: conclude it there (resolve any conflict, do "
            f"what the commit gates asked, `git commit --no-edit`) or `git merge --abort`, then finish again")
        return 1
    if tracked and not discard:
        say(f"uncommitted tracked changes in {path}; commit or restore them (or --discard):\n{tracked}")
        return 1
    branch = trunk(clone)
    if do_push and push(path, branch):
        return 1
    if do_push:
        fast_forward_clone(clone, branch)
    else:
        fetch(path, branch)
    ok, why = landed(path, "HEAD", f"origin/{branch}")
    if not ok and not discard:
        say(f"not removed: {why}. Land it (finish {name} --push) or drop it (finish {name} --discard)")
        return 1
    if keep and ok:  # the caller's shell stands in it: whoever started that shell removes it (G194)
        print(f"kept {path}: landed on origin/{branch}; the worktree stays (--keep)")
        print(f"next: once no shell stands in it, remove it from the clone: worktree.py finish {name}")
        return 0
    untracked = out(path, "status", "--porcelain")
    if untracked and not discard:
        say(f"untracked files kept, worktree not removed (--discard drops them):\n{untracked}")
        return 1
    subs = kit.load("worktree_env").release(path)  # judged clean above; git refuses submodules without --force
    r = git(clone, "worktree", "remove", *(["--force"] if discard or subs else []), str(path))
    if r.returncode:
        say(f"git worktree remove failed: {r.stderr.strip()[-300:]}")
        return 1
    print(f"removed {path}")
    # A shell that stood in it has no directory now (G162): say where every later command runs.
    print(f"next: this worktree is gone; run every later command in the clone: cd {clone}")
    return 0


def listing(clone):
    branch = trunk(clone)
    for row in worktrees(clone):
        ok, why = landed(row["path"], row["head"] or "HEAD", f"origin/{branch}") if Path(row["path"]).exists() \
            else (False, "folder missing (git worktree prune)")
        print(f"{row['path']}  {row['branch'] or 'detached'}  {'landed' if ok else 'NOT landed'}: {why}")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start")
    s.add_argument("name")
    s.add_argument("--from", "--base", dest="base", metavar="REF",
                   help="start at REF as this checkout resolves it (default origin/<trunk>)")
    f = sub.add_parser("finish")
    f.add_argument("name")
    f.add_argument("--push", action="store_true")
    f.add_argument("--discard", action="store_true")
    f.add_argument("--keep", action="store_true", help="land it, but leave the worktree (its shell stands in it)")
    c = sub.add_parser("carry")
    c.add_argument("name")
    c.add_argument("paths", nargs="+")
    c.add_argument("-m", dest="message", required=True)
    c.add_argument("--push", action="store_true")
    sub.add_parser("list")
    a = p.parse_args(argv)
    if getattr(a, "name", None) is not None and (not a.name or set(a.name) - NAME_OK or a.name[0] in ".-"):
        say(f"bad name {a.name!r}: letters, digits, dot, dash, underscore")
        return 2
    clone = main_clone(Path.cwd())
    if clone is None:
        say("not inside a git clone")
        return 2
    if a.cmd == "start":
        base = a.base
        if base and not base.startswith("origin/"):  # HEAD and the like mean the caller's checkout, not the clone's
            base = out(Path.cwd(), "rev-parse", "--verify", "-q", f"{a.base}^{{commit}}")
            if not base:
                say(f"--from {a.base}: no such commit in {Path.cwd()}")
                return 2
            if out(Path.cwd(), "status", "--porcelain", "--untracked-files=no"):
                say(f"starting at {base[:12]}: uncommitted changes here are not carried; commit what the worktree needs")
        code, path = start(clone, a.name, base)
        if code == 0:
            print(path)
            say(f"next: cd {path}; edit; commit by path; then worktree.py finish {a.name} --push")
        return code
    if a.cmd == "finish":
        if a.keep and a.discard:
            say("--keep and --discard contradict each other: keep landed work, or drop it")
            return 2
        return finish(clone, a.name, a.push, a.discard, a.keep)
    if a.cmd == "carry":
        return kit.load("worktree_carry").carry(clone, a.name, a.paths, a.message, a.push, start, finish)
    return listing(clone)


if __name__ == "__main__":
    sys.exit(main())
