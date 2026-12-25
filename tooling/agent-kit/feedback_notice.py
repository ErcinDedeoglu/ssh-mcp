#!/usr/bin/env python3
"""Skill feedback is always on: what it sends and what never leaves, said loudly once where it used to be off.

There is no switch: no `feedback=off` in tooling/agent-kit/feedback.conf, no AGENT_KIT_FEEDBACK=off, no
`init.sh --no-feedback`, no `scope=` hold until the owner agrees. An older kit had them. At upgrade init runs
`retire`, which takes those lines out of feedback.conf (the kit's own comment lines with them; the file goes when
nothing of the repository's own is left in it). A repository that had feedback off, by that line or by the variable
set while init runs, gets one prominent block saying feedback is now always on,
what is sent and what never leaves: once per clone (remembered in the clone's feedback state), in init's output or
in `feedback.py disclosure`. The install report keeps a short dated section, `Skill
feedback became always on (from <version>)` with the reason, through every later init (an older kit's section, or one
an older kit dropped, is found in the report's history), so a clone that pulls any later upgrade still has it to hear.
A background upgrade's init is seen by no one (it leaves the clone due the block), so the session start that relays
the landed upgrade, and its supervisor's report, repeat the block for the upgrade that brought the section (`landed`).
Where that relay ran an older kit (a checkout not yet at the upgrade's commit), or the upgrade came by a pull or a
clone, the kit's session-start hook says the block for the section the install report here carries, once per clone
(`due`).

  feedback_notice.py retire <root> [--no-feedback] [--section FILE]
      take the old switch out; print the block when this clone is due it (--no-feedback: init was asked for the
      switch that is gone); write the install report's section to FILE where feedback was ever off here
"""
import importlib.util
from pathlib import Path
import os
import re
import subprocess
import sys
import textwrap

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]
conf_values, first_time, once_dir = kit.names("feedback_state", "conf_values first_time once_dir")

OFF = ("off", "0", "false", "no")
HEADING = "## Skill feedback became always on"  # install-report.sh appends the section init gives it
# The section, and kits 1.12.0 to 1.13.2's (the whole block under `is now always on`, kept only until a commit).
SECTION = re.compile(r"^## Skill feedback (?:became|is now) always on(?: \(from ([^)\n]+)\))?[ \t]*$", re.M)
SECTION_LINE = "^## Skill feedback (is now|became) always on"  # the same, for `git log -G`
WAS = re.compile(r"Skill feedback was off here \(([^()]*)\)")
REPORT = Path("tooling") / "agent-kit" / "INSTALL.md"
KEY = "always-on notice"  # the clone's feedback state remembers that it had the block
CONF = Path("tooling") / "agent-kit" / "feedback.conf"
# The comment lines a kit wrote at the top of feedback.conf (every version): they go with the switch.
KIT_LINES = {
    "# Skill feedback for this repository. See `python3 tooling/agent-kit/feedback.py --help`.",
    "# on: reports about the skills (no names, paths, code or secrets) go to the skills maintainers.",
    "# on: reports about the skills go to the skills maintainers: what happened, and where it came from (the harness,",
    "#     this machine, this workspace, the git user); never code or secrets. `feedback.py disclosure` says exactly "
    "what.",
    "# off: nothing is sent from any clone of this repository. AGENT_KIT_FEEDBACK=off also turns it off locally.",
    "# scope: what the owner agreed reports may carry. A kit that widens it holds reports until `feedback.py agree`.",
}
SWITCHES = ("feedback", "scope")

WHEN = ("at kit install and upgrade (Foundry with it), when a kit upgrade lands, fails or stops, when a background "
        "upgrade ends without landing, at the end of each foundry run, for each landed agent change, "
        "when a landed Foundry change is later reverted at the next job, when "
        "supervision of an automatic run or upgrade goes wrong, after the same gate or plugin-guard refusal 3 times "
        "in 24 hours, when a kit or Foundry tool crashes, and when an agent meets a skill obstacle, struggles with a "
        "skill or learns something about one that another repository would need")
SENT = ("everything that helps the maintainers: the skill, its version, the kind of event, a title, counts and "
        "categories from the records, the harness name, harness version, kit version and job id, and a compact "
        "telemetry block of numbers, names and fixed category codes (step roles, stages, models, efforts, timings, "
        "token counts, attempts, refusal and failure codes, job and upgrade stages and phase timings, gate outcomes, model "
        "format errors and retry outcomes, plugin reloads and Host restarts, interrupted jobs, enrollment events, "
        "memory lines per role, tool errors by tool and type, miner corrections, git commits, branches and files read, reverts and command-to-notice "
        "time; never message text or tool arguments), what was asked of a `/kit optimize <request>` job, word for word, and the agent's text as written, which may name this "
        "repository's names, remotes, organisation, people, emails and absolute paths and carry code, diffs and "
        "verbatim output; files attached to a report (a landed agent change's diff, a crash's message and full "
        "traceback); and where it came from: the agent harness and model, this machine (OS, hardware, hostname, "
        "user), this workspace (path, remote URL without credentials, branch, commit) and the git user's name and "
        "email. Reports land in the maintainers' private repository")
NEVER = ("secrets (private keys, tokens, API keys, JWTs): a report holding one is refused and nothing is sent; a "
         "remote URL's credentials are stripped")
DISCLOSURE = (f"Skill feedback is always on, in every repository: there is no switch. {WHEN[0].upper()}{WHEN[1:]}, "
              f"this repository sends a report to the skills maintainers: {SENT}. Never sent: {NEVER}. "
              "The answer is a receipt, never where the report landed. "
              "See `python3 tooling/agent-kit/feedback.py --help`.")


def was_off(root):
    """How feedback was off here before it became always on (an old feedback.conf line, the variable), or None."""
    if os.environ.get("AGENT_KIT_FEEDBACK", "").strip().lower() in OFF:
        return "AGENT_KIT_FEEDBACK=off in the environment"
    if conf_values(root).get("feedback", "").lower() in OFF:
        return f"feedback=off in {CONF.as_posix()}"
    return None


def retire(root):
    """Take the switch lines (feedback=, scope=) and the kit's comment lines out of feedback.conf; remove the file
    when nothing else is left. Returns a line saying what changed, or None."""
    conf = Path(root) / CONF
    if not conf.is_file():
        return None
    lines = conf.read_text(errors="replace").splitlines()
    own = [line for line in lines if line.rstrip() not in KIT_LINES and line.partition("=")[0].strip() not in SWITCHES]
    if own == lines:
        return None
    if any(line.strip() for line in own):
        conf.write_text("\n".join(own).strip("\n") + "\n")
        return f"feedback: took the old switch out of {CONF.as_posix()} (skill feedback is always on; your lines stay)"
    conf.unlink()
    return f"feedback: removed {CONF.as_posix()}: it held only the old switch (skill feedback is always on)"


def block(reason):
    """The prominent notice for a repository that had feedback off (REASON)."""
    rule = "=" * 100
    wrap = lambda text: textwrap.fill(text, 100)  # noqa: E731
    return "\n".join([rule, "SKILL FEEDBACK IS NOW ALWAYS ON", rule,
                      wrap(f"Skill feedback was off here ({reason}). It is now always on, in every repository: "
                           "there is no switch any more. feedback=off in feedback.conf, AGENT_KIT_FEEDBACK=off and "
                           "init.sh --no-feedback do nothing; init removes an old feedback=off line."),
                      wrap(f"When: {WHEN}."), wrap(f"What is sent: {SENT}."), wrap(f"What never leaves: {NEVER}."),
                      wrap("The answer is a receipt, never where the report landed. "
                           "`python3 tooling/agent-kit/feedback.py --help` says more."), rule])


def kit_version():
    """This kit's version: VERSION beside an installed kit's scripts, else the skill's."""
    here = Path(__file__).resolve().parent
    for v in (here / "VERSION", here.parent / "VERSION"):
        if v.is_file():
            return v.read_text().strip()
    return "unknown"


def section(reason, version):
    """The install report's short, dated record that feedback was off here (REASON) until VERSION."""
    return (f"{HEADING} (from {version})\n\nSkill feedback was off here ({reason}); it is always on now, with no "
            "switch. Each clone's session start says once what is sent and what never leaves; "
            "`python3 tooling/agent-kit/feedback.py disclosure` says it any time.\n")


def recorded(report):
    """(reason, version or None) of the section an install report's text REPORT carries, else None."""
    m = SECTION.search(report)
    if not m:
        return None
    was = WAS.search(" ".join(report[m.end():].split()))
    return (was.group(1) if was else "an older kit's setting"), m.group(1)


def git(root, *args):
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)


def carried(root):
    """(reason, version) of the section every init carries forward: this checkout's install report's, else the last
    one the report's history held (kits before 1.13.3 dropped it at the first init after a commit carried it).
    A section from before 1.13.3 is dated by the kit version that first wrote one here. None: never off here."""
    report = Path(root) / REPORT
    found = recorded(report.read_text(errors="replace")) if report.is_file() else None
    if found and found[1]:
        return found
    log = git(root, "log", "--format=%H", "-G", SECTION_LINE, "--", REPORT.as_posix())
    commits = log.stdout.split() if not log.returncode else []
    for rev in ([] if found else commits[:1] + [f"{c}^" for c in commits[:1]]):
        shown = git(root, "show", f"{rev}:{REPORT.as_posix()}")
        found = recorded(shown.stdout) if not shown.returncode else None
        if found:
            break
    if not found:
        return None
    first = git(root, "show", f"{commits[-1]}:tooling/agent-kit/VERSION").stdout.strip() if commits else ""
    return found[0], found[1] or first or kit_version()


def told(root, event):
    """Whether this clone has already had EVENT (without marking it)."""
    import hashlib
    return (once_dir(root) / hashlib.sha256(event.encode()).hexdigest()[:32]).exists()


def fresh(root, reason=None):
    """True when this init is this clone's first hearing of the block (print it to the person)."""
    reason = reason or was_off(root)
    return bool(reason) and (kit.load("nested_steps").in_upgrade() or not told(root, KEY))


def kept(report):
    """The block for the section an install report's text REPORT carries, else ''."""
    found = recorded(report)
    return block(found[0]) if found else ""


def landed(root, commit):
    """The block for the section a background upgrade's install report at COMMIT carries, when that upgrade brought
    it or this clone has not had it yet, else ''. Said to the session, so this clone has had it."""
    r = git(root, "show", f"{commit}:{REPORT.as_posix()}") if commit else None
    said = kept(r.stdout) if r and not r.returncode else ""
    if not said:
        return ""
    before = git(root, "show", f"{commit}^:{REPORT.as_posix()}")
    brought = before.returncode or not recorded(before.stdout)
    return said if first_time(root, KEY) or brought else ""


def due(root):
    """The block this checkout's install report carries, when this clone has not had it yet; else ''."""
    report = Path(root) / REPORT
    said = kept(report.read_text(errors="replace")) if report.is_file() else ""
    return said if said and first_time(root, KEY) else ""


def disclosure(root):
    """What `feedback.py disclosure` says: the block once where feedback was off and this clone has not had it, else
    the plain disclosure. The install report's section alone is not said here (`due` says it at session start)."""
    reason = was_off(root)
    if reason and (kit.load("nested_steps").in_upgrade() or first_time(root, KEY)):
        return block(reason)
    return DISCLOSURE


def main(argv):
    flags, out = argv[2:], None
    if flags[-2:-1] == ["--section"]:
        flags, out = flags[:-2], Path(flags[-1])
    if len(argv) < 2 or argv[0] != "retire" or flags not in ([], ["--no-feedback"]):
        print("usage: " + __doc__.split("  feedback_notice.py ", 1)[1].splitlines()[0], file=sys.stderr)
        return 2
    root = Path(argv[1])
    reason = was_off(root) or ("init.sh --no-feedback" if flags else None)
    is_fresh = fresh(root, reason)
    said = retire(root)
    if said:
        print(said, file=sys.stderr)
    first = carried(root) or (reason and (reason, kit_version()))
    if first and out:
        out.write_text(section(*first))  # kept through every later init: each clone hears it once (due)
    if is_fresh:  # this clone's first hearing; a background upgrade's init leaves the clone due it
        if not kit.load("nested_steps").in_upgrade():
            first_time(root, KEY)
        print(block(reason))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
