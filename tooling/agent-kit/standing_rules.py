#!/usr/bin/env python3
"""The standing rules: the kit's (tooling/agent-kit/rules.jsonl) and the repository's own (repo-rules.jsonl).

  standing_rules.py render [ROOT]    write AGENTS.md's agent-kit:rules block as the one-line pointer to the two files
                                     (init runs it; the files hold the rules). Refuses while AGENTS.md still holds a
                                     tracked rule in its pre-1.14 kit layout that no override migrated (see migrate)
  standing_rules.py check ROOT       check.sh: `ok:` and `fail:` lines (the pointer is present and no rendered rule
                                     block remains; the files are valid; the effective rule lines fit the kit budget),
                                     each failure naming its file and line
  standing_rules.py migrate ROOT     run by the installing or upgrading agent before init, from the skill: create
                                     repo-rules.jsonl from the template when absent, and move each tracked rule the
                                     repository edited (text that differs from every wording the kit ever shipped)
                                     into it as an override of that rule's id; prints what it did
  standing_rules.py preflight ROOT   init, before it writes: exit 1 naming each unmigrated overlap and the command,
                                     or each invalid line of repo-rules.jsonl
  standing_rules.py add | edit R<n> | retire R<n>   the repository's agent keeps repo-rules.jsonl (K11): `add --help`

`--help` or `-h` prints this and changes nothing. Exit 2: an unknown subcommand, option or second folder.

One JSON object per line. The kit's lines are {"id": "K1", "rule": "...", "owner": "agent-kit"}; a retired rule
stays as {"id": "K7", "retired": true}. The repository's file holds its own rules (R1, R2, ...; the same tombstone)
and overrides: an entry with a kit id replaces that rule's text here. Other keys (`said`: the person's words) are
kept and not read. A line whose keys all start with `_` is a note or an inactive example. The effective rules: each kit id with the override's text or the kit's, then the R rules in
file order. A rule's UID is `<id>#<first 6 hex of the sha256 of its text>`; effective rule lines are
`- [UID] text`. AGENTS.md's Standing rules block carries only the pointer to the two files; the DeepSeek Harness kit
plugin delivers each effective rule as its own system-prompt section.
"""

import hashlib
import importlib.util
import json
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]
managed_block = kit.load("managed_block")

HERE = Path(__file__).resolve().parent
KIT_FILE = "tooling/agent-kit/rules.jsonl"
REPO_FILE = "tooling/agent-kit/repo-rules.jsonl"
TEMPLATE = "repo-rules.template.jsonl"
TAG = "rules"
fit = kit.load("standing_rules_fit")  # the rules' own budget, and 1.13.18's layout to move back from
BEGIN, END = fit.BEGIN, fit.END
HASH = 6
KIT_ID, REPO_ID = re.compile(r"K[0-9]+"), re.compile(r"R[0-9]+")
GENERATED = r"^- \[[KR][0-9]+#[0-9a-f]+\] "  # a block line the kit renders, in any version
GENERATED_RE = re.compile(GENERATED)
RENDER = "python3 tooling/agent-kit/standing_rules.py render"
POINTER = fit.POINTER
COMMANDS = ("render", "check", "migrate", "preflight")


def asset(name):
    """A shipped file: beside this script when installed, in the skill's assets/ when run from the skill."""
    for folder in (HERE.parent / "assets", HERE):
        if (folder / name).is_file():
            return folder / name
    return HERE / name


def uid(rid, text):
    return f"{rid}#{hashlib.sha256(text.encode()).hexdigest()[:HASH]}"


def read(path, where, kit_ids=None):
    """([(line, entry)], [error]) of a rules file; a missing file has no entries. kit_ids: the kit's ids, which
    the repository's file may override; None reads the kit's own file (K ids only)."""
    rows, errors, first = [], [], {}
    try:
        text = Path(path).read_text()
    except FileNotFoundError:
        return rows, errors
    except (OSError, UnicodeError) as exc:
        return rows, [f"{where}: unreadable ({exc.__class__.__name__})"]
    for n, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            errors.append(f"{where}:{n}: not JSON")
            continue
        if not isinstance(entry, dict) or not entry:
            errors.append(f"{where}:{n}: not a JSON object")
            continue
        if all(str(k).startswith("_") for k in entry):
            continue  # a note or an inactive example
        rid = entry.get("id")
        if not isinstance(rid, str) or not rid:
            errors.append(f"{where}:{n}: no id")
            continue
        if rid in first:
            errors.append(f"{where}:{n}: duplicate id {rid} (first on line {first[rid]})")
            continue
        first[rid] = n
        if kit_ids is None and not KIT_ID.fullmatch(rid):
            errors.append(f"{where}:{n}: {rid}: the kit's ids are K1, K2, ...")
            continue
        if kit_ids is not None and not REPO_ID.fullmatch(rid):
            if not KIT_ID.fullmatch(rid):
                errors.append(f"{where}:{n}: {rid}: an id here is R1, R2, ... or a kit id (K1-K{len(kit_ids)})")
                continue
            if rid not in kit_ids:
                errors.append(f"{where}:{n}: {rid}: no such kit rule (the kit's are {', '.join(kit_ids)})")
                continue
        if entry.get("retired") is True:
            if kit_ids is not None and rid in kit_ids:
                errors.append(f"{where}:{n}: {rid}: a kit rule is retired by the kit only; delete the line to take "
                              f"the kit's text")
                continue
        elif not isinstance(entry.get("rule"), str) or not entry["rule"].strip() or "\n" in entry["rule"]:
            errors.append(f"{where}:{n}: {rid}: needs \"rule\" (one line of text) or \"retired\": true")
            continue
        rows.append((n, entry))
    return rows, errors


class Rules:
    """The two files of a repository, read once."""

    def __init__(self, root, kit_file=None):
        self.root = Path(root)
        kit_path = Path(kit_file) if kit_file else self.root / KIT_FILE
        if kit_file is None and not kit_path.is_file():
            kit_path = asset("rules.jsonl")
        self.kit_path = kit_path
        self.kit, errors = read(kit_path, KIT_FILE)
        self.kit_ids = [e["id"] for _, e in self.kit]
        self.repo, repo_errors = read(self.root / REPO_FILE, REPO_FILE, self.kit_ids)
        retired_kit = {e["id"] for _, e in self.kit if e.get("retired")}
        for n, e in self.repo:
            if e["id"] in retired_kit:
                repo_errors.append(f"{REPO_FILE}:{n}: {e['id']}: the kit retired this rule; delete the line")
        self.repo = [(n, e) for n, e in self.repo if e["id"] not in retired_kit]
        self.errors = errors + repo_errors

    def overrides(self):
        return {e["id"]: e["rule"] for _, e in self.repo if KIT_ID.fullmatch(e["id"])}

    def effective(self):
        """[(id, text)]: each kit id with the repository's override text or the kit's, then the R rules in order."""
        over = self.overrides()
        rules = [(e["id"], over.get(e["id"], e["rule"])) for _, e in self.kit if not e.get("retired")]
        return rules + [(e["id"], e["rule"]) for _, e in self.repo
                        if REPO_ID.fullmatch(e["id"]) and not e.get("retired")]

    def order(self):
        """Every id the files name, active or retired, in effective-rule order (kit file, then repository file)."""
        return [e["id"] for _, e in self.kit] + [e["id"] for _, e in self.repo if REPO_ID.fullmatch(e["id"])]

    def retired(self):
        return {e["id"] for _, e in [*self.kit, *self.repo] if e.get("retired")}

    def body(self):
        return "\n".join(f"- [{uid(rid, text)}] {text}" for rid, text in self.effective())


def block_lines(text):
    """(first line number, [lines]) of the block in an AGENTS.md text, or (None, None) without one."""
    lines = text.splitlines()
    try:
        a = next(i for i, line in enumerate(lines) if line.strip() == BEGIN)
        b = next(i for i in range(a + 1, len(lines)) if lines[i].strip() == END)
    except StopIteration:
        return None, None
    return a + 2, lines[a + 1:b]


def splice(text, body, where="AGENTS.md"):
    """text with the block holding body: replaced in place (a line someone added inside it kept right after its end
    marker, and named), else appended."""
    if text.count(BEGIN) != text.count(END) or text.count(BEGIN) > 1:
        raise ValueError(f"{where}: malformed agent-kit:{TAG} block")
    block = BEGIN + "\n" + body + "\n" + END
    if BEGIN not in text:
        chain = re.search(r"^## Chain\s*\n(?:(?!^## ).)*\Z", text, re.M | re.S)
        if chain:  # Chain takes links only: where it is the last section, the block goes before it
            return text[:chain.start()] + block + "\n\n" + chain.group(0).rstrip("\n") + "\n"
        return text.rstrip("\n") + "\n\n" + block + "\n"
    a, b = text.index(BEGIN), text.index(END) + len(END)
    if a > b:
        raise ValueError(f"{where}: reversed agent-kit:{TAG} block")
    pointer = fit.RETIRED_POINTER  # 1.13.18's line in the block while the rules were in their own file
    lines = managed_block.kept(text[a + len(BEGIN):b - len(END)], body, (pointer,), f"{where} ({TAG})", GENERATED)
    return managed_block.after_end(text[:a] + block + text[b:], END, lines, a)


def render(root):
    """Write AGENTS.md's block as the pointer to the two rule files (adopting a pre-1.14 layout first:
    standing_rules_legacy.py), whatever the repository's caps (they measure only its own text:
    standing_rules_fit.py), and remove the file 1.13.18 moved the rules to. Returns a message."""
    root = Path(root)
    rules = Rules(root)
    if rules.errors:
        raise ValueError("; ".join(rules.errors))
    legacy = kit.load("standing_rules_legacy")
    path = root / "AGENTS.md"
    old = path.read_text() if path.is_file() else ""
    left = legacy.unmigrated(root, rules)
    if left:
        raise ValueError(legacy.stop_message(root, left))
    text, side = splice(legacy.adopt(old)[0], POINTER), fit.retired(root)
    if text == old and side is None:
        return f"AGENTS.md's agent-kit:{TAG} block is current"
    path.write_text(text)
    if side is not None:
        side.unlink()
    return (f"wrote AGENTS.md's agent-kit:{TAG} pointer to {KIT_FILE} and {REPO_FILE} "
            f"({len(rules.effective())} rules)" +
            (f"; removed {fit.RETIRED_FILE}" if side else ""))


def check(root):
    """[(ok, message)] for check.sh."""
    root = Path(root)
    rules = Rules(root)
    out = [(False, e) for e in rules.errors]
    if not (root / KIT_FILE).is_file():
        return out + [(False, f"missing {KIT_FILE}: run the agent-kit skill's init here")]
    agents = root / "AGENTS.md"
    text = agents.read_text() if agents.is_file() else ""
    start, lines = block_lines(text)
    if lines is None:
        old = [(i + 1, line) for i, line in enumerate(text.splitlines()) if GENERATED_RE.match(line.strip())]
        if old:
            return out + [(False, f"AGENTS.md:{old[0][0]}: the rendered agent-kit:{TAG} rules block is still in "
                                  f"AGENTS.md; {KIT_FILE} and {REPO_FILE} are the source of truth: run `{RENDER}`")]
        return out + [(False, f"AGENTS.md: no agent-kit:{TAG} pointer to {KIT_FILE} and {REPO_FILE}: run `{RENDER}`")]
    rendered = [(start + i, line) for i, line in enumerate(lines) if line.strip()]
    old = [(n, line) for n, line in rendered if GENERATED_RE.match(line.strip()) or line.strip() == fit.RETIRED_POINTER]
    if old:
        return out + [(False, f"AGENTS.md:{old[0][0]}: the rendered agent-kit:{TAG} rules block is still in AGENTS.md; "
                              f"{KIT_FILE} and {REPO_FILE} are the source of truth: run `{RENDER}`")]
    if not any(line.strip() == POINTER for _, line in rendered):
        return out + [(False, f"AGENTS.md: no agent-kit:{TAG} pointer to {KIT_FILE} and {REPO_FILE}: run `{RENDER}`")]
    if len(rendered) != 1 or rendered[0][1].strip() != POINTER:
        n = next((n for n, line in rendered if line.strip() != POINTER), start)
        return out + [(False, f"AGENTS.md:{n}: the agent-kit:{TAG} block must hold only the pointer to {KIT_FILE} and "
                              f"{REPO_FILE}: run `{RENDER}`")]
    if rules.errors:
        return out
    if fit.retired(root):
        out.append((False, f"{fit.RETIRED_FILE}: left from an earlier kit, which moved the rules out of AGENTS.md: "
                           f"run `{RENDER}` (it removes the file)"))
    body = rules.body()
    past, sizes = fit.over(body)
    if past:
        return out + [(False, f"{REPO_FILE}: the standing rules in {KIT_FILE} and {REPO_FILE} are past the kit budget "
                              f"({', '.join(past)}): shorten the repository's rules in {REPO_FILE}, then run "
                              f"`{RENDER}`")]
    out.append((True, f"AGENTS.md's agent-kit:{TAG} block is the pointer to {KIT_FILE} and {REPO_FILE} "
                      f"({len(rules.effective())} rules)"))
    out.append((True, f"the standing rules are within the kit budget ({', '.join(sizes)}; the repository's caps leave "
                      f"them out)"))
    return out

def main(argv):
    if argv[:1] and argv[0] in ("add", "edit", "retire"):
        return kit.load("standing_rules_write").main(argv)
    if "--help" in argv or "-h" in argv:  # before anything runs: `migrate ROOT --help` changes nothing
        print(__doc__)
        return 0
    cmd, rest = (argv[0] if argv else ""), argv[1:]
    if cmd not in COMMANDS or len(rest) > 1 or any(a.startswith("-") for a in rest):
        print(__doc__, file=sys.stderr)
        return 2
    root = Path(rest[0] if rest else HERE.parent.parent)
    try:
        if cmd == "render":
            print(render(root))
        elif cmd == "check":
            for ok, message in check(root):
                print(("ok: " if ok else "fail: ") + message)
        elif cmd == "migrate":
            print(kit.load("standing_rules_legacy").migrate(root))
        elif cmd == "preflight":
            legacy = kit.load("standing_rules_legacy")
            rules = Rules(root, asset("rules.jsonl"))
            if rules.errors:
                print("standing rules: fix " + "; ".join(rules.errors) + ", then run init again. Nothing was changed.",
                      file=sys.stderr)
                return 1
            left = legacy.unmigrated(root, rules)
            if left:
                print(legacy.stop_message(root, left), file=sys.stderr)
                return 1
    except (ValueError, OSError) as exc:
        print(f"standing rules: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
