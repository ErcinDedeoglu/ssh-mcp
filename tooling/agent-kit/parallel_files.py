#!/usr/bin/env python3
"""Install the files that let parallel sessions, worktrees and clones share one trunk.

  parallel_files.py <root>

.gitattributes gets a managed block: `merge=union` on daily logs (append-only
evidence, one file per stream; union keeps both sides' lines, and `daily.py repair`
splits a context block a union merge fused) and on the repository's rules file, one rule
a line: rules added on two branches are both kept, and a rule changed on both leaves its
id twice, which check.sh refuses. Instruction files (AGENTS.md) never union-merge.
Records that are edited in place (MEMORY, LESSONS, DECISIONS, NOTES) keep conflicting
loudly: a silent union there would keep superseded lines.

.gitignore gets a managed block for the checker's local output (STATUS.md, status.json,
last-steer.md, last.json, log/): every clone regenerates it, so tracking it made every
sync conflict. Tracked copies are reported for `git rm --cached`, never removed here.

Both blocks are regenerated from the committed layout: the repository memory, every
mapped sidecar and every mapped project memory. Text outside the markers is preserved.
"""

import importlib.util
from pathlib import Path
import subprocess
import sys

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]
Tree, resolve = kit.names("knowledge_layout", "Tree resolve")
load_projects = kit.load("project_layout").load
managed_block = kit.load("managed_block")

ATTR_BEGIN, ATTR_END = "# agent-kit:merge:begin", "# agent-kit:merge:end"
IGNORE_BEGIN, IGNORE_END = "# agent-kit:local-output:begin", "# agent-kit:local-output:end"
LOCAL_OUTPUT = ("tooling/agent-kit/STATUS.md", "tooling/agent-kit/status.json",
                "tooling/agent-kit/last-steer.md", "tooling/agent-kit/last.json", "tooling/agent-kit/log/")


def managed(path, begin, end, body):
    """path with the block holding body; a line someone added inside the old one stays after it (managed_block.py)."""
    text = path.read_text() if path.exists() else ""
    block = f"{begin}\n{body.rstrip()}\n{end}\n"
    if begin in text and end in text:
        a = text.index(begin)
        b = text.index(end, a) + len(end)
        lines = managed_block.kept(text[a + len(begin):b - len(end)], body, where=f"{path.name} ({begin.split(':')[1]})",
                                   generated=r"^\"?\S.*/daily/\*\*\"? merge=union$")
        rest = text[b:]
        new = managed_block.after_end(text[:a] + block + (rest[1:] if rest.startswith("\n") else rest), end, lines, a)
    else:
        new = (text.rstrip("\n") + "\n\n" if text.strip() else "") + block
    if new != text:
        path.write_text(new)
        print(f"wrote {path} ({begin.split(':', 1)[1].rsplit(':', 1)[0]} block)")


def daily_bases(tree):
    sidecars = resolve(tree, discover=True)["sidecars"]
    bases = ["memory", *sidecars.values()]
    bases += [entry["memory"] for entry in load_projects(tree, sidecars).values()]
    return sorted(set(bases))


def main(root):
    root = Path(root).resolve()
    tree = Tree(root)
    try:
        bases = daily_bases(tree)
    finally:
        tree.close()
    attrs = ["# Daily logs are append-only evidence, one file per work stream: union keeps",
             "# both sides. `python3 tooling/agent-kit/daily.py repair` splits fused context blocks.",
             *[(f'"{base}/daily/**"' if " " in base else f"{base}/daily/**") + " merge=union" for base in bases],
             "# One rule a line: rules added on two branches are both kept; check.sh refuses an id that is there twice.",
             "tooling/agent-kit/repo-rules.jsonl merge=union",
             "# An instruction file always merges as normal text, even inside the folders above.",
             "AGENTS.md !merge"]
    managed(root / ".gitattributes", ATTR_BEGIN, ATTR_END, "\n".join(attrs))
    ignores = ["# Checker output, regenerated locally by every clone; never committed.", *LOCAL_OUTPUT]
    managed(root / ".gitignore", IGNORE_BEGIN, IGNORE_END, "\n".join(ignores))
    tracked = subprocess.run(["git", "-C", str(root), "ls-files", "--", *LOCAL_OUTPUT],
                             capture_output=True, text=True).stdout.split()
    if tracked:
        print("note: generated checker output is still tracked; untrack it once with "
              "`git rm --cached -r -- " + " ".join(tracked) + "`")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    try:
        sys.exit(main(sys.argv[1]))
    except (ValueError, OSError) as exc:
        raise SystemExit(f"fail: parallel files: {exc}")
