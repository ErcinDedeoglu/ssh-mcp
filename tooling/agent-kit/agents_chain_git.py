"""Git reads for the chain gate: the work tree's untracked files, gitignore checks, and staged bytes read through one
`git cat-file --batch` per root. agents_chain_lib.py re-exports every name."""

import atexit
import os
import subprocess


def run(cmd):
    return subprocess.run(cmd, capture_output=True)


def is_git(root):
    r = run(["git", "-C", root, "rev-parse", "--is-inside-work-tree"])
    return r.returncode == 0 and r.stdout.strip() == b"true"


def list_others(root):
    r = run(["git", "-C", root, "ls-files", "-z", "--others", "--exclude-standard"])
    if r.returncode != 0:
        return []
    out = []
    for rec in r.stdout.split(b"\0"):
        if not rec:
            continue
        out.append(rec.decode("utf-8", "surrogateescape").replace("\\", "/").strip("/"))
    return out


def linked_worktrees(root):
    """The clone's other worktrees inside ROOT, relative to it: checkouts of their own, never this one's content (#730).
    Proof, not a name: the folder's `.git` file points at this clone's worktrees/<id>, whose `gitdir` points back; and a
    folder this checkout's index holds a path in is its content."""
    def pointed(file, start, prefix=b""):
        try:
            with open(file, "rb") as fh:
                line = fh.read(4096).split(b"\n")[0]
        except OSError:
            return None
        return os.path.realpath(os.path.join(os.fsencode(start), line[len(prefix):])) if line.startswith(prefix) else None

    top, out = os.path.realpath(root), []
    common = run(["git", "-C", root, "rev-parse", "--path-format=absolute", "--git-common-dir"]).stdout.rstrip(b"\n")
    admin = os.path.realpath(os.path.join(common, b"worktrees"))
    for line in run(["git", "-C", root, "worktree", "list", "--porcelain"]).stdout.splitlines():
        path = os.path.realpath(os.fsdecode(line[len(b"worktree "):]))
        if not line.startswith(b"worktree ") or not path.startswith(top + os.sep):
            continue
        rel, link = os.path.relpath(path, top).replace("\\", "/"), os.path.join(path, ".git")
        own = pointed(link, path, b"gitdir: ")
        if (own and os.path.dirname(own) == admin and pointed(os.path.join(os.fsdecode(own), "gitdir"), os.fsdecode(own))
                == os.fsencode(link) and not run(["git", "-C", root, "ls-files", "--", f":(literal){rel}"]).stdout):
            out.append(rel)
    return out


def ignored(root, rel):
    if not is_git(root):
        return False
    return run(["git", "-C", root, "check-ignore", "-q", "--", rel]).returncode == 0


_index_batch = {}


@atexit.register
def _close_index_batch():
    for batch in _index_batch.values():
        batch["proc"].stdin.close()
        batch["proc"].wait()
    _index_batch.clear()


def index_blob(root, rel):
    """Staged bytes of rel, or None when nothing is staged there. One `git cat-file --batch` per root serves every
    read: a process per AGENTS.md cost ~25 s on a tree with ~1000 of them. Fail closed: a reply cut short, or a
    header that is neither an object nor `<name> missing`, raises, so a gate never judges a partial file."""
    batch = _index_batch.get(root)
    if batch is None:
        proc = subprocess.Popen(["git", "-C", root, "cat-file", "--batch"],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        batch = _index_batch[root] = {"proc": proc, "cache": {}}
    if rel in batch["cache"]:
        return batch["cache"][rel]
    data = None
    if "\n" not in rel:
        proc = batch["proc"]
        proc.stdin.write(f":{rel}\n".encode())
        proc.stdin.flush()
        line = proc.stdout.readline()
        header = line.split()
        if not line:
            raise RuntimeError(f"git cat-file --batch ended while reading :{rel}")
        if len(header) == 3 and header[1] in (b"blob", b"tree", b"commit", b"tag") and header[2].isdigit():
            size = int(header[2])
            body = proc.stdout.read(size + 1)
            if len(body) != size + 1 or body[-1:] != b"\n":
                raise RuntimeError(f"git cat-file --batch cut :{rel} short ({max(len(body) - 1, 0)} of {size} bytes)")
            data = body[:-1] if header[1] == b"blob" else None
        elif line.rstrip(b"\n") != f":{rel} missing".encode():
            raise RuntimeError(f"git cat-file --batch answered :{rel} with an unknown header: {line[:200]!r}")
    else:
        result = run(["git", "-C", root, "show", f":{rel}"])
        data = result.stdout if result.returncode == 0 else None
    batch["cache"][rel] = data
    return data
