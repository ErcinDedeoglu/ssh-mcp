"""The standing rules' move out of an AGENTS.md laid out as kits before 1.14 wrote it (standing_rules.py's migrate,
preflight and render).

Kits up to 1.13 wrote the tracked rules as plain text: K1 and K2 in the agent-kit:execution block, K3 as MUST 2, K4
and K5 as the Boundaries' Ask first and Never lists, K7 and K8 as clauses of Memory loop 1. adopt() takes that text
out, leaves the rest word for word (MUST 1, 3, 4, 5, Memory loop 2-4, Memory loop 1's other clauses, every line of
the repository's own) and puts a "## Standing rules" section with the rules block where the execution block was:
- the MUST preamble's "enforce 1–2" names MUST 1 and K3, the rest of its sentence unchanged;
- the MUST item holding the kit's check.sh rule (any wording it shipped, wherever the repository moved it; else
  MUST 2) becomes a pointer to K3, so the items after it keep their numbers;
- Memory loop 1's capture clause and its merge clause become a pointer to the rules that carry them (K7, and K8
  when there was a merge clause);
- the Ask first and Never lists go, in any shape standing_rules_lists.py knows, and the Boundaries heading with them
  once nothing else is under it.
The section goes after the MUST items that follow the execution block, so they stay MUST's.
A tracked rule's old text is the kit's when it matches a wording the kit shipped for that id (kit-block-history.txt's
`K<n>:` rows, managed_block.digest of the text) or the kit's current text; any other text is the repository's own,
an overlap that migrate moves into repo-rules.jsonl as an override of that id, and that init refuses to replace.
A file without the execution block was laid out by no kit before 1.14 (every one wrote it): nothing in it is a tracked
rule, and adopt leaves it as written (#631). A MUST item that cites K3 by id is a pointer, not an edited K3 (#636).
"""

import importlib.util
import json
import os
from pathlib import Path
import re
import sys

_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]
managed_block = kit.load("managed_block")
lists = kit.load("standing_rules_lists")
section, item_end, in_blocks, joined = lists.section, lists.item_end, lists.in_blocks, lists.joined

EXEC_BEGIN, EXEC_END = "<!-- agent-kit:execution:begin -->", "<!-- agent-kit:execution:end -->"
SECTION = "## Standing rules"
POINTER = "See K3 in the standing rules."  # after the number of the MUST item K3 was
CAPTURE = "Capture: {} in the standing rules."
CITES_K3 = re.compile(r"\bK3\b")
CAPTURED = re.compile(r"^(?:1\.|[-*+])\s+Capture: K7(?: and K8)? in the standing rules\.")
FIRST = re.compile(r"^((?:1\.|[-*+])\s+)Capture\b")  # Memory loop 1, numbered or a bullet
BULLET = re.compile(r"^[-*+]\s+")
PREAMBLE = re.compile(r"\benforce 1\s*[–-]\s*2\b")
PREAMBLE_NEW = "enforce MUST 1 and K3"
LABEL = re.compile(r"^(?:[-*+]\s+)?K([0-9]+)\.\s+")
OLD_NUMBER = {"6": "K1", "7": "K2"}  # the execution block's items before they carried the kit's labels
NUMBER = re.compile(r"^[0-9]+\.\s+")
SLOT = "\0standing-rules\0"


def digest(text):
    return managed_block.digest(text)


def shipped():
    """{id: {digest}}: every wording the kit shipped for a tracked rule (kit-block-history.txt's `K<n>:` rows)."""
    path = Path(os.environ.get("AGENT_KIT_BLOCK_HISTORY") or managed_block.HISTORY)
    out = {}
    try:
        rows = path.read_text().splitlines()
    except OSError:
        return out
    for row in rows:
        head, _, rest = row.partition(":")
        if re.fullmatch(r"K[0-9]+", head):
            out.setdefault(head, set()).update(rest.split())
    return out


def split_capture(item):
    """Memory loop 1 as (capture clause, merge clause or None, the rest): the capture clause is its first sentence,
    the merge clause the `;` clause of the rest that speaks of rebasing."""
    m = re.match(r"(Capture\b.*?\.)(?=\s|$)\s*(.*)$", item, re.S)
    capture, rest = (m.group(1), m.group(2)) if m else (item, "")
    clauses = rest.split("; ") if rest else []
    at = next((i for i, c in enumerate(clauses) if "rebase" in c.lower()), None)
    if at is None:
        return capture, None, rest
    merge = clauses.pop(at).rstrip()
    end = "." if merge.endswith(".") else ""
    merge = merge.rstrip(".")
    if clauses and at == len(clauses) and end and not clauses[-1].endswith("."):
        clauses[-1] += end
    return capture, merge, "; ".join(clauses)


def classify(line, known):
    label = LABEL.match(line.strip())
    number = re.match(r"^([0-9]+)\.\s+", line.strip())
    d = digest(line)
    for rid in ("K1", "K2"):
        if d in known.get(rid, ()):
            return rid
    if label:
        return "K" + label.group(1)
    if number and number.group(1) in OLD_NUMBER:
        return OLD_NUMBER[number.group(1)]
    return None


def adopt(text, known=None):
    """(text in the new layout, {id: the tracked rule's old text}) for an AGENTS.md; a file already adopted comes
    back unchanged, with nothing found."""
    known = shipped() if known is None else known
    lines = text.split("\n")
    found = {}
    if not any(line.strip() == EXEC_BEGIN for line in lines):
        # No kit before 1.14 laid this file out (each wrote the execution block): its lists and MUST items are the
        # repository's own, never an edited kit rule (#631).
        return place(lines, False), found
    # K1, K2: the execution block; a line of the repository's own in it stays where the block was.
    try:
        a = next(i for i, line in enumerate(lines) if line.strip() == EXEC_BEGIN)
        b = next(i for i in range(a + 1, len(lines)) if lines[i].strip() == EXEC_END)
    except StopIteration:
        a = b = None
    keep = []
    if a is not None:
        for line in lines[a + 1:b]:
            rid = classify(line, known) if line.strip() else None
            if rid in ("K1", "K2") and rid not in found:
                found[rid] = managed_block.norm(line)
            elif line.strip():
                keep.append(line)
        lines[a:b + 1] = [SLOT, *keep]
    # K3: MUST 2; the preamble names MUST 1 and K3.
    s, e = section(lines, "## MUST")
    if s is not None:
        blocked = in_blocks(lines)
        for i in range(s + 1, e):
            if i not in blocked and not re.match(r"^\s*[0-9]+\.\s", lines[i]) and PREAMBLE.search(lines[i]):
                lines[i] = PREAMBLE.sub(PREAMBLE_NEW, lines[i], count=1)
                break
        numbered = any(i not in blocked and NUMBER.match(lines[i]) for i in range(s + 1, e))
        mark = NUMBER if numbered else BULLET  # a MUST list of bullets (`## MUST - Always`) has no MUST 2
        items = [i for i in range(s + 1, e) if i not in blocked and mark.match(lines[i])]
        text = {i: mark.sub("", joined(lines[i:item_end(lines, i)])) for i in items}
        if not any(CITES_K3.search(v) for v in text.values()):  # adopted already: an item cites K3 by id (#636)
            # The kit's check.sh rule wherever the repository moved it; else MUST 2 (the item naming check.sh in a
            # list of bullets), the repository's own wording.
            at = next((i for i in items if digest(text[i]) in known.get("K3", ())), None)
            own = (lambda i: re.match(r"2\.\s", lines[i])) if numbered else (lambda i: "check.sh" in text[i])
            at = at if at is not None else next((i for i in items if own(i)), None)
            if at is not None:
                found["K3"] = text[at]
                lines[at:item_end(lines, at)] = [mark.match(lines[at]).group(0) + POINTER]
    # K4, K5: the Boundaries lists (standing_rules_lists.py).
    lists.boundaries(lines, found, SLOT)
    # K7, K8: Memory loop 1.
    s, e = section(lines, "## Memory loop")
    if s is not None:
        blocked = in_blocks(lines)
        one = next((i for i in range(s + 1, e) if i not in blocked and FIRST.match(lines[i])), None)
        if one is not None and not CAPTURED.match(lines[one]):  # any pointer form is adopted already
            j = item_end(lines, one)
            lead = FIRST.match(lines[one]).group(1)
            capture, merge, rest = split_capture(re.sub(r"^(?:1\.|[-*+])\s+", "", joined(lines[one:j])))
            found["K7"] = capture
            if merge:
                found["K8"] = merge
            lines[one:j] = [lead + CAPTURE.format("K7 and K8" if merge else "K7") + (" " + rest if rest else "")]
    return place(lines, bool(found), len(keep)), found


def place(lines, moved, kept=0):
    """Put the rules section in the first slot (after MUST when none, at the end without MUST), once; KEPT lines of
    the repository's own, from inside the execution block, follow the slot and stay after the section."""
    has_block = any(line.strip() == "<!-- agent-kit:rules:begin -->" for line in lines)
    s, e = section(lines, "## MUST")
    if SLOT in lines and s is not None and s < lines.index(SLOT) < e and any(
            NUMBER.match(line) or BULLET.match(line) for line in lines[lines.index(SLOT) + 1 + kept:e]):
        # MUST items after the execution block stay MUST's: the section goes after the last of them
        del lines[lines.index(SLOT)]
        at = e - 1
        lines[at:at] = [SLOT, ""] if at < len(lines) else ["", SLOT]
    if SLOT not in lines and moved and not has_block:
        s, e = section(lines, "## MUST")
        at = e if s is not None else len(lines)
        lines[at:at] = [SLOT, ""] if at < len(lines) else ["", SLOT]
    out = []
    for line in lines:
        if line != SLOT:
            out.append(line)
        elif not has_block:
            has_block = True
            while out and not out[-1].strip():
                out.pop()
            out += ["", SECTION, "", "<!-- agent-kit:rules:begin -->", "<!-- agent-kit:rules:end -->", ""]
    text = "\n".join(out)
    text = re.sub(r"(<!-- agent-kit:rules:end -->\n)\n+", r"\1\n", text)
    return text.lstrip("\n") if text.startswith("\n" + SECTION) else text


def unmigrated(root, rules):
    """[(id, text)]: each tracked rule whose old text in ROOT's AGENTS.md is not one the kit shipped and has no
    override yet."""
    path = Path(root) / "AGENTS.md"
    if not path.is_file():
        return []
    known = shipped()
    found = adopt(path.read_text(), known)[1]
    kit_text = {e["id"]: e.get("rule") for _, e in rules.kit}
    over = rules.overrides()
    return [(rid, text) for rid, text in found.items()
            if rid not in over and text != kit_text.get(rid) and digest(text) not in known.get(rid, ())]


def stop_message(root, left):
    me = Path(__file__).resolve().with_name("standing_rules.py")
    rows = "\n".join(f"- {rid}: {text}" for rid, text in left)
    return (f"AGENTS.md holds rules the repository changed from the kit's text, not yet moved into its own "
            f"tooling/agent-kit/repo-rules.jsonl:\n{rows}\nRun `python3 {me} migrate {Path(root).resolve()}` "
            f"(it moves each into repo-rules.jsonl as an override of that id, so it keeps its meaning), then run init "
            f"again. Nothing was changed.")


def migrate(root):
    """Create repo-rules.jsonl from the template when an override is due, append the overrides; the report."""
    rules_mod = kit.load("standing_rules")
    root = Path(root)
    rules = rules_mod.Rules(root, rules_mod.asset("rules.jsonl"))
    if rules.errors:
        raise ValueError("; ".join(rules.errors))
    left = unmigrated(root, rules)
    asks = contradicted(root, rules, left) + dropped(root, rules, left)
    if not left:
        return "\n".join(["standing rules: nothing to migrate: AGENTS.md holds no tracked rule the repository "
                          "changed (the kit's text applies)", *asks])
    path, out = root / rules_mod.REPO_FILE, []
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(rules_mod.asset(rules_mod.TEMPLATE).read_text())
        out.append(f"standing rules: created {rules_mod.REPO_FILE} from the kit's template")
    text = path.read_text()
    if text and not text.endswith("\n"):
        text += "\n"
    for rid, rule in left:
        text += json.dumps({"id": rid, "rule": rule}, ensure_ascii=False) + "\n"
        out.append(f"standing rules: {rid} keeps this repository's text, now an override in {rules_mod.REPO_FILE}: "
                   f"{rule}")
    path.write_text(text)
    if "docs/EXECUTION.md" not in rules_mod.Rules(root, rules.kit_path).body():  # check-instruction-files.sh
        out.append(f"standing rules: check.sh will refuse this: no rule names docs/EXECUTION.md now. Before you commit, "
                   f"name it in {rules_mod.REPO_FILE}'s K1 (a person approves the wording)")
    # SKILL.md 6i: the override stays through init, which moves the old layout's text into the pointer block
    out.append(f"standing rules: to take the kit's text instead, run init first with the override in place, then "
               f"delete its line from {rules_mod.REPO_FILE} and run `{rules_mod.RENDER}` (deleted before init, init "
               f"stops: AGENTS.md still holds this repository's text in the earlier layout)")
    return "\n".join(out + asks)


# Ask-first items a kit's K4 once carried (its Boundaries list, before 1.14) that today's K4 no longer asks first
# before, each as the old text named it (G385): an upgrade from such a text drops them unless a person keeps them.
DROPPED = (("New dependencies", "new dependencies"), ("CI", "CI changes"),
           ("Promoting a lesson into this file", "promoting a lesson into AGENTS.md"),
           ("Adding, removing, or bumping a submodule", "adding, removing or bumping a submodule"))


def dropped(root, rules, left):
    """A line naming each Ask-first item AGENTS.md's K4, a text the kit shipped, asked first before and today's K4
    does not, with the repository's next R rule that keeps them (an addition, so K4 still tracks the kit), for a
    person to decide; [] when the repository's K4 is its own."""
    if "K4" in rules.overrides() or any(rid == "K4" for rid, _ in left):
        return []
    path = Path(root) / "AGENTS.md"
    old = adopt(path.read_text(), shipped())[1].get("K4") if path.is_file() else None
    items = [(said, plain) for said, plain in DROPPED
             if old and re.search(rf"(?:^|[:;]\s*){re.escape(said)}(?=[;,.]|$)", old)]
    if not items:
        return []
    keep = json.dumps({"id": next_r(rules), "rule": f"Also ask first before: {', '.join(p for _, p in items)}."},
                      ensure_ascii=False)
    repo = kit.load("standing_rules").REPO_FILE
    return [f"standing rules: K4 no longer asks first before {'; '.join(s for s, _ in items)} (AGENTS.md's Ask-first "
            f"list, a text an earlier kit shipped, did); the kit's K4 applies from this upgrade on. Whether they stay "
            f"asked first, a person decides: to keep them, add this line to {repo} (a person approves it), then run "
            f"`{kit.load('standing_rules').RENDER}`: {keep}"]


def next_r(rules):
    """The repository's next free R id: an addition of its own is an R rule, so K4 keeps tracking the kit (#644)."""
    taken = [int(e["id"][1:]) for _, e in rules.repo if re.fullmatch(r"R[0-9]+", e["id"])]
    return f"R{max(taken, default=0) + 1}"


def contradicted(root, rules, left):
    """A line for each Ask-first list AGENTS.md keeps of its own after adopt while K4 has the kit's text."""
    if "K4" in rules.overrides() or any(rid == "K4" for rid, _ in left):
        return []
    path = Path(root) / "AGENTS.md"
    kept = lists.kept_asks(adopt(path.read_text())[0]) if path.is_file() else []
    repo = kit.load("standing_rules").REPO_FILE
    rid = next_r(rules)
    return [f"standing rules: AGENTS.md keeps an Ask-first list of its own (`{line}`), which K4 contradicts (ask "
            f"first only before an action that breaks something or can't be undone; everything else: do it). To keep "
            f"it binding, put it in {repo} as a rule of its own ({{\"id\": \"{rid}\", \"rule\": \"Also ask first "
            f"before: ...\"}}, a person approves it) and delete it from AGENTS.md" for line in kept]
