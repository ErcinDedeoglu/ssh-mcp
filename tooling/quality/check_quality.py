"""Checks the staged snapshot against docs/QUALITY.md: size budgets, root files, names.

Budgets and the root list come from the contract itself. A missing or malformed control file is a failure.
Usage: check_quality.py [--all]
"""
import fnmatch
import hashlib
import subprocess
import sys
import tempfile
from pathlib import Path

from quality_contract import (BASELINE, CLASSES, CONTRACT, REVIEWS, ControlError, blob, budgets, control, entries, git,
                              ignore_patterns, names, root_files)

sys.dont_write_bytecode = True
KIT = ("tooling/agent-kit/", ".dsh/foundry/", ".githooks/commit-gates", ".githooks/pre-commit",
       ".githooks/prepare-commit-msg")
GENERIC = {"utils", "util", "helpers", "helper", "common", "misc", "shared", "stuff", "temp"}
CONFIG = (".json", ".yml", ".yaml", ".toml")


def ignored(path, patterns):
    return any(path.startswith(p) if p.endswith("/") else fnmatch.fnmatchcase(path, p) for p in patterns)


def artifact_class(path):
    if path == "AGENTS.md":
        return CLASSES[0]
    if path.endswith("/AGENTS.md"):
        return CLASSES[1]
    if path.endswith(".md"):
        return CLASSES[4]
    if path.startswith("tests/"):
        return CLASSES[3]
    return CLASSES[5] if path.endswith(CONFIG) else CLASSES[2]


def measure(path, data):
    if path.split("/")[-1] == "AGENTS.md":  # the kit's standing-rules block has its own budget
        with tempfile.TemporaryDirectory() as folder:
            copy = Path(folder, "AGENTS.md")
            copy.write_bytes(data)
            done = subprocess.run([sys.executable, "tooling/agent-kit/instruction_caps.py", "--own", str(copy)],
                                  capture_output=True, text=True)
        counts = done.stdout.split()
        if done.returncode or len(counts) != 3:
            raise ControlError(f"cannot measure {path}: {done.stderr.strip()[:200]}")
        return dict(zip(("lines", "bytes", "words"), map(int, counts)))
    lines = data.count(b"\n") + (0 if data.endswith(b"\n") or not data else 1)
    return {"lines": lines, "bytes": len(data), "words": len(data.split())}


def size_problem(path, data, budget, baseline, reviews):
    size = measure(path, data)
    over = [f"{size[u]} > {budget[u]} {u}" for u in ("lines", "bytes", "words") if budget[u] and size[u] > budget[u]]
    if over:
        entry = baseline.get(path)
        if entry and all(size[u] <= entry[u] for u in size):
            return None
        return (f"above hard maximum ({', '.join(over)}) [size-hard]", 'extract concerns into a folder - see "Size budgets"')
    if size["lines"] <= budget["split"]:
        return None
    sha = hashlib.sha256(data).hexdigest()
    review = reviews.get(path, {})
    if review.get("sha256") == sha and review.get("concern") and 40 <= len(review.get("rationale", "")) <= 500:
        return None
    return (f"over split review ({size['lines']} > {budget['split']} lines) without a current review [size-review]",
            f"split it, or rewrite its entry in {REVIEWS} for this content: path {path}, sha256 {sha}")


def baseline_growth(baseline):
    before = blob(BASELINE, "HEAD")
    if before is None:
        return
    old = entries(BASELINE, "entries", before)
    for path, row in baseline.items():
        if path not in old or any(row[u] > old[path][u] for u in ("lines", "bytes", "words")):
            yield BASELINE, f"entry for {path} is new or grew [size-hard]", "shrink the file instead; the baseline only shrinks"


def generic_part(path):
    parts = path.split("/")
    if parts[0] not in ("src", "tests", "scripts"):
        return None
    return next((p for p in [*parts[:-1], parts[-1].split(".")[0]] if p.lower() in GENERIC), None)


def check(everything):
    contract = control(CONTRACT)
    table, allowed, patterns = budgets(contract), root_files(contract), ignore_patterns()
    baseline, reviews = entries(BASELINE, "entries"), entries(REVIEWS, "reviews")
    yield from baseline_growth(baseline)
    tracked = {}
    for row in names(git("ls-files", "-s", "-z")):
        meta, path = row.split("\t", 1)
        tracked[path] = meta.split()[0]
    changed = names(git("diff", "--cached", "--name-only", "--no-renames", "--diff-filter=d", "-z"))
    # A changed contract, ignore list or review can break files the commit does not touch
    if everything or set(changed) & {CONTRACT, BASELINE, REVIEWS, ".qualityignore"}:
        changed = tracked
    for path in changed:
        if not tracked.get(path, "").startswith("100") or path.startswith(KIT):
            continue  # gitlinks and symlinks are not files of ours; the kit is owned by its skill
        if "/" not in path and path not in allowed:
            yield path, "loose file at repository root [no-loose-files]", 'move it into a domain folder - see "Root files"'
        part = generic_part(path)
        if part:
            yield path, f"generic name '{part}' [no-generic-names]", 'name the domain and role - see "Rules"'
        data = blob(path)
        if data is None:
            raise ControlError(f"cannot read staged {path}")
        if b"\0" in data or ignored(path, patterns):
            continue
        problem = size_problem(path, data, table[artifact_class(path)], baseline, reviews)
        if problem:
            yield (path, *problem)


def main(argv):
    if argv not in ([], ["--all"]):
        print(__doc__)
        return 2
    try:
        found = list(check(bool(argv)))
    except (ControlError, KeyError, TypeError, AttributeError, subprocess.CalledProcessError) as exc:
        print(f"fail: quality control: {exc}\n→ repair the control file - see \"Enforcement\" in {CONTRACT}")
        return 1
    for path, problem, fix in found:
        print(f"quality: {path} — {problem}\n         → {fix} in {CONTRACT}")
    if found:
        print(f"{len(found)} quality violation(s). Read {CONTRACT}, apply, re-stage.")
        return 1
    print("ok: quality")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
