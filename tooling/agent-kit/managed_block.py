#!/usr/bin/env python3
"""Lines someone added inside a kit-managed block survive its refresh: kept right after the block, and named.

init and the kit's generators rewrite each managed block (`<!-- agent-kit:<tag>:begin -->` ... `end -->`, or
`# agent-kit:<tag>:begin` ... in .gitignore and .gitattributes) whole. A line someone wrote inside one is not the
kit's to drop, so each writer asks kept() which old lines are not the kit's, puts them right after the block's end
marker (after_end()) and the refresh names each one. A line is the kit's when the new block holds it, when the writer
names it as another form it writes there, or when an earlier kit wrote it there: kit-block-history.txt, beside this
file in the skill (never installed; init points AGENT_KIT_BLOCK_HISTORY at it), lists a short hash of every line the
kit's managed-block texts ever held. Lines compare without surrounding blanks, a list marker or the kit's `K<n>.`
label, so a renumbered item is the same item. Its `K<n>:` rows hold, per standing rule id, a hash of every wording the
kit ever shipped for that rule, in assets/AGENTS.md's old layout or in assets/rules.jsonl (standing_rules_legacy.py:
text matching one is the kit's, any other text is the repository's own).

  managed_block.py splice <asset> <dest> <tag>   copy the asset's block into dest (init: docs/GROWTH.md's chain gate)
  managed_block.py history [OUT]                 maintenance, in the skills repository: rebuild the history list
                                                 from git (every version of the texts below); a test fails while
                                                 a line the kit writes now is missing from it
"""

import importlib.util
import ast
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # a crash reports itself (kit_import.py); siblings load by path
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))

HISTORY = Path(__file__).resolve().with_name("kit-block-history.txt")
MARKER = re.compile(r"^(?:[-*+]|\d+\.)\s+")
LABEL = re.compile(r"^K\d+\.\s+")
# Where the kit's block texts come from: blocks in its assets, string constants in the scripts that write blocks;
# under each folder the skill has had in this repository (repo-scaffold before 1.14.0, G374).
FOLDERS = ("agent-kit", "repo-scaffold")
WRITERS = ("execution_contract.py", "repository_knowledge.py", "project_knowledge.py", "knowledge_scaffold.py",
           "knowledge_context.py", "parallel_files.py")
BLOCK = re.compile(r"(?:<!--|#) agent-kit:([a-z-]+):begin(?: -->)?\n(.*?)\n(?:<!--|#) agent-kit:\1:end", re.S)


def norm(line):
    """A line as compared: no surrounding blanks, list marker or K<n>. label; "" for a blank line."""
    return LABEL.sub("", MARKER.sub("", line.strip())).strip()


def digest(line):
    return hashlib.sha1(norm(line).encode()).hexdigest()[:12]


def history():
    path = Path(os.environ.get("AGENT_KIT_BLOCK_HISTORY") or HISTORY)
    try:
        return {h for row in path.read_text().splitlines() if not row.startswith("#") and ":" not in row
                for h in row.split()}
    except OSError:
        return set()


def kept(old_body, new_body, known=(), where="a managed block", generated=None):
    """The lines of old_body that are nobody's but a person's (see the module text), each named on stdout.
    generated: a pattern for the lines a writer builds from the layout (an index link, a daily path), which change
    with it and so are the kit's in any form."""
    kit = {norm(line) for line in [*new_body.splitlines(), *known]}
    seen = None
    out = []
    for line in old_body.splitlines():
        text = norm(line)
        if not text or text in kit or line.rstrip() in out or (generated and re.search(generated, line.strip())):
            continue
        if seen is None:
            seen = history()
        if digest(line) in seen:
            continue
        out.append(line.rstrip())
        print(f"managed block: {where}: kept a line the kit did not write, now right after the block's end marker: "
              f"{line.strip()}")
    return out


def after_end(text, end, lines, start=0):
    """text with lines placed right after the first end marker at or after start."""
    if not lines:
        return text
    at = text.index(end, start) + len(end)
    rest = text[at:]
    return text[:at] + "\n" + "\n".join(lines) + (rest if rest.startswith("\n") else "\n" + rest)


def splice(asset, dest, tag):
    """dest with asset's <tag> block: replaced in place (kept lines after it), else appended."""
    begin, end = f"<!-- agent-kit:{tag}:begin -->", f"<!-- agent-kit:{tag}:end -->"
    src = Path(asset).read_text()
    i, j = src.find(begin), src.find(end)
    if i < 0 or j < i:
        raise SystemExit(f"asset {Path(asset).name} missing {tag} markers")
    block = src[i:j + len(end)].rstrip("\n")
    dest = Path(dest)
    text = dest.read_text() if dest.exists() else ""
    if begin in text and end in text:
        a = text.find(begin)
        b = text.find(end, a) + len(end)
        lines = kept(text[a + len(begin):b - len(end)], block, where=f"{dest.name} ({tag})")
        text = after_end(text[:a] + block + text[b:], end, lines, a)
    else:
        if text and not text.endswith("\n"):
            text += "\n"
        text += "\n" + block + "\n"
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(text)


def texts_at(rev, repo):
    """Every block line in the kit's texts at a commit: asset blocks, and the writers' string constants."""
    def show(path):
        r = subprocess.run(["git", "-C", repo, "show", f"{rev}:{path}"], capture_output=True)
        return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else ""
    names = subprocess.run(["git", "-C", repo, "ls-tree", "-r", "--name-only", rev,
                            *(f"{f}/assets" for f in FOLDERS)], capture_output=True, text=True).stdout.split()
    for name in names:
        for m in BLOCK.finditer(show(name)):
            yield from m.group(2).splitlines()
    for name in (f"{f}/scripts/{w}" for f in FOLDERS for w in WRITERS):
        try:
            tree = ast.parse(show(name))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                yield from node.value.splitlines()


def rebuild(out):
    repo = subprocess.run(["git", "-C", str(Path(__file__).parent), "rev-parse", "--show-toplevel"],
                          capture_output=True, text=True).stdout.strip()
    paths = [p for f in FOLDERS for p in (f"{f}/assets", *(f"{f}/scripts/{w}" for w in WRITERS))]
    revs = subprocess.run(["git", "-C", repo, "log", "--format=%H", "--", *paths], capture_output=True,
                          text=True).stdout.split()
    lines = {digest(line) for rev in revs for line in texts_at(rev, repo) if norm(line)}
    lines |= {digest(line) for line in current_lines() if norm(line)}
    rows = sorted(lines)
    rules = wordings(repo)
    Path(out).write_text("# managed_block.py history: a hash of every line the kit's managed-block texts held, in "
                         "any version\n" + "".join(" ".join(rows[i:i + 8]) + "\n" for i in range(0, len(rows), 8))
                         + "# standing rules: per id, a hash of every wording the kit shipped for it\n"
                         + "".join(f"{rid}: {' '.join(sorted(hashes))}\n" for rid, hashes in
                                   sorted(rules.items(), key=lambda kv: int(kv[0][1:]))))
    return len(lines)


RULE_SOURCES = ("agent-kit/assets/AGENTS.md", "agent-kit/assets/rules.jsonl")
OLD_RULE_SOURCES = ("repo-scaffold/assets/AGENTS.md", "repo-scaffold/assets/rules.jsonl")  # before 1.14.0


def wordings(repo):
    """{id: {digest}}: each standing rule's text in every version of its sources, and in the working files."""
    import json
    legacy = sys.modules["agent_kit_kit_import"].load("standing_rules_legacy")
    out = {}

    def add(agents, rules):
        for rid, text in legacy.adopt(agents, {})[1].items():
            out.setdefault(rid, set()).add(digest(text))
        for line in rules.splitlines():
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            if isinstance(entry, dict) and isinstance(entry.get("rule"), str):
                out.setdefault(entry["id"], set()).add(digest(entry["rule"]))

    def show(rev, path):
        r = subprocess.run(["git", "-C", repo, "show", f"{rev}:{path}"], capture_output=True)
        return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else ""
    for sources in (RULE_SOURCES, OLD_RULE_SOURCES):
        revs = subprocess.run(["git", "-C", repo, "log", "--format=%H", "--", *sources], capture_output=True,
                              text=True).stdout.split()
        for rev in revs:
            add(show(rev, sources[0]), show(rev, sources[1]))
    here = Path(__file__).resolve().parent.parent / "assets"
    add((here / "AGENTS.md").read_text(), (here / "rules.jsonl").read_text())
    return out


def current_lines():
    """The block lines in this skill's working files (what the history must already hold)."""
    here = Path(__file__).resolve().parent
    for asset in sorted((here.parent / "assets").rglob("*")):
        if asset.is_file():
            for m in BLOCK.finditer(asset.read_text(errors="replace")):
                yield from m.group(2).splitlines()
    for name in WRITERS:
        for node in ast.walk(ast.parse((here / name).read_text())):
            if isinstance(node, ast.Constant) and isinstance(node.value, str):
                yield from node.value.splitlines()


if __name__ == "__main__":
    args = sys.argv[1:]
    if args[:1] == ["splice"] and len(args) == 4:
        splice(*args[1:])
        print(f"spliced the {args[3]} block into {args[2]}")
    elif args[:1] == ["history"]:
        print(f"wrote {rebuild(args[1] if len(args) > 1 else HISTORY)} line hashes")
    else:
        print(__doc__, file=sys.stderr)
        sys.exit(2)
