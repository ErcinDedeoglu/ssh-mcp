"""Install and verify the owned repository's knowledge, independent of submodules."""

import importlib.util
import datetime
import os
import subprocess
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]
(DAILY_PATH, RECORDS, Tree, daily_logs, overlaps, resolve, safe_path) = kit.names("knowledge_layout",
    "DAILY_PATH RECORDS Tree daily_logs overlaps resolve safe_path")
check_links, links = kit.names("knowledge_links", "check_links links")
(POLICY, TAG_POLICY, RULES, render, entry_tag, reviewed, validate_tags, validate_context,
 no_evidence, install_log, today_logs) = kit.names("knowledge_context",
    "POLICY TAG_POLICY RULES render entry_tag reviewed validate_tags validate no_evidence install_log today_logs")
load_projects, owners = kit.names("project_layout", "load owners")
project_knowledge = kit.load("project_knowledge")
managed_block = kit.load("managed_block")

BASE = "memory"
INDEXES = ("AGENTS.md", "MEMORY.md")
RECORD_PATHS = [f"{BASE}/{name}" for name in ("AGENTS.md", *RECORDS)]
OWNED_PATHS = RECORD_PATHS + [f"{BASE}/{name}" for name in ("daily", "lessons", "patterns", "templates")]


def conflicts(path):
    return any(overlaps(owned, path) for owned in OWNED_PATHS)


def managed(text, tag, body, where=None, known=(), generated=None):
    """text with its <tag> block holding body (appended when missing). A line someone added inside the old block
    stays, right after the end marker, and is named (managed_block.py); `known` are other lines the kit writes there."""
    begin, end = f"<!-- agent-kit:{tag}:begin -->", f"<!-- agent-kit:{tag}:end -->"
    if text.count(begin) != text.count(end) or text.count(begin) > 1:
        raise ValueError(f"malformed managed block: {tag}")
    block = begin + "\n" + body.rstrip() + "\n" + end
    if begin in text:
        if text.index(begin) > text.index(end):
            raise ValueError(f"reversed managed block: {tag}")
        a, b = text.index(begin), text.index(end) + len(end)
        lines = managed_block.kept(text[a + len(begin):b - len(end)], body, known, f"{where or 'a file'} ({tag})",
                                   generated)
        return managed_block.after_end(text[:a] + block + text[b:], end, lines, a)
    return project_knowledge.close_chain(text).rstrip() + "\n\n" + block + "\n"  # never inside a last ## Chain


CONF = "tooling/agent-kit/upgrade.conf"


def policy_off(root):
    """upgrade.conf says `context-policy=off` (0, false, no; the last such line counts; `#` starts a note)."""
    path, off = Path(root) / CONF, False
    for line in path.read_text(errors="replace").splitlines() if path.is_file() else []:
        key, eq, value = (part.strip() for part in line.partition("#")[0].partition("="))
        if key == "context-policy" and eq:
            off = value.lower() in ("off", "0", "false", "no")
    return off


def scaffold(root, assets):
    tree = Tree(root)
    off = policy_off(tree.root)

    def managed_here(text, tag, body, where=None, **kw):
        """managed(), but the context-policy block goes into a file that has none only while upgrade.conf allows it
        (G343): a repository that keeps it out of a file says so once there, and a re-add is said."""
        if tag == "context-policy" and f"<!-- agent-kit:{tag}:begin -->" not in text and (tree.root / where).is_file():
            if off:
                print(f"context-policy: kept out of {where} ({CONF} says context-policy=off)")
                return text
            print(f"context-policy: added to {where}, which had none; `context-policy=off` in {CONF} keeps it out")
        return managed(text, tag, body, where, **kw)
    # Validate before writing; this is owned knowledge, never a foreign sidecar.
    data = resolve(tree, discover=True)
    load_projects(tree, data["sidecars"])
    for path in [*tree.modules(), *data["sidecars"].values()]:
        if conflicts(path):
            raise ValueError(f"repository memory overlaps submodule knowledge: {path}")
    paths = ["AGENTS.md", *RECORD_PATHS]
    for path in paths:
        safe_path(tree.root, path)
    writes = {}
    for path in RECORD_PATHS:
        name = Path(path).name
        template = Path(assets) / "repository" / name
        if not (tree.root / path).exists() and template.is_file():
            writes[path] = template.read_text()
    for name in INDEXES:
        path = f"{BASE}/{name}"
        body = "\n".join(f"- [{record}]({record})" for record in ("AGENTS.md", *RECORDS) if record != name)
        body += "\n- [Daily evidence](daily/)\n- [Lesson files](lessons/)\n- [Patterns](patterns/)\n- [Templates](templates/)"
        writes[path] = managed(writes.get(path, tree.read(path)), "repository-index", body, path)
    path = f"{BASE}/AGENTS.md"
    writes[path] = managed_here(writes.get(path, tree.read(path)), "context-policy", RULES, path)
    root_text = tree.read("AGENTS.md")
    chain = re.search(r"^## Chain\s*\n(.*?)(?=^## |\Z)", root_text, re.M | re.S)
    if not chain:
        raise ValueError("AGENTS.md: add a valid ## Chain before installing repository knowledge")
    if "`memory/AGENTS.md`" not in chain.group(1):
        body = chain.group(1).replace("- Down: (none)", "").rstrip() + "\n- Down: `memory/AGENTS.md`\n\n"
        root_text = root_text[:chain.start(1)] + (body + root_text[chain.end(1):]).rstrip("\n") + "\n"
    writes["AGENTS.md"] = root_text
    project_knowledge.scaffold(tree, assets, data["sidecars"], writes, managed_here)
    today = datetime.date.today().isoformat()
    # Adoption is an observed install event, never a fabricated product review.
    if not daily_logs(tree, BASE):
        path = install_log(tree, BASE, today)
        safe_path(tree.root, path)
        writes[path] = f"# {today}\n\n" + render(tree) + f"\n- {entry_tag(tree)} Installed repository knowledge records; product review pending.\n"
    for path, text in writes.items():
        dest = tree.root / path
        if not dest.exists() or dest.read_text() != text:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(text)


def validate(tree, mapping):
    # Standalone submodule tooling is supported. An installed kit cannot opt out
    # by deleting its records from the proposed commit.
    installed = "tooling/agent-kit/check.sh"
    if not any(tree.read(p) or tree.before(p) for p in (installed, "memory/AGENTS.md")):
        return []
    for path in [*tree.modules(), *mapping.values()]:
        if conflicts(path):
            return [f"repository memory overlaps submodule knowledge: {path}"]
    errors = []

    def require(ok, message):
        if not ok:
            errors.append(message)

    daily = daily_logs(tree, BASE)
    for path in RECORD_PATHS:
        require(bool(tree.read(path).strip()), f"{path}: missing/empty repository record")
    require(any(tree.read(p).strip() for p in daily), "memory: missing dated daily log")
    require("`memory/AGENTS.md`" in tree.read("AGENTS.md"), "AGENTS.md: missing repository knowledge chain pointer")
    for name in INDEXES:
        targets = links(tree.read(f"{BASE}/{name}"))
        for record in ("AGENTS.md", *RECORDS):
            if record != name:
                require(record in targets, f"memory/{name}: missing index link {record}")
        for folder in ("daily", "lessons", "patterns", "templates"):
            require(any(t.rstrip("/") == folder for t in targets), f"memory/{name}: missing {folder} index")
    errors.extend(check_links(tree, RECORD_PATHS + daily))

    # Empty folders may be scaffolded before git init. Structural checks still
    # apply, but there is no staged snapshot or previous revision to compare yet.
    if not tree.index and not tree.git("rev-parse", "--is-inside-work-tree", optional=True).strip():
        errors.extend(project_knowledge.validate(tree, mapping, set()))
        return errors

    if tree.git("rev-parse", "--verify", "HEAD", optional=True).strip():
        args = ["diff", "--name-only", "-z", "--no-renames"]
        if tree.index:
            args.append("--cached")
        changed = set(filter(None, tree.git(*args, "HEAD", "--").split("\0")))
    else:
        changed = set(tree.paths)
    new_only = not tree.index and not changed  # nothing but untracked files, if any, differs from HEAD
    if not tree.index:
        changed.update(filter(None, tree.git("ls-files", "--others", "--exclude-standard", "-z").split("\0")))
    # A merge judges only what it changes: a path taken as is from the merged branch was
    # judged, with its evidence, where it was committed.
    # So is a path both sides changed that git merges on its own, with no conflict (G218).
    if tree.merging():
        # merge-tree simulates two parents only. Its result cannot vouch for a resolution of an octopus.
        auto = clean_merge(tree) if len(tree.merge_heads) == 1 else {}
        changed = {p for p in changed if tree.changed(p) and not (p in auto and auto[p] == tree.oid_now(p))}
    projects = load_projects(tree, mapping)
    previous_projects = load_projects(tree, mapping, previous=True)
    found = project_knowledge.validate(tree, mapping, set())  # the records' shape, whatever changed
    errors.extend(found)
    shape = len(errors)
    errors.extend(e for e in project_knowledge.validate(tree, mapping, changed) if e not in found)
    # Do not demand duplicate repository logs for sidecar-only work or generated
    # checker reports. Owned source, docs, config and knowledge changes do count.
    excluded = [*tree.modules(), *mapping.values(), "tooling/agent-kit/log",
                ".dsh/foundry/upgrades", ".dsh/foundry/pending"]
    generated = {"tooling/agent-kit/STATUS.md", "tooling/agent-kit/status.json",
                 "tooling/agent-kit/last-steer.md", "tooling/agent-kit/last.json",
                 "docs/submodules/AGENTS.md", "docs/SUBMODULES.md", ".dsh/foundry/pending.json"}
    relevant = {p for p in changed if p not in generated and not any(p == d or p.startswith(d + "/") for d in excluded)
                and not owners(p, projects) and not owners(p, previous_projects)}
    if relevant:
        today = datetime.date.today().isoformat()
        log = f"memory/daily/{today}.md"
        logs = today_logs(tree, BASE, today) or [log]
        text = "".join(tree.read(p) for p in logs)
        require(any(tree.changed(p) and tree.read(p).strip() for p in logs),
                no_evidence(tree, "repository", BASE, today))
        if POLICY in tree.read("memory/AGENTS.md") or POLICY in tree.before("memory/AGENTS.md"):
            for log in logs:
                errors.extend(validate_context(tree, log, current=True))
                if TAG_POLICY in tree.read("memory/AGENTS.md") or TAG_POLICY in tree.before("memory/AGENTS.md"):
                    errors.extend(validate_tags(tree, log))
            for path in sorted(tree.paths):
                if (path.startswith(("memory/lessons/", "memory/patterns/"))
                        and path.endswith(".md") and tree.changed(path) and tree.read(path).strip()):
                    errors.extend(validate_context(tree, path))
        unreviewed = len(errors)
        for title, name, marker in (("Memory", "MEMORY.md", "unchanged"),
                                    ("Lessons", "LESSONS.md", "no new lessons"),
                                    ("Decisions", "DECISIONS.md", "no new decisions")):
            tagged = TAG_POLICY in tree.read("memory/AGENTS.md") or TAG_POLICY in tree.before("memory/AGENTS.md")
            declaration = f"{title}: reviewed; {marker}."
            require(tree.changed(f"memory/{name}") or (any(reviewed(tree, p, declaration) for p in logs) if tagged else declaration in text),
                    f"repository: review {name} in today's evidence or update the record")
        if len(errors) > unreviewed:
            if tree.merging():
                errors.append("repository: incoming reviews do not count; use a separate stream for the merge review")
            errors.append(f"repository: clear it: python3 tooling/agent-kit/daily.py note --stream "
                          f"{review_stream(tree, today)} --reviewed --stage --note \"<what changed>\" (it declares each "
                          "record you changed updated and the rest reviewed, and stages the log it writes; edit any "
                          "that should change first)")
    if new_only and len(errors) > shape:  # another tool's file is nobody's work: ask once it is staged (G925)
        named = sorted(p for p in changed if p not in generated and not DAILY_PATH.search(p))
        print(f"warn: knowledge: only untracked files differ from HEAD, so no daily note is asked for yet: "
              f"{', '.join(named[:5])}{f' and {len(named) - 5} more' if len(named) > 5 else ''}. Your work? Stage them with "
              "`daily.py note --reviewed --stage`; the commit gate judges both. Not yours? Leave them, or list them in "
              ".git/info/exclude")
        del errors[shape:]
    return errors


def clean_merge(tree):
    """{path: blob id or None} of what git's own merge of HEAD and MERGE_HEAD gives each path it merges without a
    conflict (`git merge-tree --write-tree`, git 2.38 or later); {} when git cannot say."""
    r = subprocess.run(["git", "-C", str(tree.root), "merge-tree", "--write-tree", "-z", "--name-only", "HEAD",
                        tree.merge_heads[0]], env=tree.env, capture_output=True, text=True)
    if r.returncode not in (0, 1) or not r.stdout:
        return {}
    oid, _, rest = r.stdout.partition("\0")
    conflicted = set(rest.split("\0\0", 1)[0].split("\0"))
    merged = {p: e[1] for p, e in tree.tree_oids(oid).items()}
    paths = set(merged) | set(tree.head_oids) | set(tree.merge_oids[0])
    return {p: merged.get(p) for p in paths if p not in conflicted}


def review_stream(tree, today):
    """The stream daily.py would write here: AGENT_KIT_STREAM, agent-kit.stream, this checkout's lane, then the one
    stream log of today already written; else the checkout's branch (daily.branch_stream, G220)."""
    stream = os.environ.get("AGENT_KIT_STREAM") or tree.git("config", "--get", "agent-kit.stream", optional=True).strip()
    if (tree.root / "memory/lanes/lanes.json").is_file():
        lanes = kit.load("lanes")
        try:
            return lanes.lane_stream(lanes.own_key(tree.root), stream)
        except (lanes.LaneError, ValueError):
            pass
    if stream:
        return stream
    names = {Path(p).stem for p in today_logs(tree, BASE, today) if p.startswith(f"{BASE}/daily/{today}/")
             and not Path(p).stem.startswith("kit-install")}  # init's own log is nobody's stream
    names = sorted(n for n in names if not (re.fullmatch(r"(.+)-\d+", n) and re.fullmatch(r"(.+)-\d+", n)[1] in names))
    if len(names) == 1:  # a stream's rollover part `<stream>-2` is the same stream
        return names[0]
    return kit.load("daily").branch_stream(tree.root)[0] if tree.git("rev-parse", "--git-dir", optional=True) \
        else "<stream>"


if __name__ == "__main__":
    try:
        scaffold(sys.argv[1], sys.argv[2])
    except (ValueError, OSError) as exc:
        raise SystemExit(f"fail: repository knowledge: {exc}")
