#!/usr/bin/env python3
"""Run the slow commit gates before `git commit`, outside git's index lock, and let the hook trust a signed stamp.

  gate_stamp.py record [-C DIR] [--or-run] run the full pre-commit gates on the index now; on green write a stamp
                                          (--or-run, what `check.sh --index` uses: run them even when no stamp can be)
  gate_stamp.py verify --git-pid PID ROOT (pre-commit, in the lock) exit 0 when a valid stamp matches the commit
  gate_stamp.py mark --git-pid PID ROOT   (pre-commit, after the full gates passed) leave the verdict
  gate_stamp.py verdict --git-pid PID ROOT (prepare-commit-msg) exit 0 when this commit's pre-commit passed
  gate_stamp.py key [-C DIR]              print the key and what it hashes (debugging a miss)
  gate_stamp.py hooks [-C DIR]            print the warning when git runs other hooks here than the kit's (#792, #855)

Git holds index.lock while pre-commit and prepare-commit-msg run, so slow gates make every other committer in the
clone wait. `record` runs the same gates first, without the lock: stage, `record`, then a plain `git commit`.
The key hashes every input the gates read: the index tree (`git write-tree`), HEAD, branch, MERGE_HEAD (and
CHERRY_PICK_HEAD, REVERT_HEAD), the bytes of .githooks/ and tooling/agent-kit/, the working-tree files the gates
read (AGENTS.md, .gitmodules, docs/QUALITY.md, .qualityignore, every path or glob listed in .githooks/stamp-inputs),
the commit of each branch a staged record names as its `Target:`,
the shape of the top-level folders, each submodule's HEAD and status, and the day. Never the whole `git status`:
another session's unrelated edits must not miss every time.
Stamps are HMAC-SHA256 signed with a per-clone secret (mode 600, in the git dir). `record` takes the key again
after the gates; when anything moved meanwhile it writes no stamp. No stamp is written for an unborn HEAD, a
staged submodule pointer move, an index with conflicts, or with a gate-weakening variable set.
In the lock, pre-commit runs `verify`: a match skips the slow gates and leaves a verdict for this git process.
Without a match it runs the full gates and, on green, `mark` leaves the same verdict. prepare-commit-msg skips the
gates pre-commit already passed only on that verdict, so `--no-verify` (no pre-commit) runs everything. `verify`
and `mark` accept only the git process their hook shell runs under.
A missing, unsigned, tampered or mismatched stamp means the full gates. `git commit -a` or `-- <paths>` commits a
different index: its key differs, and the full gates run. Stamps live an hour; verdicts name the commit and the
committing git (pid and start time) and are used once. A submodule's HEAD is read from its files, never with a
git process per child.
Exit 0 ok/match · 1 no match or nothing recorded · 2 the gates refused (record).
"""

import importlib.util
import argparse
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]
(GATE_TREES, KIT_IN_CHILD, READ_FILES, SKIP_FILES, SKIP_PARTS, STATES, NoStamp, child_head, commit_rows, file_digest,
 git, inputs, key_of, other_hooks) = kit.names("gate_stamp_inputs",
    "GATE_TREES KIT_IN_CHILD READ_FILES SKIP_FILES SKIP_PARTS STATES NoStamp child_head commit_rows file_digest git "
    "inputs key_of other_hooks")

WEAKENING = ("AGENT_KIT_SKIP", "AGENT_KIT_CHAIN_TEST", "AGENT_KIT_CROWD_THRESHOLD")
MAX_AGE_S = 3600  # the day is in the key too; a long life only adds risk


def store(root):
    d = Path(git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")) / "agent-kit"
    d.mkdir(parents=True, exist_ok=True)
    return d


def secret(root):
    path = store(root) / "gate-secret"
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "w") as fh:
            fh.write(secrets.token_hex(32))
    except FileExistsError:
        pass
    if path.stat().st_mode & 0o077:
        os.chmod(path, 0o600)
    return path.read_text().strip().encode()


def sign(root, *parts):
    return hmac.new(secret(root), "\0".join(parts).encode(), hashlib.sha256).hexdigest()


def prune(root):
    now = time.time()
    for sub in ("stamps", "verdicts"):
        for p in (store(root) / sub).glob("*"):
            if now - p.stat().st_mtime > MAX_AGE_S:
                p.unlink(missing_ok=True)


def write(root, sub, name, payload):
    d = store(root) / sub
    d.mkdir(exist_ok=True)
    tmp = d / f".{name}.{os.getpid()}"
    tmp.write_text(json.dumps(payload))
    os.replace(tmp, d / name)


def read(root, sub, name):
    try:
        return json.loads((store(root) / sub / name).read_text())
    except (OSError, ValueError):
        return None


def record(root, or_run=False):
    """Run the commit's gates on the staged snapshot and record a stamp when they pass. With or_run (check.sh
    --index), inputs that cannot be stamped (an unborn HEAD, a staged submodule pointer) still get the gates
    run, without a stamp."""
    bad = [v for v in WEAKENING + ("GIT_INDEX_FILE", "GIT_DIR", "GIT_WORK_TREE") if os.environ.get(v)]
    if bad:
        print(f"gate_stamp: not recording with {', '.join(bad)} set; unset it and record again")
        return 1
    gates = root / ".githooks" / "commit-gates"
    if not gates.is_file():
        print(f"gate_stamp: {gates} is missing; nothing to record")
        return 1
    daily = root / "tooling" / "agent-kit" / "daily.py"
    if daily.is_file():  # the hook's own repair, first, so it changes nothing inside the gates
        subprocess.run([sys.executable, str(daily), "repair", "--staged", "--write", "--stage"], cwd=root,
                       capture_output=True)
    env = dict(os.environ, AGENT_KIT_STAMP_RECORDING="1")
    try:
        before = key_of(inputs(root))
    except NoStamp as e:
        if not or_run:
            print(f"gate_stamp: no stamp ({e}); a plain `git commit` runs the full gates")
            return 1
        print(f"gate_stamp: no stamp for these inputs ({e}); running the gates without one")
        r = subprocess.run(["bash", str(gates)], cwd=root, env=env)
        print("gate_stamp: the gates refused" if r.returncode else
              "gate_stamp: every commit gate passed (no stamp: the commit runs them again)")
        return 2 if r.returncode else 0
    r = subprocess.run(["bash", str(gates)], cwd=root, env=env)
    if r.returncode:
        print("gate_stamp: the gates refused; no stamp written")
        return 2
    try:
        after = key_of(inputs(root))
    except NoStamp as e:
        after = f"none ({e})"
    if after != before:
        print("gate_stamp: the index, HEAD or a gate input changed while the gates ran; no stamp written. "
              "Record again once it is still.")
        return 1
    prune(root)
    write(root, "stamps", before, {"key": before, "at": time.time(), "sig": sign(root, "stamp", before)})
    if other_hooks(root):
        print(f"gate_stamp: recorded {before[:12]}, but no kit hook runs here to use it: see the warning below")
        return 0
    print(f"gate_stamp: recorded {before[:12]}; commit now with a plain `git commit -m <msg>` (not -a, not "
          f"-- <paths>) and the hook skips the slow gates")
    return 0


def verify(root, git_pid):
    started = git_process(git_pid)
    if not started:
        print("gate stamp: verify runs only inside the commit hook; full gates")
        return 1
    try:
        key = key_of(inputs(root))
    except NoStamp as e:
        print(f"gate stamp: none ({e}); full gates")
        return 1
    stamp = read(root, "stamps", key)
    if not stamp:
        if any((store(root) / "stamps").glob("*")):
            print("gate stamp: no stamp matches this commit (index, HEAD or a gate input moved); full gates")
        return 1
    ok = (stamp.get("key") == key and time.time() - float(stamp.get("at", 0)) < MAX_AGE_S
          and hmac.compare_digest(str(stamp.get("sig", "")), sign(root, "stamp", key)))
    if not ok:
        print("gate stamp: invalid signature or expired; full gates")
        return 1
    leave_verdict(root, git_pid, started)
    return 0


def git_process(git_pid):
    """The committing git's start time when the hook shell that started this process runs under git_pid and that
    process is git, else None. The start time ties a verdict to this git: a reused pid never matches."""
    r = subprocess.run(["ps", "-o", "ppid=", "-p", str(os.getppid())], capture_output=True, text=True)
    if r.returncode or r.stdout.strip() != str(git_pid):
        return None
    r = subprocess.run(["ps", "-o", "comm=", "-p", str(git_pid)], capture_output=True, text=True)
    if r.returncode or os.path.basename(r.stdout.strip()) not in ("git", "git.exe"):
        return None
    r = subprocess.run(["ps", "-o", "lstart=", "-p", str(git_pid)], capture_output=True, text=True)
    return " ".join(r.stdout.split()) if r.returncode == 0 and r.stdout.strip() else None


def leave_verdict(root, git_pid, started):
    """The verdict names the commit (tree, HEAD, branch, merge state), not every gate input: between the two hook
    phases only this commit's own hooks run, and prepare-commit-msg checks the commit is still the same one."""
    commit = key_of(commit_rows(root))
    write(root, "verdicts", str(git_pid), {"commit": commit, "pid": str(git_pid), "started": started,
                                           "at": time.time(),
                                           "sig": sign(root, "verdict", commit, str(git_pid), started)})


def mark(root, git_pid):
    started = git_process(git_pid)
    if not started:
        print("gate_stamp: mark runs only inside the commit hook")
        return 1
    try:
        leave_verdict(root, git_pid, started)
    except NoStamp:
        return 1
    return 0


def verdict(root, git_pid):
    path = store(root) / "verdicts" / str(git_pid)
    v = read(root, "verdicts", str(git_pid))
    path.unlink(missing_ok=True)
    started = git_process(git_pid)
    if not v or not started:
        return 1
    try:
        commit = key_of(commit_rows(root))
    except NoStamp:
        return 1
    return 0 if (v.get("commit") == commit and v.get("pid") == str(git_pid) and v.get("started") == started
                 and time.time() - float(v.get("at", 0)) < MAX_AGE_S
                 and hmac.compare_digest(str(v.get("sig", "")),
                                         sign(root, "verdict", commit, str(git_pid), started))) else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for cmd in ("record", "key", "hooks"):
        sub.add_parser(cmd).add_argument("-C", dest="dir", default=".")
    sub.choices["record"].add_argument("--or-run", action="store_true",
                                       help="inputs that cannot be stamped still get the gates run (check.sh --index)")
    for cmd in ("verify", "mark", "verdict"):
        p = sub.add_parser(cmd)
        p.add_argument("--git-pid", required=True)
        p.add_argument("root")
    a = ap.parse_args(argv)
    try:
        root = Path(git(Path(getattr(a, "dir", None) or a.root), "rev-parse", "--show-toplevel"))
        if a.cmd == "record":
            code, away = record(root, a.or_run), other_hooks(root)
            if away:
                print(f"warn: {away}")
            return code
        if a.cmd == "hooks":
            print(other_hooks(root) or "")
            return 0
        if a.cmd == "key":
            rows = inputs(root)
            print(key_of(rows))
            print("\n".join(f"{k}\t{v}" for k, v in rows))
            return 0
        return {"verify": verify, "mark": mark, "verdict": verdict}[a.cmd](root, a.git_pid)
    except (NoStamp, OSError) as e:
        print(f"gate_stamp: {e}; full gates")
        return 1


if __name__ == "__main__":
    sys.exit(main())
