"""Agent Communication (AC): where one repository's message records are, and how one is written (ac-guide.md).

Records live in Git, in the clone's own ref `refs/agent-kit/ac`: a history of its own beside the branches, one for all
worktrees. Its commits hold one small JSON file per record, which never changes:
  memory/ac/log/<YYYY-MM>/<DD>/<messageId>.json        a message a session here sent and the transport accepted
  memory/ac/received/<YYYY-MM>/<DD>/<messageId>.json   a message a session here received (never its text)
  memory/ac/delivery/<YYYY-MM>/<DD>/<messageId>-<state>.json   its last word on delivery: claimed or discarded
  memory/ac/people/<session>/<time>.json, work/<work>/<time>-r<n>-<state>.json   what an agent said of a contact, an outcome

Writing uses Git's plumbing only: no branch, HEAD, working tree or index of the person's is touched and no hook runs. A
new record is first a file in `<git common dir>/agent-kit/ac/pending/`, for the moment until the ref holds it, or, when
Git fails, until the next record or `ac.py status` tries again; reading counts both. The ref moves only from the commit it
was read at, so a writer another one overtook builds its commit again. Reading also takes the prototype's committed
records, memory/ac/{logbook,inbox,claims,workbook,phonebook} and memory/kac/, where they are; they are never written.
That folder also holds, for this clone only: `people.json` (names and local checkouts of the sessions met), `drafts/`,
`state.json` (how far each session's log was read), `visibility.json`.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from uuid import UUID

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]

REF, FAR = "refs/agent-kit/ac", "refs/agent-kit/remotes/"  # FAR<remote>: that remote's ref as `ac.py sync` last saw it
BASE, LEGACY = "memory/ac", "memory/kac"
OWN = ("log", "received", "delivery", "people", "work")
OLD = {"logbook": "log", "inbox": "received", "claims": "claims", "workbook": "workbook", "phonebook": "phonebook"}
MAX_BYTES = 128 << 10
IDENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,99}")


class Problem(ValueError):
    """Something the caller must change; the message says what."""


def git(cwd, *args, data=None, env=None):
    """A CompletedProcess of bytes; never raises on a git failure, never asks the network for a missing object."""
    clean = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") or k.startswith("GIT_CONFIG")}
    try:
        return subprocess.run(["git", "--no-optional-locks", "-C", str(cwd), *args], input=data, capture_output=True,
                              env={**clean, "GIT_NO_LAZY_FETCH": "1", **(env or {})}, timeout=120)
    except (OSError, subprocess.TimeoutExpired) as error:
        return subprocess.CompletedProcess(args, 1, b"", str(error).encode())


def out(cwd, *args):
    r = git(cwd, *args)
    return r.stdout.decode(errors="replace").strip() if r.returncode == 0 else ""


class Home:
    """The one repository a path belongs to: out of a submodule into the repository that holds it (a foreign tree is
    never written), and one for all worktrees of a clone. ROOT: the checkout whose files are read; COMMON: its git dir."""

    def __init__(self, path):
        root = out(path, "rev-parse", "--show-toplevel")
        while root and (above := out(root, "rev-parse", "--show-superproject-working-tree")):
            root = above
        if not root:
            raise Problem(f"not a git checkout: {path}")
        self.root = Path(root).resolve()
        self.common = Path(out(root, "rev-parse", "--path-format=absolute", "--git-common-dir")).resolve()
        self.local = self.common / "agent-kit" / "ac"
        self.pending = self.local / "pending"

    @property
    def name(self):
        return repo_name(self.root)


def repo_name(path):
    """`owner/name` from the origin's address (never its host's credentials), else the main checkout's folder name."""
    url = out(path, "config", "--get", "remote.origin.url").rstrip("/").removesuffix(".git")
    if re.match(r"[a-z][a-z0-9+.-]*://", url, re.I) and not url.lower().startswith("file:"):
        found = url.split("://", 1)[1].partition("/")[2]
    else:
        scp = re.match(r"(?:[^@/]+@)?[^:/]+:(.+)$", url)
        found = scp[1].lstrip("/") if scp else ""
    if found:
        return found[-200:]
    common = out(path, "rev-parse", "--path-format=absolute", "--git-common-dir")
    folder = Path(common).parent if common.endswith("/.git") else Path(path)
    return folder.name[:200]


def ident(value, what="id"):
    if not isinstance(value, str) or not IDENT.fullmatch(value) or ".." in value:
        raise Problem(f"not a usable {what}: {str(value)[:60]!r}")
    return value


def work_id(value):
    try:
        if isinstance(value, str) and len(value) == 36:
            return str(UUID(value))
    except ValueError:
        pass
    raise Problem("a work id is a UUID (`ac.py id` prints one)")


def revision(value):
    if type(value) is not int or not 1 <= value <= 999999:
        raise Problem("a revision is a whole number from 1")
    return value


def timestamp(value=None):
    """UTC with milliseconds, from milliseconds since 1970, an ISO time with an offset, or now."""
    try:
        if value is None:
            when = datetime.now(timezone.utc)
        elif isinstance(value, (int, float)) and not isinstance(value, bool):
            when = datetime.fromtimestamp(value / 1000, timezone.utc)
        else:
            when = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (ValueError, OverflowError, OSError):
        raise Problem(f"not a time: {str(value)[:40]!r}") from None
    if when.tzinfo is None:
        raise Problem("a time needs its UTC offset, as in 2026-01-31T09:00:00+04:00")
    return when.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def key_of(kind, name, at):
    return f"{kind}/{at[:7]}/{at[8:10]}/{name}.json"


def plumb(home, *args, data=None, env=None):
    """Git on the clone's own folder, whatever worktree this runs in."""
    return git(home.common, *args, data=data, env={"GIT_DIR": str(home.common), **(env or {})})


def listed(rows):
    """{path: blob id} of the records among the rows of `git ls-files -s -z` or `git ls-tree -r -z`."""
    found = {}
    for row in rows.split(b"\0"):
        info, tab, path = row.partition(b"\t")
        info = info.decode().split()
        if tab and path.endswith(b".json") and info[0] in ("100644", "100755"):
            found[path.decode(errors="replace")] = info[2] if info[1] == "blob" else info[1]
    return found


def tip(home, ref=REF):
    r = plumb(home, "rev-parse", "-q", "--verify", f"{ref}^{{commit}}")
    return r.stdout.decode().strip() if r.returncode == 0 else ""


def records(home, commit):
    """{path: blob id} of the records COMMIT ('' for none) holds."""
    return listed(plumb(home, "ls-tree", "-r", "-z", "--full-tree", commit).stdout) if commit else {}


def tracked(home):
    """The records Git holds here: the ref's, and the prototype's that this checkout tracks."""
    return {**listed(git(home.root, "ls-files", "-s", "-z", "--", BASE, LEGACY).stdout), **records(home, tip(home))}


def waiting(home):
    """{the record's path: the file that waits until the ref holds it}."""
    found = home.pending.rglob("*.json") if home.pending.is_dir() else ()
    return {f"{BASE}/{p.relative_to(home.pending).as_posix()}": p for p in found}


def split(path):
    """(what the record is, its name) of a record's path in the layout of today or of the prototype; None for others."""
    parts = path.split("/")
    group = parts[2] if len(parts) > 3 else ""
    if parts[:2] == ["memory", "ac"] and group in OWN:
        return group, parts[-1][:-5]
    return (OLD[group], parts[-1][:-5]) if group in OLD else None


def contents(home, oids):
    """{blob id: its bytes} for those of OIDS this clone has, in one Git call."""
    oids, found, pos = list(dict.fromkeys(oids)), {}, 0
    data = plumb(home, "cat-file", "--batch", data="".join(f"{o}\n" for o in oids).encode()).stdout if oids else b""
    for oid in oids:
        end = data.find(b"\n", pos)
        head = data[pos:end].split()
        if end < 0:
            break
        pos = end + 1
        if len(head) == 3:  # else it is not in this clone (a partial one)
            found[oid] = data[pos:pos + int(head[2])]
            pos += int(head[2]) + 1
    return found


def facts(home):
    """[(kind, path, record)]: every readable record here, in Git or waiting, a message once."""
    texts = {}
    for path, file in waiting(home).items():  # these first: one that lands meanwhile is in the ref when that is read
        try:
            texts[path] = file.read_bytes()
        except OSError:
            continue
    blobs = tracked(home)
    data = contents(home, blobs.values())
    texts.update({path: data[oid] for path, oid in blobs.items() if oid in data})
    rows, had = [], set()
    for path in sorted(texts, key=lambda p: (split(p) or ("",))[0] + p):
        what = split(path)
        if not what or len(texts[path]) > MAX_BYTES or what[0] in ("log", "received", "claims") and what in had:
            continue
        try:
            row = json.loads(texts[path])
        except ValueError:
            continue
        if isinstance(row, dict):
            had.add(what)
            rows.append((what[0], path, row))
    return rows


@contextmanager
def writer(home):
    """One writer at a time in the clone, whatever worktree it runs in; what it added goes into the ref at the end."""
    home.local.mkdir(parents=True, exist_ok=True)
    os.chmod(home.local, 0o700)
    with (home.local / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield
        kit.load("ac_ref").land(home)


def place(path, data):
    """DATA at PATH, whole or not at all."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".new-")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def encoded(row):
    return (json.dumps(row, ensure_ascii=False, sort_keys=True, indent=1) + "\n").encode("utf-8", "replace")


def seen(home):
    """{"log/<id>", "received/<id>", ...}: each message recorded here."""
    return {"/".join(what) for path in [*waiting(home), *tracked(home)] if (what := split(path))}


def add(home, key, row):
    """Write one new record (inside `writer`, which puts it into the ref)."""
    place(home.pending / key, encoded(row))
    return f"{BASE}/{key}"


def local(home, name):
    try:
        data = json.loads((home.local / name).read_text())
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def save_local(home, name, data):
    place(home.local / name, encoded(data))
    os.chmod(home.local / name, 0o600)
