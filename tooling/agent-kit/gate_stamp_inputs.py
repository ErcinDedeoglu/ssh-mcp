"""What a gate stamp's key hashes (gate_stamp.py): the commit (index tree, HEAD, branch, merge state), the bytes
of .githooks/ and tooling/agent-kit/, the working-tree files the gates read (with .githooks/stamp-inputs), the
shape of the top-level folders, each submodule's HEAD read from its files, the commit of each branch a staged
record names as its `Target:`, and the day. A state that never gets a stamp raises NoStamp."""

import datetime
import glob
import hashlib
import os
from pathlib import Path
import subprocess

READ_FILES = ("AGENTS.md", ".gitmodules", "docs/QUALITY.md", ".qualityignore", "tooling/agent-kit/trivial.md")
GATE_TREES = (".githooks", "tooling/agent-kit")
SKIP_PARTS = {"log", "__pycache__", "plugin-backups"}
SKIP_FILES = {"STATUS.md", "status.json", "last-steer.md", "last.json"}
STATES = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD")
KIT_IN_CHILD = ("AGENTS.md", "CLAUDE.md", "GEMINI.md", "docs/QUALITY.md", "docs/GROWTH.md", "memory",
                "tooling/agent-kit", ".githooks")  # what the submodule gate looks for inside a child


class NoStamp(Exception):
    """This state never gets a stamp; the message says why."""


def git(root, *args, index=True, check=True):
    env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_PREFIX")}
    if not index:
        env.pop("GIT_INDEX_FILE", None)
    r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, env=env)
    if check and r.returncode:
        raise NoStamp(f"git {' '.join(args[:2])} failed: {r.stderr.strip()[:200]}")
    return r.stdout.strip() if r.returncode == 0 else None


def other_hooks(root):
    """The warning when git runs other hooks here than this checkout's .githooks (a fresh clone, Husky), else None. The
    same bytes elsewhere are the kit's too, and so are a parent's quality wrappers, which call it."""
    root = Path(root).resolve()
    top, folder = (git(root, "rev-parse", *a, check=False) for a in (["--show-toplevel"], ["--absolute-git-dir"]))
    if (not (root / ".githooks/pre-commit").is_file() or not top or Path(top).resolve() != root
            or (Path(folder) / "parent-quality-hooks.json").is_file()):
        return None
    said = git(root, "config", "--path", "--get", "core.hooksPath", check=False)
    common = git(root, "rev-parse", "--path-format=absolute", "--git-common-dir", check=False) or folder
    hooks = root / (said or Path(common) / "hooks")
    if hooks.resolve() == (root / ".githooks").resolve() or all(
            file_digest(hooks / n) == file_digest(root / ".githooks" / n) != "-" for n in ("pre-commit", "prepare-commit-msg")):
        return None
    return (f"commits here run no kit gate: core.hooksPath is {said or 'not set'}, not .githooks. "
            "Fix: git config core.hooksPath .githooks")


def file_digest(path):
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except (IsADirectoryError, FileNotFoundError):
        return "-"


def child_head(child):
    """A checked-out submodule's HEAD read from its files (no git process per child): the sha, `ref <name>` when
    the ref cannot be read, or `-` when the child is not checked out."""
    dotgit = child / ".git"
    try:
        if dotgit.is_file():
            line = dotgit.read_text().strip()
            gitdir = (child / line.split(":", 1)[1].strip()).resolve() if line.startswith("gitdir:") else None
        else:
            gitdir = dotgit if dotgit.is_dir() else None
        if gitdir is None:
            return "-"
        head = (gitdir / "HEAD").read_text().strip()
        if not head.startswith("ref:"):
            return head
        ref = head[4:].strip()
        common = gitdir
        if (gitdir / "commondir").is_file():
            common = (gitdir / (gitdir / "commondir").read_text().strip()).resolve()
        for base in (gitdir, common):
            if (base / ref).is_file():
                return (base / ref).read_text().strip()
        packed = common / "packed-refs"
        if packed.is_file():
            for line in packed.read_text().splitlines():
                if line.endswith(" " + ref):
                    return line.split(" ", 1)[0]
        return f"ref {ref}"
    except OSError:
        return "?"


def commit_rows(root):
    """What the commit is: index tree, HEAD, branch, merge state. Raises NoStamp for a state never stamped."""
    head = git(root, "rev-parse", "-q", "--verify", "HEAD^{commit}", check=False)
    if not head:
        raise NoStamp("HEAD is unborn")
    if git(root, "ls-files", "-u"):
        raise NoStamp("the index has conflicts")
    for line in (git(root, "diff-index", "--cached", "--raw", "--no-renames", "HEAD") or "").splitlines():
        modes = line.split()[:2]
        if any(m.lstrip(":") == "160000" for m in modes):
            raise NoStamp("a submodule pointer moves")
    gitdir = Path(git(root, "rev-parse", "--path-format=absolute", "--git-dir"))
    rows = [("tree", git(root, "write-tree")), ("head", head),
            ("branch", git(root, "symbolic-ref", "-q", "HEAD", check=False) or "detached")]
    return rows + [(s, (gitdir / s).read_text().strip() if (gitdir / s).exists() else "-") for s in STATES]


def inputs(root):
    """(name, value) pairs the key hashes; raises NoStamp for a state that never gets a stamp."""
    root = Path(root)
    rows = commit_rows(root)
    for top in GATE_TREES:
        for p in sorted((root / top).rglob("*")):
            rel = p.relative_to(root)
            if p.is_file() and not SKIP_PARTS & set(rel.parts) and p.name not in SKIP_FILES:
                rows.append((f"gate:{rel.as_posix()}", file_digest(p)))
    extra = root / ".githooks" / "stamp-inputs"
    names = list(READ_FILES)
    if extra.is_file():
        for line in extra.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                found = sorted(glob.glob(str(root / line), recursive=True))
                names += [os.path.relpath(f, root) for f in found] or [line]
    for name in dict.fromkeys(names):
        rows.append((f"read:{name}", file_digest(root / name)))
    for entry in sorted(os.scandir(root), key=lambda e: e.name):
        if entry.name == ".git" or not entry.is_dir():
            continue  # the gates walk top-level folders only (a root file is in the tree or READ_FILES)
        kind = "l" if entry.is_symlink() else "d"
        if kind == "d":
            p = Path(entry.path)
            kind += ("g" if (p / ".git").exists() else "") + ("e" if not any(os.scandir(p)) else "")
        rows.append((f"top:{entry.name}", kind))
    paths = git(root, "config", "-f", ".gitmodules", "--get-regexp", r"^submodule\..*\.path$", check=False)
    for line in (paths or "").splitlines():
        sm = line.split(" ", 1)[1]
        child = root / sm
        # A child's uncommitted work only warns while its pointer is not staged, and a staged pointer never gets
        # a stamp: so its HEAD and the kit paths the submodule gate looks for, never its status.
        kit = "".join("1" if (child / k).exists() else "0" for k in KIT_IN_CHILD)
        rows.append((f"sub:{sm}", f"{child_head(child)} {kit}"))
    # The knowledge gate resolves a staged record's `Target: <branch>` (an "Integration: merged" claim must be
    # reachable from it): a moved branch can change its verdict, so each named target's commit is an input.
    found = git(root, "grep", "--cached", "-h", "-I", "-o", "-E", r"Target: *[A-Za-z0-9_./-]+", "--", "*.md",
                check=False) or ""
    targets = sorted({t.split(":", 1)[1].strip() for t in found.splitlines()} - {"unknown", ""})
    if targets:
        refs = dict(line.split(" ", 1) for line in (git(root, "for-each-ref", "--format=%(refname) %(objectname)",
                                                        check=False) or "").splitlines() if " " in line)
        for t in targets:
            ref = t if t.startswith("refs/") else "refs/heads/" + t
            rows.append((f"target:{ref}", refs.get(ref, "-")))
    rows.append(("day", datetime.date.today().isoformat()))
    return rows


def key_of(rows):
    return hashlib.sha256("\n".join(f"{k}\t{v}" for k, v in rows).encode()).hexdigest()
