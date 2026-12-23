#!/usr/bin/env python3
"""Which kit checks a commit needs, judged from the proposed commit itself (the index against HEAD).

  commit_scope.py classify [ROOT]   prints `note` or `full`
  commit_scope.py check [ROOT]      the whole-tree checks that apply to a `note` commit

A note-only commit adds or edits notes and nothing else: every staged change adds or modifies a
regular markdown file that is a daily log, <owner>/daily/<date>.md or <owner>/daily/<date>/<stream>.md
for an owner the committed layout lists (repository memory, each submodule sidecar, each project). It cannot change what the whole-tree check judges elsewhere, so pre-commit runs
`check.sh --scope=note` instead: `check` below repeats the checks that read daily logs (file
names, the secret scan) over the staged blobs, and check.sh then runs the knowledge gate as
always. The chain, knowledge and quality gates of prepare-commit-msg run unchanged.

Anything else is `full`: a delete or rename, a symlink, a non-markdown file, any other path,
an unborn HEAD, or any git or layout error. Nothing in the environment picks the scope.
"""
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]
Tree, is_daily = kit.names("knowledge_layout", "Tree is_daily")
daily_bases = kit.load("parallel_files").daily_bases
holds, shown = kit.names("secret_check", "holds shown")  # the check check.sh makes of kit files

REGULAR = {"100644", "100755"}


def git(root, *args):
    env = {k: v for k, v in os.environ.items() if k not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_PREFIX")}
    return subprocess.run(["git", "-C", root, *args], capture_output=True, env=env)


def staged(root):
    """[(status, new mode, path)] of the index against HEAD, or None when git cannot say."""
    if git(root, "rev-parse", "--verify", "-q", "HEAD").returncode:
        return None
    r = git(root, "diff-index", "--cached", "--no-renames", "-z", "HEAD")
    if r.returncode:
        return None
    parts = r.stdout.decode("utf-8", "surrogateescape").split("\0")
    rows = []
    for meta, path in zip(parts[0::2], parts[1::2]):
        fields = meta.lstrip(":").split()
        if len(fields) < 5:
            return None
        rows.append((fields[4][:1], fields[1], path))
    return rows


def owners(root):
    tree = Tree(root, index=True)
    try:
        return daily_bases(tree)
    finally:
        tree.close()


def classify(root):
    rows = staged(root)
    if not rows:
        return "full"
    bases = owners(root)
    for status, mode, path in rows:
        if status not in "AM" or mode not in REGULAR or ".." in path.split("/"):
            return "full"
        if not any(is_daily(path, base) for base in bases):
            return "full"
    return "note"


def check(root):
    if classify(root) != "note":
        print("fail: not a note-only commit (commit_scope.py classify says full)")
        return 1
    bad = 0
    for _status, _mode, path in staged(root):
        blob = git(root, "show", f":{path}")
        if blob.returncode:
            print(f"fail: cannot read the staged {shown(os.fsencode(path))}")
            bad = 1
        elif holds(blob.stdout):
            print(f"fail: secret-like pattern in {shown(os.fsencode(path))}")
            bad = 1
        else:
            print(f"ok: {shown(os.fsencode(path))} is a daily log")
    return bad


def main(argv):
    if not argv or argv[0] not in ("classify", "check"):
        print(__doc__, file=sys.stderr)
        return 2
    root = os.path.abspath(argv[1] if len(argv) > 1 else ".")
    if argv[0] == "classify":
        try:
            print(classify(root))
        except Exception:  # any doubt is the full check
            print("full")
        return 0
    return check(root)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
