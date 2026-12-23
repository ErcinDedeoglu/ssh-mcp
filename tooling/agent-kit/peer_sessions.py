"""Whether this process is a background job's own work, which messages no other session.

DeepSeek Harness (DSH) lists live sessions itself (/kit peers, list_peer_agents), so the kit keeps no session
survey. What it still needs is headless_here: true inside a kit upgrade's own work, told by AGENT_KIT_UPGRADE in its
Python or by the upgrade worker step whose worktree this process runs in (nested_steps.in_upgrade). Such work messages
no one: the job's supervisor, or the session that started it, tells the peers (worktree_landing.py leaves its peer
note out there).
"""

import importlib.util
from pathlib import Path
import sys

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]


def headless_here(env=None, cwd=None):
    """True when this process runs inside a kit upgrade's own work (nested_steps.in_upgrade)."""
    try:
        return bool(kit.load("nested_steps").in_upgrade(cwd=cwd, env=env))
    except (OSError, ImportError, RuntimeError):
        return False
