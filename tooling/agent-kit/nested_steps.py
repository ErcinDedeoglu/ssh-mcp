"""Nested steps: the records of the agents a DSH job runs. There is no other way to start one: no headless session, no
fallback.

A job (a foundry run, a skill upgrade) is Python's: its worker decides the order, the gates and the landing. Each
agent it needs is a step it issues here: an agent type, a brief file, who starts it (the job's supervisor type, or a
parent step), the tree it works in, its deadline and token budget, and how its result is checked. The DSH Host that issued
the step binds the agent it starts (dsh_steps.py) and records its result (nested_record.activation_result), checked
by the step's rule, with its result file when it has one. Python reads the result from the step's file, never from a
parent's reply. DENIALS refusals end the step failed: nothing loops.

Store: `<git-common-dir>/agent-kit/steps/`: `<id>.json` (the step), `<id>.brief.md`, `live/<id>` while it is open.
Every worktree of the clone shares it.
"""

import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import time

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]

DENIALS = 3  # hand-backs refused before a step is recorded failed
# The kit's names before agent-kit 1.14.0, when the skill was repo-scaffold: a step, a hook line or a hand-over from a
# kit of then says them for one release (the alias release), and each is read as its new name.
RENAMED = {"repo-scaffold": "agent-kit", "repo-scaffold-upgrader": "kit-upgrader",
           "repo-scaffold-upgrade-worker": "kit-upgrade-worker"}
SUPERVISORS = {"kit-foundry-supervisor": "agent-kit:foundry", "foundry-supervisor": "agent-kit:foundry",
               "kit-upgrader": "agent-kit", "repo-scaffold-upgrader": "agent-kit"}
OPEN = ("issued", "starting", "running", "stopping")
STEP_MARK = re.compile(r"^\s*STEP\s+(s-[0-9a-f]{8})\b[:.]?\s*", re.I)


def renamed(name):
    """NAME as the kit calls it now (RENAMED: an owner, an upgrader or a worker of the kit's old name)."""
    return RENAMED.get(name, name)


def common(root):
    p = subprocess.run(["git", "-C", str(root), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                       capture_output=True, text=True)
    return Path(p.stdout.strip()) if p.returncode == 0 and p.stdout.strip() else None


def store(root):
    c = common(root)
    if c is None:
        raise RuntimeError(f"{root} is not in a git repository")
    d = c / "agent-kit" / "steps"
    (d / "live").mkdir(parents=True, exist_ok=True)
    return d


def _write(path, data):
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{secrets.token_hex(3)}")
    tmp.write_text(json.dumps(data, indent=1))
    os.replace(tmp, path)


def load(d, step_id):
    try:
        return json.loads((Path(d) / f"{step_id}.json").read_text())
    except (OSError, ValueError):
        return None


def save(d, step):
    step["t_saved"] = time.time()
    _write(Path(d) / f"{step['id']}.json", step)
    live = Path(d) / "live" / step["id"]
    if step["status"] in OPEN:
        live.touch()
    else:
        live.unlink(missing_ok=True)
    return step


def update(d, step_id, **kw):
    s = load(d, step_id)
    if s is not None:
        s.update(kw)
        save(d, s)
    return s


def open_steps(d):
    out = []
    for f in sorted((Path(d) / "live").glob("s-*")):
        s = load(d, f.name)
        if s is not None and s.get("status") in OPEN:
            out.append(s)
    return out


def children(d, step_id):
    """Every step whose parent is STEP_ID, open or ended, oldest first."""
    out = []
    for f in Path(d).glob("s-*.json"):
        try:
            s = json.loads(f.read_text())
        except (OSError, ValueError):
            continue
        if s.get("parent") == step_id:
            out.append(s)
    return sorted(out, key=lambda s: s.get("t") or 0)


def issue(root, owner, job, agent_type, brief, *, starter=None, parent=None, model=None, tree=None, allowed=(),
          minutes=60, budget=None, rule="reply", result_file=None, reflect=None, key=None, tools_read_only=False,
          heartbeat=None, runtime='dsh'):
    """Issue one step of JOB (OWNER: the skill whose hooks keep it). STARTER: the supervisor type that starts it;
    PARENT: the step whose agent starts it instead (a child step: its deadline is at most its parent's). BRIEF: the
    text the agent follows (written to the brief file its prompt names). MODEL: an alias, or None. RULE: how `record`
    checks the hand-back (`reply`, `judge`, `ready`). REFLECT: the memory folder the agent writes before it hands
    back (R11). KEY: what the caller looks the step up by later (a replay's case run). HEARTBEAT: a file each of the
    agent's tool calls touches (the job's own liveness, whoever waits on the agent)."""
    if runtime != 'dsh':
        raise ValueError('unsupported step runtime')
    if model is not None:
        raise ValueError('a DSH step takes its route from the Host, never a model alias')
    d = store(root)
    deadline = time.time() + minutes * 60
    if parent:
        p = load(d, parent)
        if p is None or p.get("status") not in OPEN:
            raise ValueError("parent step is not open")  # fixed text: a G792 reason never carries a step id
        if p.get('runtime') != runtime:
            raise ValueError('parent uses a different runtime')
        deadline = min(deadline, p.get("deadline") or deadline)
        tree = tree or p.get("tree")
    sid = "s-" + secrets.token_hex(4)
    bf = d / f"{sid}.brief.md"
    bf.write_text(f"Step {sid} ({agent_type}, {owner} {job}).\n\n{brief.rstrip()}\n\nEnd with your final message: "
                  f"begin it with `STEP {sid}`, then your result.\n")
    step = {"id": sid, "owner": owner, "job": job, "agent_type": agent_type, "brief": str(bf), "model": model,
            "starter": None if parent else starter, "parent": parent, "tree": str(tree) if tree else None,
            "allowed": [str(a) for a in allowed], "deadline": deadline, "budget": budget, "rule": rule,
            "result_file": str(result_file) if result_file else None, "reflect": str(reflect) if reflect else None,
            "key": key, "read_only": tools_read_only, "status": "issued", "t": time.time(), "attempts": 0,
            "agent_id": None, "message": None, "why": None, "transcript": None,
            "heartbeat": str(heartbeat) if heartbeat else None}
    step['runtime'] = runtime
    return save(d, step)


def prompt(step):
    return (f"Step {step['id']}. Your brief: {step['brief']}. Read it first and follow it; your final message begins "
            f"with STEP {step['id']}.")


def stop(root, step_id, why):
    """Ask the agent of an open step to hand back now (a stop, a deadline): its hooks deny every other tool."""
    d = store(root)
    s = load(d, step_id)
    if s is not None and s["status"] in OPEN and s["status"] != "stopping":  # asked already: its first why stands
        if s["status"] == "issued":  # never started: nothing to wait for
            s.update(status="stopped", why=why)
        else:
            s.update(status="stopping", why=why)
        save(d, s)
    return s


def fail(root, step_id, why):
    """`next --failed`: the Agent call that should start the step failed (an agent type not loaded, say)."""
    d = store(root)
    s = load(d, step_id)
    if s is not None and s["status"] in OPEN:
        s.update(status="failed", why=why)
        save(d, s)
    return s


def wait(root, step_id, poll=0.5, until=None, check=None):
    """Block until step STEP_ID is done, failed or stopped. CHECK() runs each poll (a stop request raises there).
    UNTIL: epoch seconds; past it the step's agent is told to hand back (its time is up), and after a grace minute
    the step is recorded failed. Returns the step."""
    d = store(root)
    asked = None
    while True:
        s = load(d, step_id)
        if s is None or s["status"] not in OPEN:
            return s
        if check:
            check()
        limit = min(until or s["deadline"], s["deadline"])
        if time.time() > limit and asked is None:
            stop(root, step_id, "time limit reached")
            asked = time.time()
        if asked and time.time() - asked > 60:
            s = load(d, step_id)
            if s and s["status"] in OPEN:
                s.update(status="failed", why=s.get("why") or "time limit reached")
                save(d, s)
            return s
        time.sleep(poll)


def job_end(root, job):
    """Job JOB ended: each of its steps still open is told to hand back (one never started is stopped)."""
    d = store(root)
    (d / "live" / f"job-{job}").unlink(missing_ok=True)  # an older kit's hold marker
    for s in open_steps(d):
        if s.get("job") == job:
            stop(root, s["id"], "the job ended")


def in_upgrade(cwd=None, env=None):
    """The id of the background upgrade this process runs inside, else None: AGENT_KIT_UPGRADE (the upgrade's own
    Python), else the upgrade whose worker step works in this folder (a nested subagent's commands inherit the
    session's environment, so its tree tells)."""
    env = os.environ if env is None else env
    if env.get("AGENT_KIT_UPGRADE"):
        return env["AGENT_KIT_UPGRADE"]
    here = os.path.realpath(cwd or os.getcwd())
    c = common(here)
    live = c / "agent-kit" / "steps" / "live" if c else None
    if live is None or not live.is_dir():
        return None
    for s in open_steps(live.parent):
        tree = os.path.realpath(s["tree"]) if s.get("tree") else None
        if s["agent_type"].endswith("-upgrade-worker") and tree and (here + "/").startswith(tree.rstrip("/") + "/"):
            return s["job"]
    return None


def result(step):
    """(code, reply, tokens) of a finished step: 0 when it was recorded done; tokens 0 when unknown or a pre-3.7 record."""
    return (0 if step and step.get("status") == "done" else 1,
            (step or {}).get("message") or (step or {}).get("why") or "", int((step or {}).get("tokens") or 0))

def dead_local(row):
    """Whether ROW's Host on this machine is gone (another node or a live/ambiguous PID is never proof of loss)."""
    import socket
    pid = row.get('host_pid')
    if row.get('host_node') != socket.gethostname() or type(pid) is not int or not 1 < pid < 2 ** 31:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        pass
    return False


def recover(root):
    """Close abandoned local DSH steps only (a live or ambiguous PID never counts as lost)."""
    d = store(root)
    closed = []
    for step in open_steps(d):
        if step.get('runtime') != 'dsh' or not dead_local(step):
            continue
        sid = step['id']
        if not re.fullmatch(r's-[0-9a-f]{8}', sid) or load(d, sid) != step:
            raise ValueError('invalid interrupted step identity')
        update(d, sid, status='stopped', why='DSH host exited before settlement', t_end=time.time())
        closed.append(sid)
    return closed
