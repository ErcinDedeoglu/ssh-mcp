"""Checkout provenance for knowledge; verification never implies integration."""

import importlib.util
from pathlib import Path
import argparse
import difflib
import re
import sys
from urllib.parse import quote, unquote

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]
DATE, Tree, daily_logs = kit.names("knowledge_layout", "DATE Tree daily_logs")

BEGIN = "<!-- agent-kit:context:begin -->"
END = "<!-- agent-kit:context:end -->"
POLICY = "<!-- agent-kit:context-policy:v1 -->"
TAG_POLICY = "<!-- agent-kit:entry-tags:v1 -->"
RULES = """<!-- agent-kit:context-policy:v1 -->
<!-- agent-kit:entry-tags:v1 -->
## Evidence scope

Before writing knowledge, record checkout context using
`python3 tooling/agent-kit/knowledge_context.py .` (add `--project <id>` or `--module <path>` for the owner).
Append its context block to today's evidence; it prints only, never edits records.
Keep a separate block per session/revision. New or revised lesson/pattern bodies
also carry a context block. Entries in NOTES/RUNBOOK/DECISIONS/STEERS/HISTORY cite
their owning daily context or include their own block; indexes retain scope labels.
Default: checkout-scoped, verification not recorded, integration unknown, deployment unknown.
Describe checks actually observed in Verification; tests, commits, review stamps and
branch names do not establish a merge or deployment. Target stays unknown unless
the user or repository evidence identifies it; a remote default is only a candidate.
Integration is unknown | not-merged | merged. A merged claim requires an explicit
Target ref and Integration-evidence commit reachable from that ref; inspect the
target content too (squash/cherry-pick may change SHAs). This is local-ref evidence,
not proof the remote is current, the feature is present, or production was deployed.
Deployment claims require separate environment/release evidence, never ancestry alone.
Child-revision is the child snapshot reviewed, not proof of upstream or parent-trunk
integration. Integration/Target in this block refer to the parent repository.
Record child-upstream claims separately with repository/ref/evidence.
Legacy records lacking context have unknown scope/integration; preserve, then recheck
before reuse. Do not rewrite history or assume records copied across branches apply.
Scope reusable requires a reason in the evidence body; feature-specific facts remain
checkout-scoped until applicability is rechecked. Approval/promotion does not merge code.
Prefix new daily bullets (including review markers) with branch/revision tags from
`knowledge_context.py . --entry-tag`. Storage is per owner, date and work stream
(`daily/<date>/<stream>.md`, written by `tooling/agent-kit/daily.py note`), never per
session. Coordinate index writes; re-read a file before modifying it.
"""


# What each refusal says is accepted, with a line that passes (G204).
MERGED_NEEDS = '"Target: <branch or refs/...>" and "Integration-evidence: <full commit SHA reachable from it>"'
WHY = {
    "Scope": 'Scope must be checkout or reusable (reusable with a reason in the evidence body), e.g. "Scope: checkout"',
    "Integration": ('Integration must be unknown, not-merged or merged, e.g. "Integration: unknown" (merged also needs '
                    + MERGED_NEEDS + ")"),
    "merged": "merged needs a commit reachable from explicit Target: " + MERGED_NEEDS,
    "Deployment": ('deployment requires separate Deployment-evidence: keep "Deployment: unknown", or add a line '
                   '"Deployment-evidence: <the release, environment or deploy record that shows it>"'),
}

# The line of a log the kit's scaffold writes for records it made or refreshed. It claims no review, and the gate asks
# for none of the change that adds it: an install or upgrade has nobody to give one (G910, #770).
INSTALLED = "The kit installed or refreshed its parts of these records; no work was reviewed."



def install_log(tree, base, day):
    """Where the scaffold writes that line: DAY's `kit-install` stream; its next part (`-2`, ...) once that is committed,
    since a log is never appended to."""
    n = 1
    while True:
        path = f"{base}/daily/{day}/kit-install{'' if n == 1 else f'-{n}'}.md"
        if not (tree.root / path).exists() or tree.changed(path):
            return path
        n += 1


def render(tree, module=None, project=None):
    if module and project:
        raise ValueError("choose project or submodule ownership, not both")
    if project:
        resolve = kit.load("knowledge_layout").resolve
        load = kit.load("project_layout").load
        if project not in load(tree, resolve(tree)["sidecars"]):
            raise ValueError(f"not a mapped project: {project}")
    branch = tree.git("symbolic-ref", "--short", "-q", "HEAD", optional=True).strip() or "detached"
    head = tree.git("rev-parse", "--verify", "HEAD", optional=True).strip() or "unborn"
    rows = [BEGIN, f"Branch: {branch}", f"Revision: {head}",
            "Scope: checkout", "Verification: not-recorded", "Integration: unknown",
            "Target: unknown", "Integration-evidence: none", "Deployment: unknown"]
    if project:
        rows.append(f"Owner: project:{project}")
    elif module:
        rows.append(f"Owner: submodule:{module}")
    else:
        rows.append("Owner: repository")
    if module:
        if module not in tree.modules():
            raise ValueError(f"not a registered submodule: {module}")
        # The child snapshot is the pin (the gitlink in the index) in both modes, so
        # evidence written while the checkout sits on a branch matches the commit gate.
        child = tree.entries.get(module, ("", "unknown"))[1]
        rows.append(f"Child-revision: {child}")
    return "\n".join([*rows, END]) + "\n"


def validate(tree, path, module=None, current=False, project=None):
    text = tree.read(path)
    blocks = re.findall(re.escape(BEGIN) + r"\n(.*?)" + re.escape(END), text, re.S)
    errors = []
    if not blocks or text.count(BEGIN) != len(blocks) or text.count(END) != len(blocks):
        return [f"{path}: missing/malformed checkout context; run knowledge_context.py"]
    matched = False
    owned = False
    expected = dict(line.split(": ", 1) for line in render(tree, module, project).splitlines() if ": " in line)
    for block in blocks:
        rows = [line.split(": ", 1) for line in block.strip().splitlines()]
        if any(len(row) != 2 for row in rows) or len({row[0] for row in rows}) != len(rows):
            errors.append(f"{path}: malformed/duplicate context fields")
            continue
        fields = dict(rows)
        if "Owner" not in fields:
            # Preserve old context; it cannot satisfy the new current-owner check.
            continue
        missing = [key for key in expected if not fields.get(key) or "{{" in fields[key]]
        if missing:
            errors.append(f"{path}: incomplete context fields: {', '.join(missing)} (knowledge_context.py prints a "
                          "complete block; e.g. " + ", ".join(f'"{k}: {expected[k]}"' for k in missing) + ")")
            continue
        if fields["Scope"] not in {"checkout", "reusable"}:
            errors.append(f"{path}: {WHY['Scope']}")
        if fields["Integration"] not in {"unknown", "not-merged", "merged"}:
            errors.append(f"{path}: {WHY['Integration']}")
        if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}|unborn", fields["Revision"]):
            errors.append(f"{path}: Revision must be a full SHA or unborn")
        if module and not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", fields["Child-revision"]):
            errors.append(f"{path}: Child-revision must be a full SHA")
        if fields["Integration"] == "merged":
            target, evidence = fields["Target"], fields["Integration-evidence"]
            # Prefix refs so input cannot be interpreted as Git options/revision syntax.
            ref = target if target.startswith("refs/") else "refs/heads/" + target
            valid_ref = bool(re.fullmatch(r"refs/[A-Za-z0-9_./-]+", ref)) and ".." not in ref
            valid_sha = bool(re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", evidence))
            target_sha = tree.git("rev-parse", "--verify", ref + "^{commit}", optional=True).strip() if valid_ref else ""
            ancestor = tree.git("merge-base", evidence, target_sha, optional=True).strip() if target_sha and valid_sha else ""
            if not valid_sha or ancestor != evidence:
                errors.append(f"{path}: {WHY['merged']}")
        if fields["Deployment"] != "unknown" and fields.get("Deployment-evidence", "").strip() in {"", "none", "unknown"}:
            errors.append(f"{path}: {WHY['Deployment']}")
        if "Owner" in expected and fields.get("Owner") != expected["Owner"]:
            errors.append(f"{path}: context belongs to another project/integration")
        owned |= fields.get("Owner") == expected.get("Owner")
        keys = ["Branch", "Revision", "Owner"] + (["Child-revision"] if module else [])
        matched |= all(fields[key] == expected[key] for key in keys)
    if current and not matched:
        errors.append(f"{path}: context does not match current parent checkout/child snapshot")
    if not owned:
        errors.append(f"{path}: missing owning repository/project/integration context")
    return errors


def entry_tag(tree):
    fields = dict(line.split(": ", 1) for line in render(tree).splitlines() if ": " in line)
    return f"[branch: {quote(fields['Branch'], safe='/._-')}] [rev: {fields['Revision'][:12]}]"


def is_log(path, *texts):
    """Whether the daily file PATH is a log, not a document kept beside the logs (G997): a dated file, or one of TEXTS (now,
    at HEAD) has the date as its title, a context block or a tagged bullet."""
    return bool(DATE.fullmatch(Path(path).stem)) or any(re.search(
        r"\A\s*# \d{4}-\d\d-\d\d\b|^<!-- agent-kit:context:|^- \[branch: [^\]]+\] \[rev: ", t, re.M) for t in texts)


def today_logs(tree, base, day):
    """Today's changed, nonempty evidence: the dated file and/or any stream file of that date, never a document there."""
    candidates = [f"{base}/daily/{day}.md"] + [p for p in daily_logs(tree, base) if p.startswith(f"{base}/daily/{day}/")]
    return [p for p in candidates if tree.read(p).strip() and tree.changed(p) and is_log(p, tree.read(p), tree.before(p))]


def fenced(lines):
    """The numbers of LINES inside closed code fences: code, never a log's bullets."""
    inside, start, mark = set(), None, ""
    for i, line in enumerate(lines):
        found = re.match(r"\s*(`{3,}|~{3,})(.*)", line)
        if found and start is None:
            start, mark = i, found[1]
        elif found and found[1].startswith(mark) and not found[2].strip():
            inside.update(range(start, i + 1))
            start = None
    return inside


def validate_tags(tree, path):
    """Only new daily bullets need tags; do not rewrite legacy evidence, nor code."""
    before, after = tree.before(path).splitlines(), tree.read(path).splitlines()
    code = fenced(after)
    after = ["" if i in code else line for i, line in enumerate(after)]
    added = []
    for op, _, _, start, end in difflib.SequenceMatcher(a=before, b=after, autojunk=False).get_opcodes():
        if op in {"insert", "replace"}:
            added.extend(after[start:end])
    contexts = []
    for block in re.findall(re.escape(BEGIN) + r"\n(.*?)" + re.escape(END), tree.read(path), re.S):
        fields = dict(line.split(": ", 1) for line in block.strip().splitlines() if ": " in line)
        contexts.append((fields.get("Branch"), fields.get("Revision", "")))
    errors = []
    for line in added:
        if not re.match(r"^\s*- ", line):
            continue
        match = re.match(r"^\s*- \[branch: ([^\]]+)\] \[rev: ([0-9a-f]{12,64}|unborn)\] .+", line)
        if not match or not any(branch == unquote(match[1]) and revision.startswith(match[2]) for branch, revision in contexts):
            errors.append(f"{path}: new daily bullet needs branch/revision tags matching its context")
    return errors


def reviewed(tree, path, marker, module=None):
    """A new review needs the checkout tag and, for a module, the enclosing pin."""
    expected = f"- {entry_tag(tree)} {marker}"
    before, after = tree.before(path).splitlines(), tree.read(path).splitlines()
    added = {i for op, _, _, start, end in difflib.SequenceMatcher(a=before, b=after, autojunk=False).get_opcodes()
             if op in {"insert", "replace"} for i in range(start, end) if after[i].strip() == expected}
    if not module or not added:
        return bool(added)
    fields, matches = kit.names("daily_context_blocks", "fields matches")
    current = fields(render(tree, module))
    code = fenced(after)
    start, active = None, False
    for i, line in enumerate(after):
        if i in code:
            continue
        if line == BEGIN:
            start, active = i + 1, False
        elif line == END and start is not None:
            active = matches("\n".join(after[start:i]), current)
            start = None
        elif active and i in added:
            return True
    return False


def no_evidence(tree, scope, base, day):
    """The refusal for a scope without today's evidence. Checking the index, a log of today's written in the working
    tree but not staged is named with the command that stages it; otherwise it asks for the evidence."""
    if tree.index:
        folder = tree.root / base / "daily"
        for f in [folder / f"{day}.md", *sorted((folder / day).glob("*.md"))]:
            rel = str(f.relative_to(tree.root))
            text = f.read_bytes().decode("utf-8", errors="replace") if f.is_file() else ""
            if text.strip() and text != tree.read(rel) and is_log(rel, text):
                return (f"{scope}: today's daily log is written but not staged: git add {rel} "
                        "(daily.py note --stage stages it as it writes)")
    return f"{scope}: update today's daily evidence: {base}/daily/{day}.md or {base}/daily/{day}/<stream>.md"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", nargs="?", default=".")
    parser.add_argument("--module")
    parser.add_argument("--project")
    parser.add_argument("--entry-tag", action="store_true")
    parser.add_argument("--index", action="store_true")
    args = parser.parse_args()
    try:
        tree = Tree(args.root, args.index)
        context = render(tree, args.module, args.project)
        print(entry_tag(tree) if args.entry_tag else context, end="\n" if args.entry_tag else "")
    except (ValueError, OSError) as exc:
        raise SystemExit(str(exc))
