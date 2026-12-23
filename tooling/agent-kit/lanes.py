#!/usr/bin/env python3
"""Lanes: the worker identities of a repository many sessions work at once. One shape for all.

  lanes.py new KEY "TITLE" [--tracker ID] [--no-branches] [--observer]   register a lane, write its home
  lanes.py list | show [KEY] | own                                      read the registry
  lanes.py check [ROOT]                                                 registry, homes and notices are sound
  lanes.py notices [--peek] [--hook]                                    other lanes' notices new since last time
  lanes.py branch KEY VALUE                                             the work-branch name for a lane
  lanes.py branch-owner REF                                             the lane a branch name belongs to

A lane is any worker with its own key and records: a work item's clone, a maintainer clone, a small task. Lanes
differ only by settings in the registry `memory/lanes/lanes.json`, never by folder names, code paths or kinds:
- `tracker`: the work item id it delivers (a ticket key), or null;
- `branches`: it may cut work branches, named by the registry's `branch` template (default
  `feat/{key}-{slug}`; `feat/{key}-slice-{n}` gives the same numbered name in every repository);
- `observer`: it may read every other lane's home, read-only.
Other settings may be added per repository; tools keep them.
Key: upper-case letters and digits in dash-separated parts, starting with a letter, at most 40 characters.
Home `memory/lanes/<KEY>/`: AGENTS.md, MEMORY.md, STEERS.md, LESSONS.md, DECISIONS.md are private to the lane;
NOTICES.md (`- YYYY-MM-DD <what changed>; <what other lanes must do>`) is the one file other lanes read.
Identity (`own`): `git config agent-kit.lane KEY`, else the clone folder's name when the registry has it, else no
lane. A configured key the registry lacks is an error, never a silent fallback. With a lane, daily.py writes
stream S as `<key>-S` (lower case), so parallel lanes never append to one daily file.
Exit 0 ok, 1 refused or check failed, 2 usage.
"""

import importlib.util
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]
# The registry, identity, new lanes and branch names live in their own modules; their names stay reachable here.
branch_name, branch_owner, template_problem = kit.names("lane_branches", "branch_name branch_owner template_problem")
(add_pointer, link_down, new, registry_text, render, template_dir) = kit.names("lane_home",
    "add_pointer link_down new registry_text render template_dir")
(BASE, BRANCH, FIELDS, KEY_RE, MAX_KEY, NOTICE, PRIVATE, PUBLIC, REGISTRY, SCHEMA, SLOTS, LaneError, clone_folder,
 git, home, lane_stream, load, own_key, settings, stream_prefix, valid_key) = kit.names("lane_registry",
    "BASE BRANCH FIELDS KEY_RE MAX_KEY NOTICE PRIVATE PUBLIC REGISTRY SCHEMA SLOTS LaneError clone_folder git home "
    "lane_stream load own_key settings stream_prefix valid_key")


def check(root):
    """Problems with the registry, the homes and the notices, as lines."""
    errors = []
    try:
        data = load(root)
    except (ValueError, LaneError) as e:
        return [f"{REGISTRY}: {e}"]
    lanes = data["lanes"]
    why = template_problem(data.get("branch"))
    if why:
        errors.append(f"{REGISTRY}: branch {why}")
    for key, row in lanes.items():
        if not valid_key(key):
            errors.append(f"{REGISTRY}: bad lane key {key!r}")
        if not isinstance(row, dict):
            errors.append(f"{REGISTRY}: {key}: settings must be an object")
            continue
        if row.get("tracker") is not None and not isinstance(row.get("tracker"), str):
            errors.append(f"{REGISTRY}: {key}: tracker must be a string or null")
        for flag in ("branches", "observer"):
            if flag in row and not isinstance(row[flag], bool):
                errors.append(f"{REGISTRY}: {key}: {flag} must be true or false")
        for name in (*PRIVATE, PUBLIC):
            if not (home(root, key) / name).is_file():
                errors.append(f"{BASE}/{key}/{name} is missing (lanes.py new fills a home)")
    folder = Path(root) / BASE
    for sub in sorted(p for p in folder.iterdir() if p.is_dir()) if folder.is_dir() else []:
        if sub.name not in lanes:
            errors.append(f"{BASE}/{sub.name}/ is no registered lane ({REGISTRY})")
    for key in lanes:
        path = home(root, key) / PUBLIC
        if path.is_file():
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
                if line.startswith("- ") and not NOTICE.match(line):
                    errors.append(f"{BASE}/{key}/{PUBLIC}:{n}: a notice is "
                                  "`- YYYY-MM-DD <what changed>; <what other lanes must do>`")
    return errors


def seen_file(root):
    common = git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")
    return Path(common) / "agent-kit" / "notices-seen.json" if common else None


def notices(root, peek):
    """Other lanes' notice lines not printed before in this clone (all of them the first time)."""
    lanes = load(root)["lanes"]
    try:
        me = own_key(root)
    except LaneError as e:
        print(f"lanes: {e}", file=sys.stderr)
        me = None
    state_path = seen_file(root)
    seen = set()
    if state_path and state_path.is_file():
        seen = set(json.loads(state_path.read_text() or "[]"))
    fresh, all_ids = [], set(seen)
    for key in sorted(lanes):
        path = home(root, key) / PUBLIC
        if key == me or not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            if NOTICE.match(line):
                ident = hashlib.sha1(f"{key}\0{line}".encode()).hexdigest()[:16]
                all_ids.add(ident)
                if ident not in seen:
                    fresh.append(f"{key}: {line[2:]}")
    if fresh:
        print("New notices from other lanes:\n" + "\n".join(f"- {f}" for f in fresh))
    if not peek and state_path and all_ids != seen:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps(sorted(all_ids)))
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("-C", dest="root")
    sub = p.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("new")
    n.add_argument("key")
    n.add_argument("title")
    n.add_argument("--tracker")
    n.add_argument("--no-branches", action="store_true")
    n.add_argument("--observer", action="store_true")
    sub.add_parser("list")
    sh = sub.add_parser("show")
    sh.add_argument("key", nargs="?")
    sub.add_parser("own")
    c = sub.add_parser("check")
    c.add_argument("path", nargs="?")
    no = sub.add_parser("notices")
    no.add_argument("--peek", action="store_true")
    no.add_argument("--hook", action="store_true", help="silent and exit 0 on any problem (SessionStart hook)")
    b = sub.add_parser("branch")
    b.add_argument("key")
    b.add_argument("value", help="the {slug} or {n} the template needs")
    bo = sub.add_parser("branch-owner")
    bo.add_argument("ref")
    a = p.parse_args(argv)
    root = Path(a.root or git(Path.cwd(), "rev-parse", "--show-toplevel") or Path.cwd())
    try:
        if a.cmd == "new":
            new(root, a.key, a.title, a.tracker, not a.no_branches, a.observer)
        elif a.cmd == "list":
            for key, row in sorted(load(root)["lanes"].items()):
                print(f"{key}  {json.dumps({**FIELDS, **row})}")
        elif a.cmd == "show":
            key = a.key or own_key(root)
            if not key or settings(root, key) is None:
                raise LaneError(f"no lane {key!r}" if key else "this checkout has no lane")
            print(json.dumps({"key": key, "home": f"{BASE}/{key}/", **settings(root, key)}))
        elif a.cmd == "own":
            key = own_key(root)
            print(key or "")
            return 0 if key else 1
        elif a.cmd == "check":
            errors = check(Path(a.path) if a.path else root)
            for e in errors:
                print(f"fail: lanes: {e}")
            return 1 if errors else 0
        elif a.cmd == "notices":
            if a.hook:
                try:
                    return notices(root, a.peek) if (root / REGISTRY).is_file() else 0
                except Exception:  # noqa: BLE001 - a hook never fails the session
                    return 0
            return notices(root, a.peek)
        elif a.cmd == "branch":
            print(branch_name(root, a.key, a.value))
        elif a.cmd == "branch-owner":
            key = branch_owner(root, a.ref)
            print(key or "")
            return 0 if key else 1
    except (LaneError, ValueError) as e:
        print(f"lanes: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
