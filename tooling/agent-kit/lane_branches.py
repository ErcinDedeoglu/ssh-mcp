"""Lane work-branch names: the registry's `branch` template (`{key}` plus `{slug}` or `{n}`), the name a lane
cuts, and the lane a branch name belongs to."""

import importlib.util
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]
REGISTRY, SLOTS, LaneError, load, settings = kit.names("lane_registry", "REGISTRY SLOTS LaneError load settings")


def template_problem(template):
    """None when TEMPLATE is a usable branch template, else why not."""
    if not isinstance(template, str):
        return "must be a string such as feat/{key}-{slug}"
    slots = re.findall(r"\{([^}]*)\}", template)
    if sorted(slots) not in (["key", "slug"], ["key", "n"]):
        return f"{template!r} must hold {{key}} and exactly one of {{slug}} or {{n}}, nothing else in braces"
    if re.search(r"[\s~^:?*\[\\]|\.\.|//|^/|/$", re.sub(r"\{[^}]*\}", "x", template)):
        return f"{template!r} is no valid git branch name"
    return None


def branch_name(root, key, value):
    data = load(root)
    row = settings(root, key)
    if row is None or not row["branches"]:
        raise LaneError(f"lane {key} is not registered with branches on")
    template = data["branch"]
    why = template_problem(template)
    if why:
        raise LaneError(f"{REGISTRY}: branch {why}")
    slot = "n" if "{n}" in template else "slug"
    if not re.fullmatch(SLOTS[slot], value):
        raise LaneError(f"{template} needs {{{slot}}} as " + ("a number from 1" if slot == "n" else "kebab-case"))
    return template.replace("{key}", key).replace("{" + slot + "}", value)


def branch_owner(root, ref):
    """The registered lane (with branches on) whose branch template REF matches, else None."""
    data = load(root)
    if template_problem(data["branch"]):
        return None
    pattern = "".join(f"(?P<{part[1:-1]}>{SLOTS[part[1:-1]]})" if part.startswith("{") else re.escape(part)
                      for part in re.split(r"(\{[^}]*\})", data["branch"]) if part)
    m = re.fullmatch(pattern, re.sub(r"^(?:refs/heads/|refs/remotes/[^/]+/|origin/)", "", ref or ""))
    row = settings(root, m["key"]) if m else None
    return m["key"] if row and row["branches"] else None
