#!/usr/bin/env python3
"""AGENTS.md chain gate. Fail closed. No network. No opt-out.

Crowd counting lives in agents_chain_lib.py (link parsing, scope and git reads
in agents_chain_*.py beside it) so this entry stays the hook target.
"""
import importlib.util
import signal
import sys
from pathlib import Path

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]
agents_chain_lib = kit.load("agents_chain_lib")
globals().update({k: v for k, v in vars(agents_chain_lib).items() if not k.startswith("_")})  # its names, as import *

def main(argv):
    index_only = "--index" in argv
    agents_chain_lib.INDEX_ONLY = index_only
    guard = None
    if "--guard" in argv:
        i = argv.index("--guard")
        if i + 1 >= len(argv):
            fail("--guard needs a path")
            return 1
        guard = argv[i + 1].replace("\\", "/").lstrip("/")
        if guard.startswith("../") or "/../" in f"/{guard}" or guard == "..":
            fail(f"--guard path escapes the repo: {guard}")
            return 1
    args = []
    skip_next = False
    for i, a in enumerate(argv):
        if skip_next:
            skip_next = False
            continue
        if a in ("--index",):
            continue
        if a in ("--threshold", "--guard"):
            skip_next = True
            continue
        if a.startswith("-"):
            fail(f"unknown flag {a}")
            return 1
        args.append(a)
    if fails:
        return 1
    root = os.path.abspath(args[0] if args else ".")
    if not os.path.isdir(root):
        fail(f"not a directory: {root}")
        return 1
    detect_kit_roots(root)
    load_quality_ignore(root)
    for rel in nested_adapters(root):
        fail(
            f"{rel} is a nested adapter — CLAUDE.md and GEMINI.md exist only at the repo root and must point at AGENTS.md"
        )
    threshold = threshold_from_args(argv)
    if threshold is None:
        return 1

    if guard and (guard == "AGENTS.md" or guard.endswith("/AGENTS.md")):
        ok("chain guard allows AGENTS.md write")
        return 0
    if guard and (skipped_path(guard) or under_submodule(guard, submodule_paths(root))):
        ok("chain guard skips kit/submodule path")
        return 0

    files, subs = collect(root, index_only)
    extra = None
    if guard and not skipped_path(guard) and basename(guard) not in SKIP_FILES and not basename(guard).startswith("."):
        extra = guard
    required, children, agents_dirs, direct_files, child_dirs = chain_tree(files, subs, threshold, extra)

    def on_guard_path(rel):
        if not guard:
            return True
        gdir = dirname(guard)
        while True:
            if rel == gdir:
                return True
            if gdir == "":
                return False
            gdir = dirname(gdir)

    reported = False
    for rel in sorted(required, key=lambda p: (p.count("/"), p)):
        if rel == "":
            continue
        if not on_guard_path(rel):
            continue
        if rel in agents_dirs:
            continue
        n = crowd_of(rel, direct_files, child_dirs)
        if n < threshold:
            continue
        reported = True
        folder = rel + "/"
        disk = agents_rel(rel)
        disk_path = os.path.join(root, disk)
        parent = parent_of(rel, required)
        fix = expected_fix(rel, parent, children.get(rel, []))
        if os.path.isfile(disk_path) and ignored(root, disk):
            fail(f"forgotten AGENTS.md: {folder} (crowd {n} ≥ {threshold}) — {disk} is gitignored and does not count")
        elif os.path.isfile(disk_path) and index_only:
            fail(f"forgotten AGENTS.md: {folder} (crowd {n} ≥ {threshold}) — {disk} is not in the index; git add it")
        else:
            fail(f"forgotten AGENTS.md: {folder} (crowd {n} ≥ {threshold})")
        fail(f"fix: create {disk} with:")
        for line in fix:
            fail(f"fix: {line}")
        if parent is not None and parent in agents_dirs:
            down = rel_link(parent, disk)
            where = agents_rel(parent)
            fail(f"fix: in {where} ## Chain add: - Down: `{down}`")
        elif parent not in (None, "") and parent not in agents_dirs:
            fail(f"fix: {parent}/ is also missing AGENTS.md — link Down after that file exists")
        else:
            where = "AGENTS.md"
            down = rel_link("", disk)
            if os.path.isfile(os.path.join(root, "AGENTS.md")):
                fail(f"fix: in {where} ## Chain add: - Down: `{down}`")

    if reported:
        fail("fix: what to write in it: read tooling/agent-kit/prompts/INIT-AGENTS.prompt and follow it now")

    if "" not in agents_dirs:
        root_disk = os.path.join(root, "AGENTS.md")
        if os.path.isfile(root_disk) and ignored(root, "AGENTS.md"):
            fail("forgotten AGENTS.md: / (root) — AGENTS.md is gitignored and does not count")
        elif os.path.isfile(root_disk) and index_only:
            fail("forgotten AGENTS.md: / (root) — AGENTS.md is not in the index; git add it")
        else:
            fail("forgotten AGENTS.md: / (root)")
        fail("fix: create AGENTS.md with:")
        for line in expected_fix("", None, children.get("", [])):
            fail(f"fix: {line}")

    if guard:
        if reported or fails:
            return 1
        ok("chain guard")
        return 0

    for rel in sorted(required, key=lambda p: (p.count("/"), p)):
        disk = agents_rel(rel)
        if rel not in agents_dirs:
            continue
        text = read_agents(root, rel)
        if text is None:
            fail(f"broken chain: {disk} is in the tree but not readable")
            continue
        parsed = parse_chain(text)
        expect_children = children.get(rel, [])
        fix = expected_fix(rel, parent_of(rel, required) if rel else None, expect_children)
        if rel == "":
            fix = expected_fix("", None, expect_children)
        if parsed is None:
            fail(f"broken chain: {disk} has no ## Chain section")
            fail(f"fix: add to {disk}:")
            for line in fix:
                fail(f"fix: {line}")
            continue
        if parsed.get("error"):
            fail(f"broken chain: {disk} {parsed['error']}")
            continue
        for bad in parsed["illegal"]:
            fail(f"broken chain: {disk} illegal line `{bad}` — use `- Up: \\`path\\`` or `- Down: \\`path\\``")
        if parsed["up"] is None:
            fail(f"broken up: {disk} missing Up — expected `{fix[1]}`")
        elif rel == "" and parsed["up"] != "(root)":
            fail(f"broken up: {disk} Up is `{parsed['up']}` but root must be `- Up: (root)`")
        elif rel != "" and parsed["up"] == "(root)":
            parent = parent_of(rel, required)
            fail(f"broken up: {disk} Up is (root) but nearest chain parent is `{rel_link(rel, agents_rel(parent))}`")
        elif rel != "":
            parent = parent_of(rel, required)
            got = resolve_link(rel, parsed["up"])
            want = agents_rel(parent)
            if got != want:
                shown = parsed["up"]
                fail(f"broken up: {disk} Up `{shown}` does not resolve to {want} (nearest chain parent)")
                fail(f"fix: set `- Up: `{rel_link(rel, want)}`` in {disk}")
        expect = {agents_rel(c) for c in expect_children}
        if not expect_children:
            if parsed["downs"] and parsed["none"]:
                fail(f"broken down: {disk} mixes `- Down: (none)` with child links")
            elif parsed["downs"] or not parsed["none"]:
                fail(f"broken down: {disk} has no chain children — need exactly `- Down: (none)`")
        else:
            if parsed["none"]:
                fail(f"broken down: {disk} says `- Down: (none)` but chain children exist")
            got_set = set()
            for link in parsed["downs"]:
                target = resolve_link(rel, link)
                if target not in expect:
                    fail(f"broken down: {disk} lists `- Down: `{link}`` which is not a chain child")
                else:
                    got_set.add(target)
            for missing in sorted(expect - got_set):
                fail(f"broken down: {disk} missing `- Down: `{rel_link(rel, missing)}``")

    check_copies(root, required, agents_dirs, index_only)

    if fails:
        fail("AGENTS.md chain broken — forgotten folder or broken up/down link. No opt-out (--no-verify, trivial.md, and env vars do not skip this).")
        return 1
    ok("AGENTS.md chain")
    return 0


def check_copies(root, required, agents_dirs, index_only):
    """Refuse a nested AGENTS.md that says nothing of its own (agents_chain_links.copies). An exact copy is refused
    wherever it is; a copy but for its path, or an unfilled placeholder, when this change writes it: older kits let
    those in, so the ones already committed are only named."""
    texts = {}
    for rel in required:
        # Generated sidecar indexes share navigation, not product rules.
        if rel == "" or rel not in agents_dirs or rel in agents_chain_lib.sidecar_roots or rel == "docs/submodules":
            continue
        text = read_agents(root, rel)
        if text is not None:
            texts[rel] = text
    found = copies(texts)
    written = changed(root, index_only) if found else None
    old = []
    for rel, why in sorted(found.items()):
        disk = agents_rel(rel)
        if why != "copy" and written is not None and disk not in written:
            old.append(disk)
            continue
        if why == "placeholder":
            fail(f"{disk} is a placeholder nobody filled in: it has no line of its own")
        else:
            fail(f"{disk} is a template stamp: every line is boilerplate shared by {BOILERPLATE_HITS}+ nested AGENTS.md"
                 + (" but for the folder's own path" if why == "path" else ""))
        fail(f"fix: write one line in {disk} that is true only for {rel}/ (what it holds, or what never to do there), "
             + ("in place of the placeholder" if why == "placeholder" else "and drop the copied lines; keep ## Chain"))
    if old:
        print(f"note: {len(old)} committed AGENTS.md say nothing of their own (a copy but for the path, or an unfilled "
              f"placeholder); fill each in when you next change it: {', '.join(old[:3])}{' ...' if len(old) > 3 else ''}")


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))  # check.sh stops it: the git it waits for ends too
    try:
        sys.exit(main(sys.argv[1:]))
    except RuntimeError as e:  # the staged reader failed closed: never judge a partial file
        print(f"fail: AGENTS.md chain: could not read the staged snapshot: {e}", file=sys.stderr)
        sys.exit(1)
