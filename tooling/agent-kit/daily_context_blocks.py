"""The checkout-context blocks of a daily log (knowledge_context.py renders them): their fields, whether one stands
for the current checkout, and splitting the blocks a union merge fused. daily.py re-exports every name."""

import importlib.util
import re
import sys
from pathlib import Path
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]

BEGIN, END = kit.names("knowledge_context", "BEGIN END")

KEYS = ("Branch", "Revision", "Owner", "Child-revision")
BLOCK = re.compile(re.escape(BEGIN) + r"\n(.*?)" + re.escape(END), re.S)


def fields(block):
    return dict(line.split(": ", 1) for line in block.strip().splitlines() if ": " in line)


def matches(block, current):
    """A fused block (one key twice) never stands for the current checkout."""
    keys = [r.split(": ", 1)[0] for r in block.strip().splitlines() if ": " in r]
    if len(keys) != len(set(keys)):
        return False
    have = fields(block)
    return all(have.get(k) == current.get(k) for k in KEYS)


def split_fused(text):
    """A union merge fuses two context blocks written for one revision on two branches into
    one block holding a key twice. Split it back into one block per value."""
    def one(m):
        rows = [r for r in m.group(1).strip().splitlines() if ": " in r]
        keys = [r.split(": ", 1)[0] for r in rows]
        dup = [k for k in dict.fromkeys(keys) if keys.count(k) > 1]
        if not dup:
            return m.group(0)
        blocks = []
        for i in range(keys.count(dup[0])):
            seen, out = {}, []
            for r, k in zip(rows, keys):
                seen[k] = seen.get(k, -1) + 1
                if keys.count(k) == 1 or seen[k] == i:
                    out.append(r)
            blocks.append(BEGIN + "\n" + "\n".join(out) + "\n" + END)
        return "\n\n".join(blocks)
    return BLOCK.sub(one, text)
