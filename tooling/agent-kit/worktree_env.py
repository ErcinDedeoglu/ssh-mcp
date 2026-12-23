#!/usr/bin/env python3
"""What a linked worktree needs from its clone that git does not check out, for the repository's commit gates: a gate
that runs `<worktree>/.venv/bin/python` or reads a submodule's files fails in a bare `git worktree add`.

worktree.py start calls prepare(): each of the clone's environment folders (`.venv`, `venv`, and each name in
`git config --get-all agent-kit.worktree-link`) that the clone ignores and never tracks becomes a symlink to the
clone's (`/NAME` in the shared info/exclude keeps the link out of `git status` and `git add -A`; the clone ignores
NAME already, so it sees no change), and each submodule the clone has checked out is checked out at the worktree's own
pin, from the clone's copy first (no network), else from its remote. worktree.py finish calls release() before it
removes the worktree. A failure here never stops a start: it is said, with the command to do it by hand.

  worktree_env.py missing ROOT    print the commit gates' hint lines when the linked worktree ROOT lacks any of them
"""

import os
from pathlib import Path
import subprocess
import sys

LINKS = (".venv", "venv")
RECORD = "agent-kit-links"  # in the worktree's own git dir: the links prepare made
CHECKOUT_S = 300


def git(repo, *args, timeout=None):
    env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_PREFIX")}
    env["GIT_TERMINAL_PROMPT"] = "0"
    try:
        return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, env=env,
                              timeout=timeout)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(args, 124, "", f"timed out after {timeout} s")


def out(repo, *args):
    r = git(repo, *args)
    return r.stdout.strip() if r.returncode == 0 else ""


def links(clone):
    """The clone's environment folders a worktree links: present, ignored, never tracked."""
    extra = out(clone, "config", "--get-all", "agent-kit.worktree-link").split()
    found = []
    for name in dict.fromkeys([*LINKS, *extra]):
        if "/" in name or name in (".", "..", ".git"):
            continue
        if (Path(clone) / name).is_dir() and git(clone, "check-ignore", "-q", name).returncode == 0 \
                and not out(clone, "ls-files", "--", name):
            found.append(name)
    return found


def submodules(repo):
    """{path: state}: `git submodule status`'s first column ('-' is not checked out)."""
    r = git(repo, "submodule", "status")
    rows = {}
    for line in r.stdout.splitlines() if r.returncode == 0 else []:
        parts = line[1:].split()
        if len(parts) >= 2:
            rows[parts[1]] = line[0]
    return rows


def wanted(clone, path):
    """The submodules the clone has checked out and PATH has not."""
    have = submodules(clone)
    return [sub for sub, state in submodules(path).items() if state == "-" and have.get(sub, "-") != "-"]


def exclude(clone, name):
    common = Path(out(clone, "rev-parse", "--path-format=absolute", "--git-common-dir"))
    f = common / "info" / "exclude"
    text = f.read_text() if f.is_file() else ""
    if f"/{name}" not in text.splitlines():
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text + ("\n" if text and not text.endswith("\n") else "") + f"/{name}\n")


def prepare(clone, path):
    """Link and check out in the new worktree PATH; a line each for what it did or could not do."""
    clone, path, said, made = Path(clone), Path(path), [], []
    for name in links(clone):
        dest = path / name
        if dest.exists() or dest.is_symlink():
            continue
        try:
            exclude(clone, name)
            dest.symlink_to(clone / name, target_is_directory=True)
        except OSError as e:
            said.append(f"{name} not linked ({e}): a gate that runs it fails there; by hand: ln -s {clone / name} {dest}")
            continue
        made.append(name)
        said.append(f"linked {dest} to the clone's {name} (untracked; finish removes the link)")
    if made:
        (Path(out(path, "rev-parse", "--absolute-git-dir")) / RECORD).write_text("".join(f"{n}\n" for n in made))
    names = {}
    for row in out(path, "config", "-f", ".gitmodules", "--get-regexp", r"^submodule\..*\.path$").splitlines():
        key, _, sub = row.partition(" ")
        names[sub] = key[len("submodule."):-len(".path")]
    for sub in wanted(clone, path):
        local = ("-c", "protocol.file.allow=always", "-c", f"submodule.{names.get(sub, sub)}.url={clone / sub}")
        r = git(path, *local, "submodule", "update", "--init", "--", sub, timeout=CHECKOUT_S)
        if r.returncode:  # the pin is not in the clone's copy: its remote, borrowing the clone's objects
            ref = out(clone / sub, "rev-parse", "--absolute-git-dir")
            r = git(path, "submodule", "update", "--init", *(["--reference", ref] if ref else []), "--", sub,
                    timeout=CHECKOUT_S)
        if r.returncode == 0:
            said.append(f"checked out submodule {sub} at the worktree's pin")
        else:
            why = (r.stderr.strip().splitlines() or ["no output"])[-1][:200]
            said.append(f"submodule {sub} not checked out ({why}): a gate that reads it fails there; by hand, in the "
                        f"worktree: git submodule update --init -- {sub}")
    return said


def release(path):
    """Remove the links prepare made in PATH. True when PATH has a submodule checked out: `git worktree remove` then
    needs --force (git refuses a worktree with submodules otherwise)."""
    gitdir = out(path, "rev-parse", "--absolute-git-dir")
    record = Path(gitdir) / RECORD if gitdir else None
    if record and record.is_file():
        for name in record.read_text().split():
            if (Path(path) / name).is_symlink():
                (Path(path) / name).unlink()
        record.unlink()
    return any(state != "-" for state in submodules(path).values())


def missing(root):
    """The hint lines for a linked worktree ROOT that lacks what its clone has; none for a main checkout."""
    root = Path(root)
    gitdir = out(root, "rev-parse", "--absolute-git-dir")
    if not gitdir or gitdir == out(root, "rev-parse", "--path-format=absolute", "--git-common-dir"):
        return []
    first = out(root, "worktree", "list", "--porcelain").splitlines()[:1]
    clone = Path(first[0][len("worktree "):]) if first and first[0].startswith("worktree ") else None
    if clone is None or not clone.is_dir():
        return []
    lack = [name for name in links(clone) if not (root / name).exists()] + wanted(clone, root)
    if not lack:
        return []
    return [f"hint: this linked worktree lacks what the clone at {clone} has and git does not check out: "
            f"{', '.join(lack)}; a gate that runs or reads one fails here, whatever it says.",
            "hint:   a worktree from `python3 tooling/agent-kit/worktree.py start NAME` has them; here, by hand: "
            f"ln -s {clone}/<folder> <folder> (git ignores it), git submodule update --init -- <path>"]


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] != "missing":
        print(__doc__.strip().splitlines()[-1].strip(), file=sys.stderr)
        sys.exit(2)
    for line in missing(sys.argv[2]):
        print(line)
