"""Agent Communication (AC): writing the clone's record ref, refs/agent-kit/ac, and sharing it (ac_store.py, ac-guide.md).

  land(home)          put what waits into the ref; under the clone's one lock (ac_store.writer)
  sync(home, remote)  take the remote's records, join them with these, push the result; never by force
  strip(home)         begin the ref anew with every record but no text and no names
  only_here(home)     {remote: how many records it lacked at the last sync}

Joining is a union: every record is a file of its own under a name no other record has, so two clones add side by side. An
outcome is one too, so both clones' words on a work stay and ac_book.py says which holds. Should one name hold two
contents, the one without text wins (withdrawn text stays withdrawn), else the smaller in byte order: every clone chooses
alike, whoever syncs first.
"""
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]
(BASE, FAR, OWN, REF, Problem, contents, encoded, git, out, place, plumb, records, tip, waiting, writer) = kit.names(
    "ac_store", "BASE FAR OWN REF Problem contents encoded git out place plumb records tip waiting writer")
bare, bodies, look = kit.names("ac_policy", "bare bodies look")
OURS = re.compile(rf"{BASE}/(?:{'|'.join(OWN)})(?:/[A-Za-z0-9][\w.:-]*){{1,4}}\.json")  # nothing else is taken from a remote


def compose(home, base, parents, rows, words):
    """A new commit with BASE's records and ROWS, {path: blob id}, through an index of its own (inside `writer`)."""
    for left in home.local.glob(".index-*"):
        shutil.rmtree(left, ignore_errors=True)  # of a writer that was killed
    who = {f"GIT_{role}_{part}": value for role in ("AUTHOR", "COMMITTER") for part, value in
           (("NAME", "agent-kit"), ("EMAIL", "agent-kit@localhost"))}  # never the person's name on what they did not write
    with tempfile.TemporaryDirectory(dir=home.local, prefix=".index-") as folder:
        def run(*args, data=None):
            r = plumb(home, "-c", "core.hooksPath=/dev/null", "-c", "core.splitIndex=false", "-c", "core.fsmonitor=false", "-c", "core.sparseCheckout=false", *args,
                      data=data, env={"GIT_INDEX_FILE": f"{folder}/index", "GIT_WORK_TREE": folder, **who})
            if r.returncode:
                raise Problem(f"git {args[0]}: {r.stderr.decode(errors='replace').strip()[-300:]}")
            return r.stdout.decode().strip()
        if base:
            run("read-tree", base)
        run("update-index", "-z", "--add", "--index-info", data="".join(f"100644 {o}\t{p}\0" for p, o in rows.items()).encode())
        return run("commit-tree", run("write-tree"), *(x for p in parents for x in ("-p", p)), "-m", words)


def move(home, new, old, ref=REF):
    """Whether REF went from OLD ('': it was not there) to NEW: Git compares and moves in one step, and runs no hook."""
    quiet = ("-c", "core.hooksPath=/dev/null", "-c", "core.logAllRefUpdates=false", "update-ref", "--no-deref")
    if plumb(home, *quiet, ref, new, old).returncode:
        return False
    if plumb(home, "rev-list", "--objects", "--quiet", new, *(("--not", old) if old else ())).returncode == 0:
        return True
    plumb(home, *quiet, *((ref, old, new) if old else ("-d", ref, new)))
    return False  # a `git gc --prune=now` took a new object before the ref held it: the caller writes it again


def written(home, paths):
    """The blob ids of the waiting PATHS, stored as they are."""
    r = git(home.pending, "hash-object", "-w", "--no-filters", "--stdin-paths", env={"GIT_DIR": str(home.common)},
            data="".join(path[len(BASE) + 1:] + "\n" for path in paths).encode())
    oids = r.stdout.decode().split()
    if r.returncode or len(oids) != len(paths):
        raise Problem(f"git hash-object: {r.stderr.decode(errors='replace').strip()[-300:]}")
    return oids


def land(home):
    """'' once the ref holds everything that waited, or why it still waits. What it may hold is asked again."""
    try:
        for left in home.pending.rglob(".new-*") if home.pending.is_dir() else ():
            left.unlink(missing_ok=True)  # half a file of a writer that was killed
        files = waiting(home)
        if not files:
            return ""
        state, why = bodies(home)
        for file in files.values() if state != "on" else ():
            if (less := bare(row := json.loads(file.read_bytes()), why)) != row:
                place(file, encoded(less))
        for turn in range(8):
            old, why = tip(home), "other writers were faster each time"
            have = records(home, old)
            new = [path for path in files if path not in have]
            try:
                if not new or move(home, compose(home, old, [old] if old else [], dict(zip(new, written(home, new))),
                                                 f"Agent Communication: {len(new)} record(s)"), old):
                    shutil.rmtree(home.pending, ignore_errors=True)
                    return ""
            except Problem as error:  # also what a cleanup took between two steps
                why = str(error)
            time.sleep(0.02 * (turn + 1))
        return why
    except (OSError, ValueError) as error:
        return str(error)


def holds_text(home, commit):
    """Whether any record in COMMIT's whole history has text or names: whoever gets the ref gets all of it."""
    rows = plumb(home, "rev-list", "--objects", commit).stdout.decode(errors="replace").splitlines() if commit else []
    blobs = [row.split(" ", 1)[0] for row in rows if row.endswith(".json")]
    found = contents(home, blobs)
    if len(found) < len(set(blobs)):
        return True  # one is not in this clone: nobody can say
    for data in found.values():
        try:
            row = json.loads(data)
        except ValueError:
            return True
        if not isinstance(row, dict) or bare(row, "") != row:
            return True
    return False


def join(home, far):
    """The commit that holds these records and FAR's (inside `writer`)."""
    for _ in range(20):
        ours = tip(home)
        base = out_of(plumb(home, "merge-base", ours, far)) if ours else ""
        if base == far:
            return ours
        here, there = records(home, ours), records(home, far)
        rows = {p: o for p, o in there.items() if here.get(p) != o and OURS.fullmatch(p)}
        both = {p: o for p, o in rows.items() if p in here}
        data = contents(home, [*both.values(), *(here[p] for p in both)])
        for path, oid in both.items():
            if min((b'"withheld"' not in data[o], data[o], o) for o in (oid, here[path]))[2] != oid:
                del rows[path]
        straight = base == (ours or base) and all(OURS.fullmatch(p) for p in there)
        new = far if straight else compose(home, ours, [c for c in (ours, far) if c], rows,
                                                   "Agent Communication: records of two clones")
        if move(home, new, ours):
            return new
    raise Problem("other writers were faster each time; try again")


def out_of(result):
    return result.stdout.decode(errors="replace").strip() if result.returncode == 0 else ""


def theirs(home, *args):
    """The person's own Git, with their credentials and hooks; it never waits for an answer at a prompt."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") or k.startswith(("GIT_CONFIG", "GIT_SSH", "GIT_ASKPASS"))}
    try:
        r = subprocess.run(["git", "-C", str(home.root), *args], capture_output=True, stdin=subprocess.DEVNULL, timeout=600,
                           start_new_session=True, env={**env, "GIT_TERMINAL_PROMPT": "0"})  # no terminal for SSH to ask on
    except subprocess.TimeoutExpired:
        raise Problem(f"git {args[0]} took more than ten minutes") from None
    return r, (r.stdout + r.stderr).decode(errors="replace").strip()


CHOICE = ("To share the text, the owner says `git config agent-kit.ac-bodies on`; to share only ids, times and kinds, "
          "`ac.py strip-text` begins the records anew without it")


def sync(home, remote):
    if remote not in out(home.root, "remote").splitlines():
        raise Problem(f"no remote {remote!r} here")
    ref = FAR + remote
    look(home, now=True)
    state, why = bodies(home, now=True)
    if state != "on" and holds_text(home, tip(home)):
        raise Problem(f"nothing was sent: the records hold text, and {why}. {CHOICE}")
    taken = 0
    for _ in range(5):
        r, said = theirs(home, "ls-remote", "--refs", remote, REF)
        if r.returncode:
            raise Problem(f"{remote} does not answer: {said[-300:]}")
        far = r.stdout.decode().split("\t")[0]
        if far:
            r, said = theirs(home, "fetch", "-q", "--no-tags", "--no-write-fetch-head", "--no-recurse-submodules", "--no-prune",
                             "--no-auto-maintenance", "--no-filter", "--refmap=", remote, f"+{REF}:{ref}")
            if r.returncode:
                raise Problem(f"could not fetch the records of {remote}: {said[-300:]}")
            far = tip(home, ref)
            if state != "on" and holds_text(home, far):
                raise Problem(f"nothing was taken or sent: the records on {remote} hold text, and {why}. The owner says `git config "
                              f"agent-kit.ac-bodies on`, or removes them there first (`git push {remote} :{REF}`)")
        with writer(home):
            before = len(records(home, tip(home)))
            new = join(home, far) if far else tip(home)
            taken += len(records(home, new)) - before
        if not new:
            return {"taken": 0, "sent": 0, "records": 0}
        have, old = records(home, new), records(home, far)
        if new != far:
            if state != "on" and holds_text(home, new):
                raise Problem(f"nothing was sent: the records hold text, and {why}. {CHOICE}")
            r, said = theirs(home, "push", "-q", "--no-follow-tags", "--recurse-submodules=no", remote, f"{new}:{REF}")
            if r.returncode and re.search(r"non-fast-forward|fetch first|stale info|cannot lock ref|reference already exists", said):
                continue  # another clone was first: take its records, too
            if r.returncode:
                raise Problem(f"{remote} did not take the records: {said[:1500]}")  # the reason comes first, then long paths
            move(home, new, tip(home, ref), ref)
        return {"taken": taken, "sent": len(have.keys() - old.keys()), "records": len(have)}
    raise Problem(f"{remote} changed each time; try again")


def only_here(home):
    have = records(home, tip(home)).keys()
    return {remote: len(have - records(home, tip(home, FAR + remote)).keys()) for remote in out(home.root, "remote").splitlines()}


def strip(home):
    """How many records lost their text. The old commits have no name any more; Git deletes them with its next cleanup."""
    with writer(home):
        if stuck := land(home):
            raise Problem(f"some records still wait: {stuck}")
        old = tip(home)
        have = records(home, old)
        data, count = contents(home, have.values()), 0
        for path, oid in have.items():
            row = json.loads(data[oid])
            less = bare(row, "the text was taken out")
            count += less != row
            place(home.pending / path[len(BASE) + 1:], encoded(less))
        rows = dict(zip(have, written(home, list(have)))) if have else {}
        if have and not move(home, compose(home, "", [], rows, "Agent Communication: records without text"), old):
            raise Problem("another writer was faster; try again")
        for remote in out(home.root, "remote").splitlines():
            plumb(home, "-c", "core.hooksPath=/dev/null", "update-ref", "-d", FAR + remote)  # holds the text as well
        for path in home.local.glob("vectors.sqlite*"):
            path.unlink()
    return count
