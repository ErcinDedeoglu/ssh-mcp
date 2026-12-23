"""What submodules.sh reads about each git submodule: its .gitmodules entry, its pin (the gitlink in the
index), its checkout state, and its sidecar NOTES.md review stamp compared with the pin.

Imported by the register program in submodules.sh, which puts this folder on PYTHONPATH."""

import subprocess

STAMP = "<!-- agent-kit:reviewed-at:"


def git(root, *args, cwd=None, strip=True):
    r = subprocess.run(
        ["git", "-C", str(root if cwd is None else cwd), *args], capture_output=True, text=True
    )
    out = r.stdout
    return r.returncode, out.strip() if strip else out.rstrip("\n")


def submodules(root):
    if not (root / ".gitmodules").exists():
        return []
    code, out = git(
        root, "config", "-f", ".gitmodules", "--get-regexp", r"^submodule\..*\.path$"
    )
    if code != 0 or not out:
        return []
    entries = []
    for line in out.splitlines():
        key, _, path = line.partition(" ")
        name = key[len("submodule.") : -len(".path")]
        _, url = git(root, "config", "-f", ".gitmodules", "--get", f"submodule.{name}.url")
        entries.append({"name": name, "path": path.strip(), "url": url or "n/a"})
    return sorted(entries, key=lambda e: e["path"])


def state_for(root, entry):
    """(pinned_sha, state) — uninit/clean/dirty-tree/pointer-moved/conflict."""
    path = entry["path"]
    # strip=False: the leading status char is significant and would be eaten.
    code, out = git(root, "submodule", "status", "--", path, strip=False)
    if code != 0 or not out:
        return "n/a", "unknown"
    line = out.splitlines()[0]
    prefix, rest = line[:1], line[1:]
    if prefix not in ("-", "+", "U", " "):
        prefix, rest = " ", line
    sha = rest.split(" ", 1)[0][:12] if rest else "n/a"
    if prefix == "-":
        return sha, "uninit"
    if prefix == "U":
        return sha, "conflict"
    if prefix == "+":
        return sha, "pointer-moved"
    dcode, dout = git(root, "status", "--porcelain", cwd=root / path)
    if dcode != 0:
        return sha, "unreadable"
    return (sha, "dirty-tree") if dout else (sha, "clean")


def read_stamp(sidecar_dir):
    """The sha the sidecar notes were last reviewed at, or None."""
    notes = sidecar_dir / "NOTES.md"
    if not notes.exists():
        return None
    for line in notes.read_text(encoding="utf-8").splitlines():
        if STAMP in line:
            val = line.split(STAMP, 1)[1].split("-->", 1)[0].strip()
            return None if val in ("", "unreviewed") else val
    return None


# The committed register is built from committed content only (the gitlink in the index
# and the sidecar stamp), never from this clone's checkouts, so every clone regenerates
# the same file. Checkout state is printed by check.sh, which is local output.
def pin_for(root, entry):
    """The submodule's pin: its gitlink in the index (12 characters), or 'n/a'."""
    code, out = git(root, "ls-files", "-s", "--", entry["path"])
    for line in out.splitlines() if code == 0 else []:
        meta = line.split("\t", 1)[0].split()
        if len(meta) >= 2 and meta[0] == "160000":
            return meta[1][:12]
    return "n/a"


def drift_for(sidecar_dir, pinned):
    """Sidecar stamp against the pin.

    MATCH          the notes were reviewed at the pinned commit
    STALE <sha>    the notes were reviewed at another commit
    UNREVIEWED     no stamp yet
    """
    stamp = read_stamp(sidecar_dir)
    if stamp is None:
        return "UNREVIEWED"
    if pinned != "n/a" and stamp == pinned[: len(stamp)]:
        return "MATCH"
    return f"STALE {stamp[:12]}"
