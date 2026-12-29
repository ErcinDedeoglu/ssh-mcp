"""The facts a feedback report carries about this repository's kit, read from its records (no free text).

Every report gets the kit's settings (kit_settings): the version, parallel mode, the OpenCode plugin, the repository's
own commit gates, rule guards and automatic upgrades, so a challenge says what it ran under without prose. A kit
install or upgrade adds its shape (kit_facts) and, for an upgrade, how it went (upgrade_facts). A workspace under a
temporary folder with no remote, or only remotes that are folders on this machine, is a scratch install (scratch):
its reports say so, and the skills maintainers keep them apart from real ones. A repeated refusal adds the facts that
classify it (refusal_facts, G818): whose gate refused, the commit in progress and its staged paths (names only, capped,
a secret-shaped name withheld), the gate's recent outcomes in this clone and a stable `cause`.
"""

import importlib.util
import sys
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import tempfile
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]

git, known_version, cause, WINDOW = kit.names("feedback_state", "git known_version cause WINDOW")


def kit_settings(root):
    root = Path(root)
    gates = root / ".githooks" / "gates.d"
    facts = {"kit_version": known_version(root, "agent-kit"),
             "own_gates": len([g for g in gates.iterdir() if g.suffix in (".sh", ".py")]) if gates.is_dir() else 0,
             "auto_upgrade": True}
    try:  # where it is off, and the note the switch carries (who decided, why, since when)
        off = kit.load("upgrade_policy").off_why(root)
    except (ImportError, OSError):
        off = None
    if off:
        facts["auto_upgrade"] = False
        facts["auto_upgrade_off"] = "; ".join(f"{k}: {v}" for k, v in off.items())[:2000]
    try:
        facts["rule_guards"] = len(json.loads((root / ".agents" / "rule-guards.json").read_text()).get("guards", []))
    except (OSError, ValueError, AttributeError):
        pass
    if scratch(root):
        facts["scratch"] = True
    return facts


def kit_facts(root, previous=None):
    """A kit install's or upgrade's shape."""
    facts = kit_settings(root)
    facts["agents_files"] = len([f for f in git(root, "ls-files", "--cached", "--others", "--exclude-standard",
                                                "AGENTS.md", "*/AGENTS.md").splitlines() if f])
    facts["submodules"] = len(git(root, "config", "-f", ".gitmodules", "--get-regexp", r"\.path$").splitlines())
    if previous:
        facts["previous_version"] = previous
    return facts


def upgrade_facts(kept=None, seconds=None):
    """How an upgrade went: by hand or by the automatic upgrader's session, the local patches init kept, its time."""
    facts = {"how": "automatic" if kit.load("nested_steps").in_upgrade() else "by-hand"}
    if kept is not None:
        facts["kept_local_patches"] = kept
    if seconds is not None:
        facts["init_seconds"] = seconds
    return facts


def local_remote(url):
    """A remote that is a folder on this machine (a path or file:// URL), not a host."""
    if url.startswith("file://"):
        return True
    return not re.match(r"^[A-Za-z][A-Za-z0-9+.-]*://", url) and ":" not in url.split("/", 1)[0]


def scratch(root):
    """A workspace under a temporary folder with no remote, or only remotes that are folders on this machine (a test's
    bare origin): a trial, not a repository anyone works in."""
    urls = [line.partition(" ")[2] for line in git(root, "config", "--get-regexp", r"^remote\..*\.url$").splitlines()]
    if not all(local_remote(url) for url in urls):
        return False
    here = os.path.realpath(root)
    temps = {os.path.realpath(p) for p in (tempfile.gettempdir(), "/tmp", "/var/tmp", "/private/tmp", "/var/folders")}
    return any(here == t or here.startswith(t + os.sep) for t in temps)


# Match whole diagnostics, not evidence words in a broken link or another gate message.
DAY = r"[0-9]{4}-[0-9]{2}-[0-9]{2}"
STREAM = r"[a-z0-9]+(?:-[a-z0-9]+)*"
FIELD = r"(?:(?!: )[^<>])+"  # a module or log path may contain spaces, but never consume the diagnostic separator
DAILY_REQUEST = re.compile(
    rf"fail: knowledge: {FIELD}: update today's daily evidence: ({FIELD}/daily/{DAY})\.md or \1/<stream>\.md")
STALE_CONTEXT = re.compile(
    rf"fail: knowledge: {FIELD}/daily/{DAY}(?:/{STREAM})?\.md: context does not match current parent checkout/child snapshot"
    r"(?:; detached checkout: leave inherited evidence with its owner or append a separate current context)?")
MODULE_REVIEW = re.compile(rf"fail: knowledge: (?!repository: |project {STREAM}: ){FIELD}: "
                           r"review (?:LESSONS|DECISIONS)\.md in today's evidence")
MISSING_REVIEW = re.compile(r"fail: knowledge: repository: review (?:MEMORY|LESSONS|DECISIONS)\.md "
                            r"in today's evidence or update the record")
REVIEW_HINT = re.compile(
    r"fail: knowledge: repository: clear it: python3 tooling/agent-kit/daily\.py note --stream "
    rf'{STREAM} --reviewed --stage --note "<what changed>" \(it declares each '
    r"record you changed updated and the rest reviewed, and stages the log it writes; edit any "
    r"that should change first\)")
MISSING_CONTEXT = re.compile(rf"fail: knowledge: (memory/daily/{DAY})\.md: "
                             r"missing/malformed checkout context; run knowledge_context\.py")


def absent_daily_context(root, line, fails):
    """The gate checks the dated fallback even when no log exists. A malformed log gives the same error."""
    match = MISSING_CONTEXT.fullmatch(line)
    if not match:
        return False
    stem = match[1]
    if f"fail: knowledge: repository: update today's daily evidence: {stem}.md or {stem}/<stream>.md" not in fails:
        return False
    path = Path(root)
    try:
        for part in (stem + ".md").split("/"):
            path /= part
            if stat.S_ISLNK(path.lstat().st_mode):  # never infer absence through a symlink
                return False
    except FileNotFoundError:
        return True
    except OSError:
        pass  # inaccessible is not absent
    return False


def check_after_init(root, timeout=120):
    """check.sh's verdict right after init wrote the kit, writing nothing: passed; needs-evidence when it lacks only
    today's daily evidence (an upgrade's commit records it); `failed: N gates: <gates>` naming the gates that failed
    otherwise, how many and as many as fit (short()); timeout; missing."""
    check = Path(root) / "tooling" / "agent-kit" / "check.sh"
    if not check.is_file():
        return "missing"
    try:
        r = subprocess.run(["bash", str(check), "--no-write"], cwd=str(root), capture_output=True, timeout=timeout,
                           stdin=subprocess.DEVNULL, env=dict(os.environ, AGENT_KIT_NO_WRITE="1"))
    except subprocess.TimeoutExpired:
        return "timeout"
    except OSError:
        return "missing"
    if r.returncode == 0:
        return "passed"
    fails = {line for line in (r.stdout + r.stderr).decode("utf-8", "replace").splitlines() if line.startswith("fail: ")}
    reviews = {line for line in fails if MISSING_REVIEW.fullmatch(line)}
    gates = sorted({line.split(":")[1].strip() for line in fails - reviews
                    if not (reviews and REVIEW_HINT.fullmatch(line))
                    and not DAILY_REQUEST.fullmatch(line)
                    and not MODULE_REVIEW.fullmatch(line)
                    and not STALE_CONTEXT.fullmatch(line)
                    and not absent_daily_context(root, line, fails)})
    if not gates:
        return "needs-evidence" if fails else "failed"
    return short(f"failed: {len(gates)} gate{'s' if len(gates) != 1 else ''}: " + ", ".join(gates))


FACT_MAX = 2000  # the contract's limit on one fact value


def short(value, limit=FACT_MAX):
    """VALUE within LIMIT characters: a longer text is cut after its last whole word and ends with `...`, so a fact
    built from free text (a verdict, a gate, a caller's --fact) never gets its whole report refused."""
    if not isinstance(value, str) or len(value) <= limit:
        return value
    cut = value[:limit - 3]
    if value[limit - 3] != " " and " " in cut:
        cut = cut.rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:") + "..."


# A repeated refusal's classifying facts (G818): whose gate, the commit and its staged paths, the gate's history.
STAGED_MAX, HISTORY_MAX = 20, 12
KIT_GATES = ("agents-chain.py", "knowledge-check.py", "check.sh")
HOST_CHECKERS = (".githooks/check-quality.sh", ".githooks/check-owned-quality.sh")


def owner(gate):
    """Whose gate refused: kit, repository (.githooks/gates.d/), host-checker (a checker the quality phase generated
    for this repository), plugin (the DSH plugin's guard) or other."""
    if gate.startswith(".githooks/gates.d/"):
        return "repository"
    if gate in HOST_CHECKERS:
        return "host-checker"
    if gate.startswith("tooling/agent-kit/") or gate in KIT_GATES:
        return "kit"
    if gate.startswith("plugin"):
        return "plugin"
    return "other"


def withheld(name):
    hit = next((rule for _, rule, pattern in kit.load("feedback_check").SHAPES if re.search(pattern, name)), None)
    return f"<withheld: {hit}>" if hit else name


def staged(root, env):
    """The paths the commit in progress stages (the hook's own index), or None outside a commit."""
    if not env.get("GIT_INDEX_FILE"):
        return None
    names = git(root, "diff", "--cached", "--name-only", "--no-renames", "HEAD").splitlines() or \
        git(root, "diff", "--cached", "--name-only").splitlines()
    return [withheld(n) for n in names if n]


def history(root, gate):
    """This gate's recent outcomes in this clone, oldest first (`pass refuse refuse`), from the dispatcher's fleet
    record; None where there is none."""
    try:
        rows = kit.load("fleet_store").load(root).get("gates", [])
    except (ImportError, OSError, ValueError):
        return None
    outcomes = [r.get("outcome") for r in rows if isinstance(r, dict) and r.get("gate") == gate]
    return " ".join(str(o) for o in outcomes[-HISTORY_MAX:]) or None


def refusal_facts(root, skill, gate, rule, occurrences, env=None):
    """What a repeated-refusal report states beside the gate's own words."""
    env = os.environ if env is None else env
    out = {"gate": gate, "gate_owner": owner(gate), "occurrences": occurrences, "window_hours": WINDOW // 3600,
           "cause": cause(skill, gate, rule)}
    paths = staged(root, env)
    if paths is not None:
        out["git_operation"] = "commit"
        out["hook_phase"] = env.get("AGENT_KIT_HOOK_PHASE") or "commit"
        out["staged_count"] = len(paths)
        if paths:
            out["staged_paths"] = "\n".join(paths[:STAGED_MAX]) + ("\n..." if len(paths) > STAGED_MAX else "")
    seen = history(root, gate)
    if seen:
        out["gate_history"] = seen
    return out
