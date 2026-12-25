"""Where an automatic upgrade takes a skill from: a release, never a folder someone is still editing.

A skill folder can be a git clone, even one being edited (a symlinked skills checkout, say). There it counts as a
release only when nothing under the folder is uncommitted and its commit is on a remote branch, i.e. pushed. Then
the upgrade runs from a snapshot of that commit (`git archive` into the job's state), so an edit made while the
session works never reaches it. A folder outside git (a copied or packaged install) is taken as it is.
Automatic upgrades are on unless a person switches them off (G1066): for every clone in a committed file,
tooling/agent-kit/upgrade.conf (`auto-upgrade=off`), which init never writes, or with `git config
agent-kit.auto-upgrade off`. Only a person switches them on or off, and the line names them: `auto-upgrade=off  # by:
<who>; why: <their words>; since: <date>` (switch_note reads both forms; a bare line counts too, and check.sh warns
about it). `auto-upgrade-clear=off` stops only the agent turn that clears the way (auto_clear.py). An off line anywhere still means off.
"""

import io
import os
from pathlib import Path
import re
import shutil
import subprocess
import tarfile

ENV = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
CONF = Path("tooling") / "agent-kit" / "upgrade.conf"
OFF = ("off", "0", "false", "no")
ON = ("on", "1", "true", "yes")


def run(cwd, *args, binary=False):
    try:
        r = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=not binary, timeout=60,
                           env={**ENV, 'GIT_NO_LAZY_FETCH': '1', 'GIT_OPTIONAL_LOCKS': '0'}, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout if r.returncode == 0 else None


def release(skill_dir):
    """(why it is no release, the commit it is). A folder outside git: (None, None), taken as it is."""
    d = Path(skill_dir).resolve()
    if not (run(d, "rev-parse", "--show-toplevel") or "").strip():
        return None, None
    dirty = run(d, "status", "--porcelain", "--untracked-files=all", "--", ".")
    if dirty is None or dirty.strip():
        return f"{d} has uncommitted changes", None
    head = (run(d, "rev-parse", "HEAD") or "").strip()
    if not head or not (run(d, "branch", "-r", "--contains", head) or "").strip():
        return (f"{d} is at commit {head[:12]}, which no remote-tracking branch has. The owner can run "
                f"`git -C {d} fetch` to check for stale refs (not pushed)"), None
    return None, head


def snapshot(skill_dir, commit, dest):
    """The skill folder as COMMIT has it, written under DEST. Returns the snapshot's skill folder, or None."""
    d = Path(skill_dir).resolve()
    top = Path((run(d, "rev-parse", "--show-toplevel") or "").strip())
    rel = d.relative_to(top.resolve()).as_posix() if top.parts else ""
    data = run(top, "archive", "--format=tar", commit, "--", rel or ".", binary=True)
    if not data:
        return None
    shutil.rmtree(dest, ignore_errors=True)
    Path(dest).mkdir(parents=True)
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        try:
            tar.extractall(dest, filter="data")
        except TypeError:  # a Python without extraction filters; the archive is git's own output
            tar.extractall(dest)
    out = Path(dest) / rel if rel else Path(dest)
    return out if out.is_dir() else None


def switch_note(value, says=OFF):
    """VALUE of the switch (`off`, or `on  # by: <who>; why: <reason>; since: <date>`): its note ({} for a bare
    value) when it is one of SAYS, else None. A reason may hold `;` and `#`; only `by:`, `why:` and `since:` start a
    field."""
    value, _, note = str(value).partition("#")
    if value.strip().lower() not in says:
        return None
    fields = re.split(r"(?:^|;)\s*(by|why|since)\s*:", note.strip(), flags=re.I)[1:]
    return {k.lower(): v.strip() for k, v in zip(fields[::2], fields[1::2]) if v.strip()}


def off_note(value):
    """VALUE's note when it says off, else None (switch_note)."""
    return switch_note(value, OFF)


def conf_values(root, name="auto-upgrade"):
    """What each `NAME=` line of tooling/agent-kit/upgrade.conf says, its note included."""
    p = Path(root) / CONF
    rows = (line.partition("=") for line in (p.read_text(errors="replace").splitlines() if p.is_file() else []))
    return [value for key, _, value in rows if key.strip() == name]


def conf_off(root, says=OFF):
    """The committed switch in tooling/agent-kit/upgrade.conf: its note ({} for a bare line) when a line says one of
    SAYS (off, by default), else None."""
    return next((note for value in conf_values(root) if (note := switch_note(value, says)) is not None), None)


def conf_on(root):
    """The committed `auto-upgrade=on` line's note ({} for a bare one), else None."""
    return conf_off(root, ON)


def detached(root):
    """True when the committed tooling/agent-kit/upgrade.conf says `upgrade-supervision=detached` (or off): upgrades
    that ran unsupervised, which no longer exist (G311)."""
    p = Path(root) / CONF
    for line in p.read_text(errors="replace").splitlines() if p.is_file() else []:
        key, _, value = (part.strip() for part in line.partition("#")[0].partition("="))
        if key == "upgrade-supervision" and value.lower() in ("detached",) + OFF:
            return True
    return False


def repo_off(root):
    """The repository's committed switch: `auto-upgrade=off` in tooling/agent-kit/upgrade.conf."""
    return conf_off(root) is not None
