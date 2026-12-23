#!/usr/bin/env python3
"""Leftovers of parallel work in this clone: linked worktrees and local branches whose work is on no remote.

  leftover_sweep.py [--json]          report, read-only (the default; it fetches nothing and writes nothing)
  leftover_sweep.py --remove-safe     also remove the worktrees judged safe, each judged again right before

Every entry gets one category:
- keep: a locked worktree (`git worktree lock`), never touched;
- in-use: a worktree some process works in (its current directory: /proc, else lsof), whose index or HEAD changed
  in the last --busy minutes (default 60), or the one you are in;
- missing: a registered worktree whose folder is gone (`--remove-safe` prunes it);
- uncommitted: tracked edits or untracked files;
- unpushed: commits whose content origin/<trunk> lacks (judged by content: landed.py; squashes count as landed);
- safe: clean and landed.
--remove-safe removes only safe worktrees (`git worktree remove`, never --force) and prunes missing ones. It never
deletes a branch, a stash, a clone, an uncommitted or unpushed entry, or anything by path. Back up what you want
to keep before you drop it, to a durable folder, not a temporary one. Exit 0 ok, 1 a removal failed, 2 usage.
"""

import importlib.util
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import time

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]
(dirty, git, landed, main_clone, out, trunk, worktrees) = kit.names("landed",
    "dirty git landed main_clone out trunk worktrees")

ORDER = ("keep", "in-use", "uncommitted", "unpushed", "missing", "safe")


def recently_used(path, minutes):
    gitdir = out(path, "rev-parse", "--path-format=absolute", "--git-dir")
    newest = 0.0
    for name in ("index", "HEAD", "logs/HEAD"):
        f = Path(gitdir) / name
        if f.exists():
            newest = max(newest, f.stat().st_mtime)
    return newest and time.time() - newest < minutes * 60


def process_dirs():
    """(directory, 'command pid') of every process this user can see: /proc on Linux, else one lsof call."""
    rows = []
    proc = Path("/proc")
    if (proc / "self" / "cwd").exists():
        for d in proc.iterdir():
            if d.name.isdigit():
                try:
                    rows.append((os.readlink(d / "cwd"), f"{(d / 'comm').read_text().strip()} {d.name}"))
                except OSError:
                    pass
        return rows
    try:
        r = subprocess.run(["lsof", "-a", "-d", "cwd", "-Fpcn"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return rows
    pid = cmd = ""
    for line in r.stdout.splitlines():
        tag, value = line[:1], line[1:]
        if tag == "p":
            pid = value
        elif tag == "c":
            cmd = value
        elif tag == "n":
            rows.append((value, f"{cmd} {pid}"))
    return rows


def inside(child, parent):
    child, parent = os.path.realpath(child), os.path.realpath(parent)
    return child == parent or child.startswith(parent + os.sep)


def judge_worktree(row, upstream, busy, here, procs=()):
    path = row["path"]
    entry = {"kind": "worktree", "path": path, "branch": row["branch"] or "detached"}
    if row["locked"]:
        return {**entry, "category": "keep", "detail": "locked"}
    if not Path(path).exists():
        return {**entry, "category": "missing", "detail": "folder gone"}
    if here and inside(here, path):
        return {**entry, "category": "in-use", "detail": "the current directory"}
    users = [who for d, who in procs if inside(d, path)]
    if users:
        return {**entry, "category": "in-use", "detail": f"process {', '.join(users[:3])} works there"}
    left = dirty(path)
    if left:
        return {**entry, "category": "uncommitted", "detail": f"{len(left)} path(s): {', '.join(left[:5])}"}
    ok, why = landed(path, "HEAD", upstream)
    if not ok:
        return {**entry, "category": "unpushed", "detail": why}
    if recently_used(path, busy):
        return {**entry, "category": "in-use", "detail": f"used in the last {busy} min"}
    return {**entry, "category": "safe", "detail": why}


def branch_rows(clone, upstream, checked_out):
    rows = []
    for name in out(clone, "for-each-ref", "--format=%(refname:short)", "refs/heads").splitlines():
        if name in checked_out:
            continue
        if out(clone, "rev-list", "--count", name, "--not", "--remotes") in ("", "0"):
            continue  # every commit is on some remote
        ok, why = landed(clone, name, upstream)
        if not ok:
            rows.append({"kind": "branch", "path": name, "branch": name, "category": "unpushed", "detail": why})
    return rows


def scan(clone, busy, here):
    upstream = f"origin/{trunk(clone)}"
    wts = worktrees(clone)
    procs = process_dirs() if len(wts) > 1 else []
    rows = [judge_worktree(r, upstream, busy, here, procs) for r in wts]
    checked_out = {r["branch"] for r in wts if r["branch"]} | {out(clone, "symbolic-ref", "-q", "--short", "HEAD")}
    return rows + branch_rows(clone, upstream, checked_out)


def remove_safe(clone, rows, busy, here):
    failed = 0
    upstream = f"origin/{trunk(clone)}"
    by_path = {r["path"]: r for r in worktrees(clone)}
    for row in rows:
        if row["kind"] != "worktree" or row["category"] not in ("safe", "missing"):
            continue
        if row["category"] == "missing":
            r = git(clone, "worktree", "prune")
            print(f"{'pruned' if r.returncode == 0 else 'FAILED prune'} {row['path']}")
            failed += r.returncode != 0
            continue
        fresh = by_path.get(row["path"])
        again = judge_worktree(fresh, upstream, busy, here, process_dirs()) if fresh else None
        if not again or again["category"] != "safe":
            print(f"kept {row['path']}: now {again['category'] if again else 'gone'}")
            continue
        r = git(clone, "worktree", "remove", row["path"])
        print(f"{'removed' if r.returncode == 0 else 'FAILED'} {row['path']}"
              + ("" if r.returncode == 0 else f": {r.stderr.strip()[-200:]}"))
        failed += r.returncode != 0
    return 1 if failed else 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("-C", dest="clone")
    p.add_argument("--json", action="store_true")
    p.add_argument("--busy", type=float, default=60, help="minutes a worktree counts as in use (default 60)")
    p.add_argument("--remove-safe", action="store_true")
    a = p.parse_args(argv)
    clone = main_clone(Path(a.clone or Path.cwd()).resolve())
    if clone is None:
        print("leftover_sweep: not inside a git clone", file=sys.stderr)
        return 2
    here = os.getcwd()
    rows = sorted(scan(clone, a.busy, here), key=lambda r: (ORDER.index(r["category"]), r["path"]))
    if a.json:
        print(json.dumps(rows, indent=1))
    else:
        for row in rows:
            print(f"{row['category']:<12} {row['kind']:<8} {row['path']}  ({row['detail']})")
        if not rows:
            print(f"no leftovers in {clone}")
    return remove_safe(clone, rows, a.busy, here) if a.remove_safe else 0


if __name__ == "__main__":
    sys.exit(main())
