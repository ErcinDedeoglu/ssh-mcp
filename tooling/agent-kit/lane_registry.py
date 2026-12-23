"""The lanes registry (`memory/lanes/lanes.json`) and a checkout's lane identity, for lanes.py and the tools
that ask it (daily.py, guard_shared_clone.py): the settings a lane has, where its home is, which lane this
checkout is (`git config agent-kit.lane`, else a registered clone folder) and the daily stream it writes."""

import json
from pathlib import Path
import re
import subprocess

BASE = "memory/lanes"
REGISTRY = f"{BASE}/lanes.json"
SCHEMA = 1
KEY_RE = re.compile(r"^[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)*$")
MAX_KEY = 40
FIELDS = {"tracker": None, "branches": True, "observer": False}
PRIVATE = ("AGENTS.md", "MEMORY.md", "STEERS.md", "LESSONS.md", "DECISIONS.md")
PUBLIC = "NOTICES.md"
BRANCH = "feat/{key}-{slug}"
SLOTS = {"key": KEY_RE.pattern[1:-1], "slug": r"[a-z0-9]+(?:-[a-z0-9]+)*", "n": r"[1-9][0-9]*"}
NOTICE = re.compile(r"^- \d{4}-\d{2}-\d{2} [^;]+; .+$")


class LaneError(Exception):
    """A refusal for the person or agent running the command."""


def git(root, *args):
    r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else ""


def valid_key(key):
    return isinstance(key, str) and len(key) <= MAX_KEY and bool(KEY_RE.match(key))


def load(root):
    """{"schema", "branch", "lanes": {KEY: row}}; an empty registry when the file is missing."""
    path = Path(root) / REGISTRY
    if not path.is_file():
        return {"schema": SCHEMA, "branch": BRANCH, "lanes": {}}
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != SCHEMA:
        raise LaneError(f"{REGISTRY}: unknown schema {data.get('schema')!r} (expected {SCHEMA})")
    data.setdefault("branch", BRANCH)
    data.setdefault("lanes", {})
    return data


def settings(root, key):
    row = load(root)["lanes"].get(key)
    return None if row is None else {**FIELDS, **row}


def home(root, key):
    return Path(root) / BASE / key


def clone_folder(root):
    """The main checkout's folder, also from a linked worktree."""
    common = git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return Path(common).parent if common.endswith("/.git") else Path(root).resolve()


def own_key(root):
    """This checkout's lane key, or None. A configured key the registry lacks raises LaneError."""
    lanes = load(root)["lanes"]
    configured = git(root, "config", "--get", "agent-kit.lane")
    if configured:
        if configured not in lanes:
            raise LaneError(f"git config agent-kit.lane is {configured!r}, which {REGISTRY} does not register "
                            f"(lanes: {', '.join(sorted(lanes)) or 'none'})")
        return configured
    name = clone_folder(root).name
    return name if name in lanes else None


def stream_prefix(key):
    return key.lower()


def lane_stream(key, stream):
    """The daily stream a lane writes: `<key>-<stream>`, or `<key>` alone when no stream is given."""
    prefix = stream_prefix(key)
    if not stream or stream == prefix:
        return prefix
    return stream if stream.startswith(prefix + "-") else f"{prefix}-{stream}"
