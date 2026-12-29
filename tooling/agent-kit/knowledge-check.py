#!/usr/bin/env python3
"""Check repository and submodule knowledge in working files or the staged snapshot."""

import importlib.util
from pathlib import Path
import argparse
import datetime
import posixpath
import re
import signal
import sys

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]
(CONFIG, HUB, RECORDS, Tree, is_daily, resolve) = kit.names("knowledge_layout",
    "CONFIG HUB RECORDS Tree is_daily resolve")
check_links, links = kit.names("knowledge_links", "check_links links")
validate_repository = kit.load("repository_knowledge").validate
(INSTALLED, POLICY, TAG_POLICY, reviewed, validate_tags, validate_context, no_evidence, today_logs) = kit.names("knowledge_context",
    "INSTALLED POLICY TAG_POLICY reviewed validate_tags validate no_evidence today_logs")


def validate(tree):
    data = resolve(tree)
    modules = tree.modules()
    gitlinks = {p: oid for p, (mode, oid) in tree.entries.items() if mode == "160000"}
    if set(modules) != set(gitlinks):
        raise ValueError(".gitmodules and index gitlinks differ")
    errors = validate_repository(tree, data["sidecars"])
    if not modules:
        return errors

    def require(ok, message):
        if not ok:
            errors.append(message)

    today = datetime.date.today().isoformat()
    mapping = data["sidecars"]
    require(bool(tree.read(HUB)), f"missing {HUB}")
    for module, base in mapping.items():
        paths = [f"{base}/{name}" for name in ("AGENTS.md", *RECORDS)]
        daily = sorted(p for p in tree.paths if is_daily(p, base))
        for p in paths:
            require(bool(tree.read(p).strip()), f"{p}: missing/empty")
        require(any(tree.read(p).strip() for p in daily), f"{base}: missing dated daily log")
        for name in ("AGENTS.md", "MEMORY.md"):
            targets = links(tree.read(f"{base}/{name}"))
            for record in ("AGENTS.md", *RECORDS):
                if record != name:
                    require(record in targets, f"{base}/{name}: missing index link {record}")
            require(any(t.rstrip("/") == "daily" or t.startswith("daily/") for t in targets),
                    f"{base}/{name}: missing daily index")
        hub_targets = {posixpath.normpath(posixpath.join(posixpath.dirname(HUB), p)) for p in links(tree.read(HUB))}
        require(f"{base}/AGENTS.md" in hub_targets, f"{HUB}: missing navigation for {module}")
        errors.extend(check_links(tree, paths + daily + [HUB]))
        previous = tree.git("ls-tree", "HEAD", "--", module, optional=True).split()
        old = previous[2] if len(previous) >= 3 else "absent"
        # The pin is the gitlink in the index in both modes. A child checkout on a
        # feature branch is branch work, not a pointer bump; sidecars describe the pin.
        new = gitlinks[module]
        bumped = old != new
        if bumped and tree.merging():
            # A pin taken as is from any merged branch was bumped, with evidence, there.
            bumped = not any(tree.git("rev-parse", "--verify", f"{head}:{module}", optional=True).strip() == new
                             for head in tree.merge_heads)
        # Legacy adoption with an unchanged pointer requires honest daily review,
        # not a pretend review of an uninitialized child.
        touched = any(tree.changed(p) for p in paths + daily)
        if not bumped and not touched:
            continue
        log = f"{base}/daily/{today}.md"
        logs = today_logs(tree, base, today) or [log]
        text = "".join(tree.read(p) for p in logs)
        require(any(tree.changed(p) and tree.read(p).strip() for p in logs), no_evidence(tree, module, base, today))
        for log in logs:
            if POLICY in tree.read(HUB) or POLICY in tree.before(HUB):
                errors.extend(validate_context(tree, log, module, current=True))
            if TAG_POLICY in tree.read(HUB) or TAG_POLICY in tree.before(HUB):
                errors.extend(validate_tags(tree, log))
        tagged = TAG_POLICY in tree.read(HUB) or TAG_POLICY in tree.before(HUB)
        def declared(marker):
            return any(reviewed(tree, p, marker, module) for p in logs) if tagged else marker in text
        if bumped:
            # A new pin is new code: what MEMORY.md says about the child must be re-checked
            # and written for this version; a declaration alone does not cover it.
            require(tree.changed(f"{base}/MEMORY.md"),
                    f"{module}: the pin moved, so update {base}/MEMORY.md for the new version "
                    "(a 'Memory: reviewed; unchanged.' line is not enough for a moved pin)")
        else:
            require(tree.changed(f"{base}/MEMORY.md") or declared("Memory: reviewed; unchanged.") or declared(INSTALLED),
                    f"{module}: refresh MEMORY.md or record unchanged-memory review")
        if bumped:
            require(old[:12] in text and new[:12] in text, f"{logs[0]}: record {old[:12]} -> {new[:12]}")
            notes = f"{base}/NOTES.md"
            require(tree.changed(notes) and bool(re.search(r"<!-- agent-kit:reviewed-at: " + re.escape(new[:12]) + r"(?:" + re.escape(new[12:]) + r")?\s*-->", tree.read(notes))),
                    f"{notes}: update and review at {new[:12]}")
            for title, name, marker in (("Lessons", "LESSONS.md", "lessons"), ("Decisions", "DECISIONS.md", "decisions")):
                require(tree.changed(f"{base}/{name}") or declared(f"{title}: reviewed; no new {marker}."),
                        f"{module}: review {name} in today's evidence")
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", nargs="?", default=".")
    parser.add_argument("--index", action="store_true")
    args = parser.parse_args()
    try:
        errors = validate(Tree(args.root, args.index))
    except (ValueError, OSError, KeyError, TypeError) as exc:
        errors = [str(exc)]
    for error in errors:
        print(f"fail: knowledge: {error}", file=sys.stderr)
    if not errors:
        print(f"knowledge: passed ({'staged snapshot' if args.index else 'working tree'})")
    return bool(errors)


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))  # check.sh stops it: the git it waits for ends too
    sys.exit(main())
