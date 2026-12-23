"""How kit modules load each other: from the kit's own folder, under private names, never through sys.path.

A host script may import one kit module (`tooling/agent-kit/agents_chain_lib.py`, say) and then its own modules. Had
the kit put its folder first on sys.path, a host `lanes.py` would resolve to the kit's `lanes.py`; had it put it last,
a host module of a kit module's name would replace the kit's. So no kit module touches sys.path: each loads a sibling
with `kit.load("<name>")` (or `kit.names("<name>", "a b c")` for some of its names), which runs
`<kit folder>/<name>.py` once per process as `agent_kit_<name>`. A process that already imported that very file under
its plain name (a kit script run directly, a test) gets that module, so one file never becomes two modules; a
module of that plain name from anywhere else is never used. Nothing it loads writes `__pycache__` into the kit.
A module a release adds is loaded with `kit.optional("<name>", **stand_in)`: where a commit left its file out
(#420), the stand-in's names take its place and the module that asks runs as it did before.

Every kit module that needs a sibling first loads this file by its path, with the same four lines:

    _KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
    if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
        _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
    kit = sys.modules[_KIT.name]

A kit tool that crashes reports itself. Loading this file in a program that is an installed kit script
(`<root>/tooling/agent-kit/<tool>.py`, the kit's feedback client beside it) installs `sys.excepthook`: an uncaught
exception still prints its traceback and exits as before, then one more stderr line says it was reported, and a
detached `feedback.py send --kind failure` carries the tool's name, the exception type, the kit's own `file:line`
frames, the exception's message and the full traceback with its absolute paths (any secret shape in them withheld, so
the report still goes), at most once per tool and exception type a day in a clone (`--once`). The report's own
process runs with AGENT_KIT_CRASH_REPORT set and installs nothing, so a crash of the client never reports itself.
"""

import datetime
import importlib.util
import os
from pathlib import Path
import re
import subprocess
import sys
import traceback
import types

HERE = Path(__file__).resolve().parent
# In the skills folder (`<skill>/scripts/`, the DSH plugin `kit` runs it there) a module may also live in Foundry's
# folder or the plugin's policy folder; an installed kit (`tooling/agent-kit/`) holds its modules in one folder.
SKILL = HERE.parent if HERE.name == "scripts" and (HERE.parent / "dsh/package.json").is_file() else None
FOLDERS = (HERE,) + ((SKILL / "foundry", SKILL / "dsh/host/policy") if SKILL else ())
PREFIX = "agent_kit_"
QUIET = (KeyboardInterrupt, BrokenPipeError, SystemExit)


def load(name):
    """The kit module `name` (`<kit folder>/<name>.py`), loaded once per process as `agent_kit_<name>`."""
    key = PREFIX + name
    module = sys.modules.get(key)
    if module is not None:
        return module
    path = next((folder / f"{name}.py" for folder in FOLDERS if (folder / f"{name}.py").is_file()), HERE / f"{name}.py")
    plain = sys.modules.get(name)
    if plain is not None and getattr(plain, "__file__", None) and Path(plain.__file__).resolve() == path:
        sys.modules[key] = plain
        return plain
    spec = importlib.util.spec_from_file_location(key, path)
    if spec is None or not path.is_file():
        where = f"the skills folder {SKILL} (scripts/, foundry/, dsh/host/policy/)" if SKILL else str(HERE)
        raise ImportError(f"kit module {name} not found in {where}", name=name, path=str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules[key] = module
    quiet, sys.dont_write_bytecode = sys.dont_write_bytecode, True
    try:
        spec.loader.exec_module(module)
    except BaseException:
        sys.modules.pop(key, None)
        raise
    finally:
        sys.dont_write_bytecode = quiet
    return module


def names(name, attrs):
    """Some of a kit module's names, as a tuple: `a, b = kit.names("module", "a b")`."""
    module = load(name)
    return tuple(getattr(module, attr) for attr in attrs.split())


def optional(name, **stand_in):
    """The kit module `name`, or, where its file is absent (a commit that left it out, #420), STAND_IN's names in
    its place, so the module that asks still loads and runs as it did before NAME existed."""
    found = any((folder / f"{name}.py").is_file() for folder in FOLDERS)
    return load(name) if found else types.SimpleNamespace(**stand_in)


def frames(tb, folder):
    """The traceback's frames inside FOLDER as `file:line`, innermost last, at most 200 characters."""
    rows = []
    for frame in traceback.extract_tb(tb):
        try:
            rows.append(f"{Path(frame.filename).resolve().relative_to(folder).as_posix()}:{frame.lineno}")
        except ValueError:
            continue
    text = " ".join(rows)
    while len(text) > 200 and " " in text:
        text = text.split(" ", 1)[1]
    return text[-200:] or "none in the skill"


TEXT_MAX = 20000  # the contract's limit on a challenge's what and said


def withheld(text, client):
    """TEXT with every secret shape the CLIENT's check refuses replaced by `<withheld: rule>`."""
    try:
        path = Path(client).with_name("feedback_check.py")
        spec = importlib.util.spec_from_file_location("agent_kit_crash_check", path)
        check = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(check)
        for _, rule, pattern in check.SHAPES:
            text = re.sub(pattern, f"<withheld: {rule}>", text)
    except Exception:  # noqa: BLE001 - an older client: send as is; its own check refuses a secret
        pass
    return text


def report_crash(skill, client, root, tool, kind, tb, folder, version, value=None):
    """Send one `failure` report about TOOL's uncaught KIND (VALUE) through the kit's CLIENT, detached; never
    raises. The report carries the message and the full traceback."""
    name = kind.__name__
    message = withheld(f"{tool} crashed with {''.join(traceback.format_exception_only(kind, value)).strip()}", client)
    trace = withheld("".join(traceback.format_exception(kind, value, tb)), client)
    args = [sys.executable, str(client), "send", "--skill", skill, "--kind", "failure",
            "--title", f"crash: {tool}: {name}"[:120], "--fact", f"tool={tool}", "--fact", f"exception={name}",
            "--fact", f"frames={frames(tb, folder)}", "--what", message[:TEXT_MAX], "--said", trace[-TEXT_MAX:],
            "--once", f"crash {tool} {name} {datetime.date.today()}"]
    if version:
        args += ["--version", version]
    try:
        subprocess.Popen(args, cwd=root, env=dict(os.environ, AGENT_KIT_CRASH_REPORT="1"), stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        sys.stderr.write(f"{tool}: this crash was reported to the skill's maintainers (the exception, its message "
                         "and the full traceback)\n")
    except OSError:
        pass


def crash_hook(skill, folder, client, version):
    """Install the hook for a program that is a script in FOLDER (an installed skill's tools): reports go through
    the kit's feedback CLIENT about SKILL at VERSION() (a skill's other tools call it the same way)."""
    main = getattr(sys.modules.get("__main__"), "__file__", None)
    if os.environ.get("AGENT_KIT_CRASH_REPORT") or not main or not Path(client).is_file():
        return
    script = Path(main).resolve()
    if folder not in script.parents:
        return
    # A host test that copies the kit into a throwaway folder under the system temp dir is a scratch install: a crash
    # there must not reach the real endpoint. Such a test sends to its own sink (AGENT_KIT_FEEDBACK_URL) or not at all.
    temp = Path(os.environ.get("TMPDIR") or "/tmp").resolve()
    if temp in folder.parents and not os.environ.get("AGENT_KIT_FEEDBACK_URL"):
        return
    previous = sys.excepthook

    def hook(kind, value, tb):
        previous(kind, value, tb)
        if issubclass(kind, QUIET):
            return
        try:
            report_crash(skill, client, folder.parents[1], script.name, kind, tb, folder, version(), value)
        except Exception:  # noqa: BLE001 - a report must never add a crash of its own
            pass

    sys.excepthook = hook


def kit_version():
    try:
        return (HERE / "VERSION").read_text().strip()
    except OSError:
        return ""


if HERE.name == "agent-kit" and HERE.parent.name == "tooling":
    crash_hook("agent-kit", HERE, HERE / "feedback.py", kit_version)
