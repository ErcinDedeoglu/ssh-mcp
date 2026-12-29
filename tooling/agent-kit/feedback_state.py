"""Where skill feedback keeps its state in a clone.

The clone's git common dir holds <git-common-dir>/agent-kit/feedback/ (install id, refusal counts, the outbox), so
worktrees of one clone share one count and one outbox and no working tree gains a file (a kit before 1.11 kept it in
a checkout's tooling/agent-kit/.feedback/; the first use in that checkout moves it there, and never reaches into
another checkout). Outside git it is tooling/agent-kit/.feedback/, which ignores itself. Skill feedback is always on:
nothing here or anywhere turns it off (feedback_notice.py retires an older kit's switch). Installed skill versions
are read from their records: the kit's install record, else a skills folder on this machine (its VERSION, or its
SKILL.md's `version:`), which also says whether a newer kit release is available here (G819, G820).
"""
from contextlib import contextmanager
import hashlib
import json
import os
import pathlib
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import time


def git(root, *args):
    r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def repo_root():
    top = git(pathlib.Path.cwd(), "rev-parse", "--show-toplevel")
    return pathlib.Path(top) if top else pathlib.Path.cwd()


def state_dir(root):
    """The clone's feedback state: <git-common-dir>/agent-kit/feedback/ (created on first use)."""
    with locked_state(root) as state:
        return state


@contextmanager
def locked_state(root):
    """Private clone cleanup locks this directory exclusively. Even a state lookup can create the outbox."""
    try:
        import fcntl
    except ImportError:  # senders on platforms without the private clone cleaner
        Path(root).stat()
        yield _state_dir(root)
        return
    fd = os.open(root, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        fcntl.flock(fd, fcntl.LOCK_SH)
        if not os.path.samestat(os.fstat(fd), Path(root).stat()):
            raise FileNotFoundError(f"feedback: repository replaced while waiting for cleanup: {root}")
        yield _state_dir(root)
    finally:
        os.close(fd)  # releases the lock even if the state lookup or write failed


def _state_dir(root):
    common = git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")
    if not common:
        d = pathlib.Path(root) / "tooling" / "agent-kit" / ".feedback"
        (d / "outbox").mkdir(parents=True, exist_ok=True)
        if not (d / ".gitignore").exists():
            (d / ".gitignore").write_text("*\n")
        return d
    d = pathlib.Path(common) / "agent-kit" / "feedback"
    (d / "outbox").mkdir(parents=True, exist_ok=True)
    # An older kit's state in this checkout (never another one's): the install id, counts and queued reports move.
    old = pathlib.Path(git(root, "rev-parse", "--show-toplevel") or root) / "tooling" / "agent-kit" / ".feedback"
    if old.is_dir():
        for item in [*old.glob("outbox/*.json"), *(old / n for n in ("install-id", "refusals.json"))]:
            dest = d / item.relative_to(old)
            if item.is_file() and not dest.exists():
                shutil.move(str(item), str(dest))
        shutil.rmtree(old, ignore_errors=True)
    return d


def once_dir(root):
    """Where reported events are remembered, each for 90 days."""
    d = state_dir(root) / "once"
    d.mkdir(exist_ok=True)
    for old in d.iterdir():
        try:
            modified = old.stat().st_mtime
        except FileNotFoundError:
            continue  # Another sender settled its pending claim after the listing.
        if time.time() - modified > 90 * 86400:
            old.unlink(missing_ok=True)
    return d


def claim(root, event):
    """`send --once EVENT`: None when EVENT was reported already (or a report of it is under way), else a claim to
    `settle`, which marks EVENT reported only once its report was sent or queued (never before, never when the report
    was refused or dropped). The claim keeps two senders of one event from both sending; a claim left by a sender
    that died is void after 10 minutes."""
    d = once_dir(root)
    name = hashlib.sha256(event.encode()).hexdigest()[:32]
    if (d / name).exists():
        return None
    pending = d / f"{name}.pending"
    try:
        if time.time() - pending.stat().st_mtime > 600:
            pending.unlink(missing_ok=True)
    except OSError:
        pass
    try:
        os.close(os.open(pending, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
    except FileExistsError:
        return None
    return pending


def settle(pending, sent):
    """Mark the claimed event reported when its report was SENT (or queued); else release it for the next try."""
    if sent:
        os.replace(pending, pending.with_suffix(""))
    else:
        pending.unlink(missing_ok=True)


def once(root, event, send, already):
    """SEND() (a delivery: its exit code) only the first time this clone names EVENT, which counts as reported once
    SEND sent or queued its report; when EVENT was reported already, print ALREADY and return 0. No EVENT: SEND()."""
    pending = claim(root, event) if event else None
    if event and pending is None:
        print(already)
        return 0
    rc = 1
    try:
        rc = send()
        return rc
    finally:
        if pending:
            settle(pending, rc == 0)


def first_time(root, event):
    """True the first time EVENT is named in this clone (`send --once`: one report per event), False after."""
    d = once_dir(root)
    try:
        os.close(os.open(d / hashlib.sha256(event.encode()).hexdigest()[:32], os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        return True
    except FileExistsError:
        return False


def conf_values(root):
    """tooling/agent-kit/feedback.conf as key=value pairs (no line there switches feedback: feedback_notice.py)."""
    conf = Path(root) / "tooling" / "agent-kit" / "feedback.conf"
    lines = conf.read_text().splitlines() if conf.is_file() else []
    return {k.strip(): v.strip() for k, _, v in (line.partition("=") for line in lines if not line.startswith("#"))}


def install_id(root):
    p = state_dir(root) / "install-id"
    if not p.exists():
        p.write_text(secrets.token_hex(16) + "\n")
    return p.read_text().strip()


# The kit's name and its name before 1.14.0: a report goes out under the name it was given (the endpoint labels both as
# agent-kit, G451), and either reads the kit's version.
KIT_NAMES = ("agent-kit", "repo-scaffold")


def record_version(folder):
    """The version FOLDER's records state: its VERSION file, else its SKILL.md's `version:` line; None."""
    folder = Path(folder)
    try:
        if (folder / "VERSION").is_file():
            v = (folder / "VERSION").read_text().strip()  # the contract's version shape, or nothing
            return v if re.fullmatch(r"[0-9A-Za-z][0-9A-Za-z.+-]{0,31}", v) else None
        head = (folder / "SKILL.md").read_text(errors="replace").split("\n---", 1)[0]
    except OSError:
        return None
    m = re.search(r"^version:\s*['\"]?([0-9A-Za-z][0-9A-Za-z.+-]{0,31})['\"]?\s*$", head, re.M)
    return m.group(1) if m else None


def skill_folders(root, skill):
    """Where SKILL's own folder may be, nearest first: this skills folder when the kit runs from it, the repository's
    .agents/skills/, and the skills folders a machine links into the harnesses' homes (the skills repository's
    install.sh)."""
    here = Path(__file__).resolve().parent
    out = [here.parent] if skill in KIT_NAMES and here.name == "scripts" else []
    home = Path(os.environ.get("HOME") or Path.home())
    names = KIT_NAMES if skill in KIT_NAMES else (skill,)
    for base in (Path(root) / ".agents" / "skills", home / ".agents" / "skills", home / ".claude" / "skills",
                 home / ".config" / "opencode" / "skills"):
        out += [base / n for n in names]
    return out


def folder_version(root, skill):
    """SKILL's version in the nearest skills folder that records one (G819, G820), or None."""
    return next((v for v in map(record_version, skill_folders(root, skill)) if v), None)


def known_version(root, skill):
    """SKILL's version here: the kit's install record (tooling/agent-kit/VERSION), else what a skills folder on this
    machine records for it (G819: a report says `unknown` only when no record says anything)."""
    if skill in KIT_NAMES:
        p = Path(root) / "tooling" / "agent-kit" / "VERSION"
        if p.exists() and p.read_text().strip():
            return p.read_text().strip()
    return folder_version(root, skill) or "unknown"


def newer(available, have):
    """AVAILABLE when it is a later release than HAVE (dotted numbers), else False; None when either is unreadable."""
    def parts(v):
        nums = re.findall(r"\d+", str(v or "").split("+")[0].split("-")[0])
        return tuple(int(n) for n in nums) if nums else None
    a, h = parts(available), parts(have)
    if a is None or h is None:
        return None
    return available if a > h else False


# Repeated refusals (G818): counted per clone, per gate and per rule; feedback.py `refusal` reports a due one.
REPEAT, ROUTINE_REPEAT, WINDOW = 3, 10, 24 * 3600
# A gate's routine request its own hint settles (today's note, a review it names, a cohesion review, in the kit's
# words or a host checker's `[size-review]`/`[cohesion-review]` tag; the chain gate's AGENTS.md it names, G388)
# reports from the 10th in a day: past one forgotten step, where a kit tool may be making it come back (#252). A hard
# maximum is no routine request.
# normalize_reason treats the slash in "at/above split-review" as a path separator.
ROUTINE = re.compile(r"^knowledge: .*(update today's daily evidence|review <path> in today's evidence"
                     r"|today's daily log is written but not staged: git add )"
                     r"|^quality: .+ — <path> split-review\b"
                     r"|^quality: <path> — (at split review|cohesion review is stale)"
                     r"|\[(size|cohesion)-review\]|cohesion review"
                     r"|^(forgotten <path>:|broken (down|up|chain):|<path> chain broken —"
                     r"|fix: (create |add to |in <path> ## Chain add|set `- Up|<path> is also missing|## Chain|- (Up|Down):))")
HARD = re.compile(r"hard maximum|size-hard")


def normalize_reason(text):
    """A refusal reason as a category: paths and numbers out, so the same rule groups across clones."""
    text = re.sub(r"\S*[/\\]\S*|\S+\.[A-Za-z0-9]{1,5}\b", "<path>", text)
    text = re.sub(r"\d+", "N", text)
    return re.sub(r"\s+", " ", text).strip()[:2000] or "no reason given"


def cause(*parts):
    """A stable fingerprint of what PARTS name (skill, gate, rule; or skill and a cited file:line)."""
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()[:16]


def count(root, skill, gate, rule):
    """Count one refusal: (due, occurrences). Due on the REPEAT-th (a ROUTINE rule's ROUTINE_REPEAT-th) within 24
    hours, then not again for 24 hours."""
    key = "\n".join((skill, gate, rule))
    p = state_dir(root) / "refusals.json"
    try:
        data = json.loads(p.read_text()) if p.exists() else {}
    except ValueError:
        data = {}
    now = time.time()
    entry = data.get(key) or {"seen": [], "sent": None}
    since = max(now - WINDOW, entry["sent"] or 0)
    entry["seen"] = [t for t in entry["seen"] if t > since] + [now]
    need = ROUTINE_REPEAT if ROUTINE.search(rule) and not HARD.search(rule) else REPEAT
    due = len(entry["seen"]) >= need and (entry["sent"] is None or now - entry["sent"] >= WINDOW)
    if due:
        entry["sent"] = now
    data = {k: v for k, v in data.items() if v["seen"] and v["seen"][-1] > now - 2 * WINDOW}
    data[key] = entry
    p.write_text(json.dumps(data) + "\n")
    return due, len(entry["seen"])
