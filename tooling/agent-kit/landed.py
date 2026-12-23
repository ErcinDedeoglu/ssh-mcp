"""Shared git helpers of the parallel-mode tools (worktree.py, leftover_sweep.py, round_landed.py).

- `git(cwd, *args)`: a CompletedProcess; never raises on a git failure.
- `main_clone(path)`: the main checkout of the clone holding PATH (out of a linked worktree; a submodule is its own).
- `trunk(clone)`: the shared branch: `agent-kit.trunk`, else origin's HEAD, else `main`.
- `worktree_path(clone, name)`: `<clone>-<name>` beside the clone, the one place agent worktrees live.
- `worktrees(clone)`: the clone's linked worktrees from `git worktree list --porcelain`.
- `landed(repo, tip, upstream)`: (True/False, why). Commits are judged by content, not identity: a squash or a
  replayed landing gives the commits new ids, so `upstream..tip` alone calls landed work unpushed. Every line the
  commits add must be in upstream's copy of its file, every file they delete absent there, every binary equal.
  A file later rewritten upstream can read as not landed; that errs on keeping work, never on losing it.
"""

import os
from pathlib import Path
import subprocess

SHOWN = 8


def git(cwd, *args, text=True, timeout=120):
    env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")}
    try:
        return subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=text, env=env,
                              timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        return subprocess.CompletedProcess(args, 1, "" if text else b"", str(e) if text else str(e).encode())


def out(cwd, *args):
    r = git(cwd, *args)
    return r.stdout.strip() if r.returncode == 0 else ""


def main_clone(path):
    """The main checkout of the clone holding PATH; None outside git."""
    path = Path(path)
    probe = path if path.is_dir() else path.parent
    while not probe.exists() and probe != probe.parent:
        probe = probe.parent
    common = out(probe, "rev-parse", "--path-format=absolute", "--git-common-dir")
    if not common:
        return None
    common = Path(common)
    if common.name == ".git":
        return common.parent
    top = out(probe, "rev-parse", "--show-toplevel")  # a submodule: its gitdir lives under the parent's .git/modules
    return Path(top) if top else None


def is_main_worktree(path):
    """True when PATH is in a clone's main checkout (not a linked worktree)."""
    gd = out(path, "rev-parse", "--path-format=absolute", "--git-dir")
    common = out(path, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return bool(gd) and gd == common


def trunk(clone):
    configured = out(clone, "config", "--get", "agent-kit.trunk")
    if configured:
        return configured
    head = out(clone, "symbolic-ref", "-q", "--short", "refs/remotes/origin/HEAD")
    return head.split("/", 1)[1] if head.startswith("origin/") else "main"


def worktree_path(clone, name):
    clone = Path(clone)
    return clone.parent / f"{clone.name}-{name}"


def worktrees(clone):
    """Linked worktrees of CLONE: dicts with path, head, branch, locked, prunable."""
    rows, row = [], {}
    for line in out(clone, "worktree", "list", "--porcelain").splitlines() + [""]:
        if not line:
            if row:
                rows.append(row)
            row = {}
            continue
        key, _, value = line.partition(" ")
        if key == "worktree":
            row = {"path": value, "head": "", "branch": "", "locked": False, "prunable": False}
        elif key == "HEAD":
            row["head"] = value
        elif key == "branch":
            row["branch"] = value.removeprefix("refs/heads/")
        elif key in ("locked", "prunable"):
            row[key] = True
    main = os.path.realpath(str(clone))
    return [r for r in rows if os.path.realpath(r["path"]) != main]


def retained_tree(root, row):
    """Inspect only the expected sibling, never remove it or trust a journal-supplied path."""
    kind = {'kit-upgrade': 'upgrade', 'foundry-optimize': 'foundry'}.get(row.get('command'))
    job = row.get('job', '')
    if not kind or len(job) != 32 or any(c not in '0123456789abcdef' for c in job):
        return None
    root = Path(root).resolve()
    tree = root.parent / f'{root.name}-{kind}-{job}'
    if not tree.exists() and not tree.is_symlink():
        return None
    result = {'path': str(tree), 'state': 'unexpected'}
    if tree.is_symlink() or not tree.is_dir() or (tree / '.git').is_symlink():
        return result
    if kind == 'foundry':
        if not any(item['path'] == str(tree) and not item['branch'] for item in worktrees(root)):
            return result
    elif not (tree / '.git').is_dir() or out(tree, 'remote', 'get-url', 'origin') != str(root):
        return result
    tip = (row.get('publication') or row.get('prepared') or {}).get('tip')
    if not tip or out(tree, 'rev-parse', 'HEAD') != tip or out(tree, 'symbolic-ref', '-q', 'HEAD'):
        return result
    status = git(tree, '--no-optional-locks', 'status', '--porcelain', '--ignored', '--untracked-files=all')
    if not status.returncode:
        result['state'] = 'edited' if status.stdout else 'clean'
    return result


def dirty(repo, *paths):
    """Uncommitted or untracked paths (relative to REPO), optionally limited to PATHS."""
    r = git(repo, "status", "--porcelain", "--untracked-files=all", *(["--", *paths] if paths else []))
    return [line[3:] for line in r.stdout.splitlines() if len(line) > 3] if r.returncode == 0 else []


def _blob(repo, rev, path):
    r = git(repo, "cat-file", "blob", f"{rev}:{path}", text=False)
    return r.stdout if r.returncode == 0 else None


def landed(repo, tip, upstream):
    """(landed, why) for the commits TIP has over UPSTREAM; see the module docstring."""
    if not out(repo, "rev-parse", "-q", "--verify", f"{upstream}^{{commit}}"):
        return False, f"{upstream} is unknown here"
    ahead = out(repo, "rev-list", "--count", f"{upstream}..{tip}")
    if ahead in ("", "0"):
        return True, "no commits beyond " + upstream
    base = out(repo, "merge-base", tip, upstream)
    if not base:
        return False, f"{ahead} commit(s) unrelated to {upstream}"
    missing = []
    names = git(repo, "diff", "--name-status", "--no-renames", "-z", base, tip).stdout.split("\0")
    for status, path in zip(names[::2], names[1::2]):
        theirs = _blob(repo, upstream, path)
        if status == "D":
            if theirs is not None:
                missing.append(path)
            continue
        ours = _blob(repo, tip, path)
        if theirs is None:
            missing.append(path)
            continue
        if ours == theirs:
            continue
        if b"\0" in ours[:8000]:
            missing.append(path)
            continue
        have = set(theirs.decode("utf-8", "replace").splitlines())
        diff = git(repo, "diff", "-U0", "--no-color", base, tip, "--", path).stdout.splitlines()
        added = [line[1:] for line in diff if line.startswith("+") and not line.startswith("+++")]
        if any(line not in have for line in added):
            missing.append(path)
    if missing:
        shown = ", ".join(missing[:SHOWN]) + (" …" if len(missing) > SHOWN else "")
        return False, f"{ahead} commit(s) whose content {upstream} lacks: {shown}"
    return True, f"{ahead} commit(s) whose content is on {upstream} (landed under other ids)"
