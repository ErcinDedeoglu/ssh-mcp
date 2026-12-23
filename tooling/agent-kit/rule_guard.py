#!/usr/bin/env python3
"""Rule guards: a rule agents keep breaking becomes a refusal at the tool call, written as data.

  rule_guard.py check [ROOT]               the guard file is valid
  rule_guard.py test --tool NAME [--input JSON] [ROOT]   what the guards decide for one call (exit 1: refused)

.agents/rule-guards.json:
  {"guards": [{"rule": "AGENTS.md MUST 6: release notes are published by the release flow",
               "tool": "^mcp__docs__(create|update|delete)",
               "input": {"path": "^release-notes/"},
               "message": "Release notes are not edited by hand.",
               "instead": "Run the release flow, which publishes them."}]}
`rule` says where the rule is written and what it says, so every guard traces to its rule. `tool` is a regular
expression searched in the tool name: the DeepSeek Harness policy matches both the native name (`write`, `bash`) and
its familiar alias (`Write`, `Bash`). `input`, optional, maps tool input fields to expressions that must all be found
in that field (a value that is not a string is matched as JSON); a missing field does not match. `message` and
`instead` reach the agent with the refusal.

A guard only refuses: nothing here allows a call the permission settings would not. An invalid file refuses every
call except an edit of the file itself, and check.sh fails while it is invalid. The DSH bundle's policy applies the
guards before each tool call (agent-kit/dsh/host/policy).
"""

import importlib.util
import argparse
import json
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]
FILE = ".agents/rule-guards.json"
KEYS = {"rule", "tool", "input", "message", "instead"}


def load(root, filename=FILE):
    """(guards, problems): the file's guards, and what is wrong with it. No file: no guards, no problems."""
    path = Path(root) / filename
    if not path.is_file():
        return [], []
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError) as e:
        return [], [f"{filename} is not valid JSON ({e})"]
    guards = data.get("guards") if isinstance(data, dict) else None
    if not isinstance(guards, list):
        return [], [f'{filename} needs {{"guards": [...]}}']
    problems = []
    for i, g in enumerate(guards, 1):
        where = f"{filename} guard {i}"
        if not isinstance(g, dict):
            problems.append(f"{where} is not an object")
            continue
        problems += [f"{where} has an unknown key {k!r} (keys: {', '.join(sorted(KEYS))})" for k in sorted(set(g) - KEYS)]
        for k in ("rule", "tool", "message"):
            if not isinstance(g.get(k), str) or not g[k].strip():
                problems.append(f"{where} needs a non-empty {k!r}")
        if "instead" in g and not isinstance(g["instead"], str):
            problems.append(f"{where}: 'instead' is text")
        fields = g.get("input", {})
        if not isinstance(fields, dict) or not all(isinstance(v, str) for v in fields.values()):
            problems.append(f"{where}: 'input' maps field names to expressions")
            fields = {}
        for name, pattern in [("tool", g.get("tool"))] + [(f"input {k}", v) for k, v in fields.items()]:
            if isinstance(pattern, str):
                try:
                    re.compile(pattern)
                except re.error as e:
                    problems.append(f"{where}: {name} expression does not compile ({e})")
    return (guards if not problems else []), problems


def decide(guards, tool, args, filename=FILE):
    """The refusal for this call, or None."""
    for g in guards:
        if not re.search(g["tool"], tool or ""):
            continue
        fields = g.get("input") or {}
        values = [args.get(k) if isinstance(args, dict) else None for k in fields]
        if all(v is not None and re.search(p, v if isinstance(v, str) else json.dumps(v))
               for v, p in zip(values, fields.values())):
            instead = f" Instead: {g['instead']}" if g.get("instead") else ""
            return f"Refused by a rule guard ({filename}): {g['message']}{instead} (rule: {g['rule']})"
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for cmd in ("check", "test"):
        p = sub.add_parser(cmd)
        p.add_argument("root", nargs="?", default=".")
    sub.choices["test"].add_argument("--tool", required=True)
    sub.choices["test"].add_argument("--input", default="{}")
    a = ap.parse_args(sys.argv[1:] if argv is None else argv)
    guards, problems = load(a.root)
    if a.cmd == "check":
        for p in problems:
            print(f"fail: {p}")
        if not problems:
            print(f"ok: {FILE}: {len(guards)} guard(s)")
        return 1 if problems else 0
    if problems:
        print("\n".join(f"fail: {p}" for p in problems))
        return 2
    reason = decide(guards, a.tool, json.loads(a.input))
    print(f"refused: {reason}" if reason else "allowed")
    return 1 if reason else 0


if __name__ == "__main__":
    sys.exit(main())
