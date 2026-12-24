"""A new lane (lanes.py new): its row in the registry, its home from the lane templates, the `## Chain` links
down to it and the root AGENTS.md pointer to the lanes."""

import importlib.util
import datetime
import json
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]
(BASE, MAX_KEY, PRIVATE, PUBLIC, REGISTRY, LaneError, home, load, stream_prefix, valid_key) = kit.names("lane_registry",
    "BASE MAX_KEY PRIVATE PUBLIC REGISTRY LaneError home load stream_prefix valid_key")


def registry_text(data):
    rows = [f"    {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}" for k, v in sorted(data["lanes"].items())]
    head = [f"  {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}," for k, v in data.items() if k != "lanes"]
    return "\n".join(["{", *head, '  "lanes": {', ",\n".join(rows), "  }", "}"]) + "\n"


def template_dir():
    here = Path(__file__).resolve().parent
    for cand in (here.parent / "assets" / "lane", here / "lane-templates"):
        if cand.is_dir():
            return cand
    raise LaneError("lane templates not found (assets/lane or tooling/agent-kit/lane-templates)")


def render(name, values):
    text = (template_dir() / name).read_text(encoding="utf-8")
    for k, v in values.items():
        text = text.replace("{{" + k + "}}", v)
    return text


def add_pointer(root):
    """A Pointers row for lanes in the root AGENTS.md, once; a pointer, never a rule."""
    path = Path(root) / "AGENTS.md"
    if not path.is_file():
        return
    text = path.read_text(encoding="utf-8")
    if "memory/lanes/AGENTS.md" in text:
        return
    m = re.search(r"^\| Repository knowledge \|.*\n", text, re.M) or re.search(r"^\| Need \| Read \|\n\|[-| ]+\|\n",
                                                                            text, re.M)
    if not m:
        return
    row = "| Lanes (who works here, notices) | `memory/lanes/AGENTS.md` → own lane's home |\n"
    path.write_text(text[:m.end()] + row + text[m.end():], encoding="utf-8")
    print(f"wrote {path} (lanes pointer)")


def link_down(root, parent, child):
    """Add `- Down: <child>` to PARENT's ## Chain (the chain gate's links), keeping every other entry."""
    path = Path(root) / parent
    if not path.is_file():
        return
    text = path.read_text(encoding="utf-8")
    m = re.search(r"^## Chain\s*\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    rel = Path(child).relative_to(Path(parent).parent).as_posix()
    down = f"- Down: `{rel}`"
    if not m or down in m.group(1).splitlines():
        return
    body = m.group(1).replace("- Down: (none)", "").rstrip() + "\n" + down + "\n\n"
    path.write_text(text[:m.start(1)] + body + text[m.end(1):], encoding="utf-8")
    print(f"wrote {path} (chain)")


def new(root, key, title, tracker, branches, observer):
    if not valid_key(key):
        raise LaneError(f"bad lane key {key!r}: upper-case letters and digits in dash-separated parts, starting "
                        f"with a letter, at most {MAX_KEY} characters")
    data = load(root)
    if key in data["lanes"]:
        raise LaneError(f"lane {key} is registered already ({REGISTRY})")
    data["lanes"][key] = {"tracker": tracker, "branches": branches, "observer": observer}
    reg = Path(root) / REGISTRY
    reg.parent.mkdir(parents=True, exist_ok=True)
    reg.write_text(registry_text(data), encoding="utf-8")
    print(f"wrote {reg}")
    index = Path(root) / BASE / "AGENTS.md"
    if not index.exists():
        index.write_text(render("LANES.md", {}), encoding="utf-8")
        print(f"wrote {index}")
    folder = home(root, key)
    folder.mkdir(parents=True, exist_ok=True)
    values = {"KEY": key, "TITLE": title, "DATE": datetime.date.today().isoformat(),
              "TRACKER": tracker or "none", "STREAM": stream_prefix(key)}
    for name in (*PRIVATE, PUBLIC):
        dest = folder / name
        if not dest.exists():
            dest.write_text(render(name, values), encoding="utf-8")
            print(f"wrote {dest}")
    link_down(root, "memory/AGENTS.md", f"{BASE}/AGENTS.md")
    link_down(root, f"{BASE}/AGENTS.md", f"{BASE}/{key}/AGENTS.md")
    add_pointer(root)
    print(f"next: in the lane's clone, `git config agent-kit.lane {key}` (or name the clone folder {key})")
    print("then: in that clone, `git config core.hooksPath .githooks`, so its commit gates run (check.sh says when not)")
