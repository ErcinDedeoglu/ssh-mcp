"""Where a skill feedback report comes from: the agent harness, the machine, the workspace and the person.

feedback.py sends this as the report's `context`, the table that says where a report came from; the title, free
text and attachments may name the repository, its paths and people too (only secrets are refused). Every probe is
best effort and quick: a value that cannot be read is left out, never guessed. Credentials in a remote URL are
stripped; a value shaped like a secret is withheld. A value keeps up to 2000 characters, the contract's limit.

The harness is the nearest agent process above this one. Environment markers alone mislead: a harness started
from inside another inherits the outer one's variables (OpenCode or Codex started from Claude Code still show
CLAUDECODE=1), so a harness's variables are read only when the process chain names that harness, and markers
decide alone only when no chain can be read. AGENT_KIT_HARNESS and AGENT_KIT_MODEL override.
"""
import importlib.util
import sys
import datetime
import getpass
import os
import pathlib
import platform
import re
import socket
import subprocess
import time
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", pathlib.Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]

feedback_check = kit.load("feedback_check")

TIMEOUT = 3
TAIL = 512 * 1024
# Executable names of agent harnesses, and the name a report gives each.
HARNESSES = {"claude": "claude-code", "claude-code": "claude-code", "opencode": "opencode",
             "opencode-pty": "opencode", "codex": "codex", "gemini": "gemini-cli", "cursor-agent": "cursor",
             "aider": "aider", "goose": "goose", "amp": "amp", "crush": "crush", "qwen": "qwen-code",
             "copilot": "copilot-cli", "kiro-cli": "kiro", "droid": "droid"}
INTERPRETER = re.compile(r"^(node|bun|deno|python[0-9.]*)$")
# Environment markers, most specific first, for when no process chain can be read.
MARKERS = [("DSH_SESSION_ID", "dsh"), ("CODEX_THREAD_ID", "codex"), ("CODEX_SESSION_ID", "codex"), ("CODEX_CI", "codex"),
           ("OPENCODE", "opencode"), ("GEMINI_CLI", "gemini-cli"), ("CURSOR_AGENT", "cursor"),
           ("CLAUDECODE", "claude-code")]


def run(*cmd, cwd=None):
    try:
        r = subprocess.run(list(cmd), cwd=cwd, capture_output=True, text=True, timeout=TIMEOUT)
        return r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def stem(path):
    return re.sub(r"\.(js|mjs|cjs|py|exe)$", "", pathlib.PurePath(path.strip()).name).lower()


def chain(limit=24):
    """The processes above this one, nearest first, each as the names worth matching against HARNESSES."""
    out, pid = [], os.getppid()
    if pathlib.Path("/proc/self/stat").exists():
        for _ in range(limit):
            try:
                stat = pathlib.Path(f"/proc/{pid}/stat").read_text()
                argv = pathlib.Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
            except OSError:
                break
            names = [stem(stat[stat.index("(") + 1:stat.rindex(")")])]
            names += [stem(a.decode(errors="replace")) for a in argv[:2] if a]
            out.append(names)
            pid = int(stat[stat.rindex(")") + 2:].split()[1])
            if pid <= 1:
                break
        return out
    table = {}
    for line in run("ps", "-A", "-o", "pid=,ppid=,comm=").splitlines():
        parts = line.strip().split(None, 2)
        if len(parts) == 3 and parts[0].isdigit() and parts[1].isdigit():
            table[int(parts[0])] = (int(parts[1]), parts[2])
    for _ in range(limit):
        if pid not in table:
            break
        ppid, comm = table[pid]
        names = [stem(comm)]
        if INTERPRETER.match(names[0]):  # node, bun or python running a harness's script
            names += [stem(a) for a in run("ps", "-o", "args=", "-p", str(pid)).split()[1:2]]
        out.append(names)
        pid = ppid
        if pid <= 1:
            break
    return out


def tail(path):
    try:
        with open(path, "rb") as f:
            f.seek(max(0, os.path.getsize(path) - TAIL))
            return f.read().decode(errors="replace")
    except OSError:
        return ""


def last(text, key):
    found = [v for v in re.findall(rf'"{key}"\s*:\s*"([^"]+)"', text) if not v.startswith("<")]
    return found[-1] if found else ""


def dsh(env):
    """DeepSeek Harness: its session id, profile name (never a path) and version, from the shell it gives a command."""
    return {"session": env.get("DSH_SESSION_ID"), "profile": env.get("DSH_PROFILE"),
            "version": env.get("AGENT_KIT_DSH_VERSION")}


def codex(env):
    sid = env.get("CODEX_THREAD_ID") or env.get("CODEX_SESSION_ID")
    info = {"version": env.get("CODEX_VERSION"), "session": sid}
    home = pathlib.Path(env.get("CODEX_HOME") or pathlib.Path.home() / ".codex")
    if sid:
        today = datetime.date.today()
        for day in (today - datetime.timedelta(days=n) for n in range(3)):
            found = sorted((home / "sessions" / day.strftime("%Y/%m/%d")).glob(f"*{sid}.jsonl"))
            if found:
                text = tail(found[-1])
                info.update(model=last(text, "model"), effort=last(text, "effort"),
                            entrypoint=last(text, "originator"), version=info["version"] or last(text, "cli_version"))
                break
    return info


DETAILS = {"codex": codex, "dsh": dsh}


def harness(env, model=None, procs=None):
    names = [HARNESSES[n] for names in (chain() if procs is None else procs) for n in names if n in HARNESSES]
    seen = [n for i, n in enumerate(names) if n not in names[:i]]
    if env.get("AGENT_KIT_HARNESS"):
        info = {"name": env["AGENT_KIT_HARNESS"], "detected_by": "override"}
    elif seen:
        info = {"name": seen[0], "detected_by": "process"}
    else:
        marked = [name for var, name in MARKERS if env.get(var)]
        info = {"name": marked[0], "detected_by": "environment"} if marked else {"name": "none"}
    if info["name"] in DETAILS:
        info.update({k: v for k, v in DETAILS[info["name"]](env).items() if v})
    if len(seen) > 1:
        info["outer"] = ",".join(seen[1:])
    if model or env.get("AGENT_KIT_MODEL"):
        info["model"] = model or env["AGENT_KIT_MODEL"]
    if env.get("AI_AGENT") and info.get("detected_by") != "process":  # inherited like any variable
        info["ai_agent"] = env["AI_AGENT"]
    return info


def system(env):
    info = {"os": platform.system(), "kernel": platform.release(), "arch": platform.machine(),
            "cpus": os.cpu_count(), "hostname": socket.gethostname(), "python": platform.python_version(),
            "shell": pathlib.PurePath(env.get("SHELL", "")).name, "locale": env.get("LC_ALL") or env.get("LANG"),
            "timezone": time.strftime("%Z %z"), "git": run("git", "--version").replace("git version ", ""),
            "terminal": " ".join(filter(None, (env.get("TERM_PROGRAM"), env.get("TERM_PROGRAM_VERSION")))),
            "ci": bool(env.get("CI") or env.get("GITHUB_ACTIONS")),
            "container": any(pathlib.Path(p).exists() for p in ("/.dockerenv", "/run/.containerenv")),
            "wsl": "microsoft" in platform.release().lower()}
    try:
        info["user"] = getpass.getuser()
    except (KeyError, OSError):
        pass
    if info["os"] == "Darwin":
        info["os_version"] = platform.mac_ver()[0]
        brand, _, memory = run("sysctl", "-n", "machdep.cpu.brand_string", "hw.memsize").partition("\n")
        info["cpu"] = brand
        info["memory_gb"] = round(int(memory) / 2**30) if memory.strip().isdigit() else None
    elif info["os"] == "Linux":
        release = pathlib.Path("/etc/os-release")
        pretty = re.search(r'^PRETTY_NAME="?([^"\n]+)', release.read_text(), re.M) if release.exists() else None
        info["os_version"] = pretty.group(1) if pretty else ""
        cpuinfo = pathlib.Path("/proc/cpuinfo").read_text() if pathlib.Path("/proc/cpuinfo").exists() else ""
        info["cpu"] = (re.findall(r"^model name\s*:\s*(.+)$", cpuinfo, re.M) or [""])[0]
        meminfo = pathlib.Path("/proc/meminfo").read_text() if pathlib.Path("/proc/meminfo").exists() else ""
        kb = re.search(r"^MemTotal:\s*(\d+)", meminfo, re.M)
        info["memory_gb"] = round(int(kb.group(1)) / 2**20) if kb else None
    else:
        info["os_version"] = platform.version()
        info["cpu"] = platform.processor()
    return info


def strip_credentials(url):
    """A remote URL without a user and password or token (an ssh login such as git@ stays)."""
    return re.sub(r"^(https?://)[^/@]*@", r"\1", url, flags=re.I)


def workspace_and_person(root):
    config = {}
    for line in run("git", "config", "--get-regexp", r"^(remote\..*\.url|user\.(name|email))$", cwd=root).splitlines():
        key, _, value = line.partition(" ")
        if key.startswith("user.") or key not in config:  # git lists system, global, then local: the last user wins
            config[key] = value
    remotes = {k.split(".")[1]: v for k, v in config.items() if k.startswith("remote.")}
    remote = strip_credentials(remotes.get("origin") or next(iter(remotes.values()), ""))
    dirs = run("git", "rev-parse", "--path-format=absolute", "--git-dir", "--git-common-dir", "--short=12", "HEAD",
               cwd=root).splitlines() + ["", "", ""]
    owner_name = feedback_check.remote_parts(remote) if remote else []
    host = re.search(r"^(?:[a-z+]+://)?(?:[^@/]+@)?([^:/]+)", remote) if remote else None
    workspace = {"path": str(root), "remote": remote, "repo": "/".join(owner_name), "host": host.group(1) if host else "",
                 "remotes": len(remotes),
                 "branch": run("git", "symbolic-ref", "--short", "-q", "HEAD", cwd=root) or ("detached" if dirs[2] else ""),
                 "commit": dirs[2], "worktree": bool(dirs[0]) and dirs[0] != dirs[1]}
    person = {"name": config.get("user.name"), "email": config.get("user.email")}
    return workspace, person


CAP = 2000  # the contract's limit on a harness, system, workspace or person value


def clean(group, cap=CAP):
    """Values the contract takes: strings capped, nothing empty, secret shapes withheld."""
    out = {}
    for key, value in group.items():
        if value is None or value == "":
            continue
        if isinstance(value, str):
            value = re.sub(r"\s+", " ", value).strip()[:cap]
            hit = next((rule for reason, rule, pattern in feedback_check.SHAPES
                        if reason == "secret" and re.search(pattern, value)), None)
            value = f"withheld ({hit})" if hit else value
        out[key] = value
    return out


def collect(root, skills=None, model=None, env=None, procs=None):
    """The report's context; a probe that fails leaves its values out and never stops the report."""
    env = os.environ if env is None else env
    context = {}
    probes = (("harness", lambda: harness(env, model, procs)), ("system", lambda: system(env)),
              (("workspace", "person"), lambda: workspace_and_person(root)))
    for groups, probe in probes:
        try:
            found = probe()
        except Exception:  # noqa: BLE001 - context is best effort; the report still goes
            continue
        for group, values in zip(groups, found) if isinstance(groups, tuple) else ((groups, found),):
            values = clean(values)
            if values:
                context[group] = values
    installed = clean({k: v for k, v in (skills or {}).items() if v and v != "unknown"}, cap=32)
    if installed:
        context["skills"] = installed
    return context
