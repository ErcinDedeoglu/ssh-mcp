"""Per-repository fleet telemetry: local records of kit and Foundry events, and the compact blocks a feedback report carries.

State lives in `<git-common-dir>/agent-kit/fleet/telemetry.json` (outside every working tree, shared by worktrees of the
clone); outside git it is `tooling/agent-kit/.fleet/`, which ignores itself. Records are numbers, names and fixed codes
only: never message text, prompts or tool arguments. Reports read these blocks through `dsh_fleet.py`.

  fleet_store.py record KIND [--root R] [--key value ...]   one event; JSON on stdin also accepted
  fleet_store.py show [--root R]                            the stored record as JSON
"""
import fcntl
from contextlib import contextmanager
import importlib.util
import json
import os
from pathlib import Path
import socket
import sys
import time

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
_SPEC = importlib.util.spec_from_file_location("agent_kit_kit_import", HERE / "kit_import.py")
kit = sys.modules.setdefault(_SPEC.name, importlib.util.module_from_spec(_SPEC))
_SPEC.loader.exec_module(kit)

LIMIT = 60
DEFAULT = {"harness_version": "", "host_pid": 0, "host_node": "", "tool_errors": {}, "format_errors": [], "gates": [],
           "phases": [], "reloads": 0, "restarts": 0, "interrupted_jobs": [], "enrollment": {"created": 0,
           "migrated": 0, "revoked": 0}, "memory_lines": {}, "corrections": 0, "reverts": 0, "revert_events": [],
           "timings": {}, "landed": [], "last_job": "", "last_reload": {}}


def _git(root, *args):
    import subprocess
    try:
        r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, timeout=10,
                           env={k: v for k, v in os.environ.items() if not k.startswith("GIT_")})
    except OSError:
        return ""
    return r.stdout.strip() if r.returncode == 0 else ""


def state_dir(base):
    """The clone's fleet directory, from a checkout root or a steps directory inside the git common dir."""
    p = Path(base)
    if p.name == "steps" and p.parent.name == "agent-kit":
        common = p.parents[1]
        d = Path(common) / "agent-kit" / "fleet"
    else:
        common = _git(p, "rev-parse", "--path-format=absolute", "--git-common-dir")
        if common:
            d = Path(common) / "agent-kit" / "fleet"
        else:
            d = p / "tooling" / "agent-kit" / ".fleet"
            d.mkdir(parents=True, exist_ok=True)
            if not (d / ".gitignore").exists():
                (d / ".gitignore").write_text("*\n", encoding="utf-8")
    d.mkdir(parents=True, exist_ok=True)
    return d


def path(base):
    return state_dir(base) / "telemetry.json"


@contextmanager
def _locked(base):
    d = state_dir(base)
    with (d / "fleet.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield d


def load(base):
    try:
        data = json.loads(path(base).read_text())
    except (OSError, ValueError):
        data = {}
    out = json.loads(json.dumps(DEFAULT))
    if isinstance(data, dict):
        for k, v in data.items():
            if k in out and isinstance(v, type(out[k])) or k in ("timings",):
                out[k] = v
    return out


def save(base, data):
    p = path(base)
    tmp = p.with_name(f".{p.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, sort_keys=True) + "\n")
    os.replace(tmp, p)


def _cap(rows, n=LIMIT):
    return rows[-n:]


def apply_event(data, kind, event):
    """Apply one event to DATA (in place); returns DATA."""
    event = event or {}
    if kind == "harness":
        if event.get("version"):
            data["harness_version"] = str(event["version"])[:64]
    elif kind == "host":
        data["host_pid"] = int(event.get("pid") or 0)
        data["host_node"] = str(event.get("node") or "")[:80]
    elif kind == "tool_error":
        tool = str(event.get("tool") or "unknown")[:60]
        typ = str(event.get("type") or "error")[:60]
        data["tool_errors"].setdefault(tool, {})
        data["tool_errors"][tool][typ] = int(data["tool_errors"][tool].get(typ, 0)) + 1
    elif kind == "format_error":
        step = event.get("step")
        entry = next((e for e in data["format_errors"] if step and e.get("step") == step), None)
        row = {"step": step, "model": event.get("model"), "provider": event.get("provider"),
               "effort": event.get("effort"), "code": event.get("code") or "format/other",
               "fixed": event.get("fixed")}
        if entry is not None:
            entry["attempts"] = int(entry.get("attempts", 1)) + 1
            if event.get("code"):
                entry["code"] = event["code"]
            if event.get("fixed") is not None:
                entry["fixed"] = bool(event["fixed"])
        else:
            row["attempts"] = 1
            data["format_errors"] = _cap(data["format_errors"] + [row], 100)
    elif kind == "gate":
        data["gates"] = _cap(data["gates"] + [{
            "gate": str(event.get("gate") or "gate")[:80], "duration_ms": int(event.get("duration_ms") or 0),
            "outcome": "pass" if event.get("outcome") == "pass" else "refuse",
            "code": str(event.get("code") or "other")[:40], "commit": str(event.get("commit") or "")[:40]}], 80)
    elif kind == "phase":
        data["phases"] = _cap(data["phases"] + [{
            "phase": str(event.get("phase") or "phase")[:40], "duration_ms": int(event.get("duration_ms") or 0),
            "outcome": str(event.get("outcome") or "pass")[:40], "job": str(event.get("job") or "")[:32],
            "code": str(event.get("code") or "")[:40]}], 80)
    elif kind == "reload":
        pid = event.get("pid") or os.getppid()
        node = event.get("node") or socket.gethostname()
        now = float(event.get("time") or time.time())
        last = data.get("last_reload") or {}
        if not (last.get("pid") == pid and last.get("node") == node and 0 <= now - float(last.get("time") or 0) <= 5):
            data["reloads"] = int(data.get("reloads", 0)) + 1
            data["last_reload"] = {"pid": pid, "node": node, "time": now}
        if event.get("job") and event["job"] not in data["interrupted_jobs"]:
            data["interrupted_jobs"] = _cap(data["interrupted_jobs"] + [event["job"]], 50)
    elif kind == "restart":
        data["restarts"] = int(data.get("restarts", 0)) + 1
    elif kind == "interrupted":
        job = event.get("job")
        if job and job not in data["interrupted_jobs"]:
            data["interrupted_jobs"] = _cap(data["interrupted_jobs"] + [job], 50)
    elif kind == "enrollment":
        name = event.get("kind") or event.get("event")
        if name in ("created", "migrated", "revoked"):
            data["enrollment"][name] = int(data["enrollment"].get(name, 0)) + 1
    elif kind == "memory":
        role = str(event.get("role") or "unknown")[:40]
        data["memory_lines"][role] = int(event.get("lines") or 0)
    elif kind == "miner":
        if event.get("corrections") is not None:
            data["corrections"] = int(event["corrections"])
    elif kind == "revert":
        data["reverts"] = int(data.get("reverts", 0)) + 1
        data["revert_events"] = _cap(data["revert_events"] + [{
            "job": event.get("job"), "original_job": event.get("original_job"),
            "tip": event.get("tip"), "revert_commit": event.get("revert_commit")}], 50)
    elif kind == "timing":
        job = str(event.get("job") or "none")[:32]
        data.setdefault("timings", {})[job] = int(event.get("command_to_notice_ms") or 0)
        if len(data["timings"]) > LIMIT:
            for key in list(data["timings"])[:-LIMIT]:
                del data["timings"][key]
        if job != "none":
            data["last_job"] = job
    elif kind == "landed":
        entry = {k: event.get(k) for k in ("job", "tip", "base", "actions")}
        data["landed"] = _cap([e for e in data["landed"] if not (e.get("job") == entry["job"] and e.get("tip") == entry["tip"])]
                              + [entry], 40)
        data["landed"][-1]["reverted"] = False
    elif kind == "reverted":
        tip = event.get("tip")
        for e in data["landed"]:
            if e.get("tip") == tip:
                e["reverted"] = True
    return data


def record(base, kind, event=None, **kw):
    payload = dict(event or {}, **kw)
    with _locked(base):
        data = load(base)
        apply_event(data, kind, payload)
        if kind == "timing":
            data["last_job"] = str(payload.get("job") or data.get("last_job") or "")
        save(base, data)
    return data


def refusal_code(rule, text, message=""):
    """Fixed code for a refused hand-back (format/*): never the model's text."""
    blob = f"{text or ''} {message or ''}".lower()
    if "tool call as text" in blob or "<invoke" in blob or "<function_calls" in blob or "<tool_call" in blob:
        return "format/tool-call-as-text"
    if "json" in blob or "verdict" in blob and "json" in text.lower():
        return "format/invalid-json"
    if "no final message" in blob or "step s-" in blob or "marker" in blob:
        return "format/missing-step-marker"
    if "verdict" in blob:
        return "format/refused-verdict"
    return "format/other"


def _cli(argv):
    root = Path.cwd()
    args = list(argv)
    if "--root" in args:
        i = args.index("--root")
        root = Path(args[i + 1])
        del args[i:i + 2]
    if not args:
        return 2
    cmd = args.pop(0)
    if cmd == "show":
        print(json.dumps(load(root), indent=1, sort_keys=True))
        return 0
    if cmd != "record" or not args:
        return 2
    kind = args.pop(0)
    data = {}
    if not sys.stdin.isatty():
        try:
            raw = sys.stdin.read().strip()
            if raw:
                data = json.loads(raw)
        except ValueError:
            return 2
    while args:
        key = args.pop(0).lstrip("-")
        if "=" in key:
            key, _, value = key.partition("=")
        elif args:
            value = args.pop(0)
        else:
            value = ""
        if key in ("ms", "duration_ms"):
            data["duration_ms"] = int(float(value))
        elif key in ("lines", "corrections", "count"):
            data[key if key != "count" else "corrections"] = int(value)
        else:
            data[key.replace("-", "_")] = value
    record(root, kind, data)
    return 0


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
