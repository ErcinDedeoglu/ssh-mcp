#!/usr/bin/env python3
"""The size caps check.sh enforces on the operating files, measured for init and check.sh. (On DeepSeek Harness the
bundle's size notice says it at write time.)

  instruction_caps.py --snapshot ROOT       init, before it writes: the instruction files' sizes, as JSON
  instruction_caps.py --grown ROOT < SNAP   init, at the end: a warning for each file init's managed blocks took
                                            past a cap (check.sh's, and the lines, bytes and words docs/QUALITY.md
                                            sets for agent entry files), so it is not the first commit that says it
  instruction_caps.py --refused ROOT < LINES  the commit hook's hint: the files the size refusals
                                            LINES name and the prompt to split them with, and the
                                            folders without an AGENTS.md and the prompt to write it with
  instruction_caps.py --own FILE            `<lines> <bytes> <words>` of an agent entry file's own text: check.sh's
                                            root cap and the repository's quality checker measure these

The caps (check-instruction-files.sh): the root AGENTS.md 80 lines, a nested AGENTS.md 200 lines, memory/MEMORY.md
200 lines and 25600 bytes. Over a cap the commit is refused; at it, the next added line is. An agent that learns
this only from check.sh after the edit has wasted the edit, so the notice comes at write time. It never blocks:
the edit may be the merge or split that makes room, and an edit that does not grow the file says nothing. Lines
count newlines, as wc -l does. Every failure is silent: a notice is never worth a broken tool call or session, and
the sibling modules load at their first use, inside that guard (G409).

Every cap here is the repository's own (the host budget), and an agent entry file (an AGENTS.md, a root CLAUDE.md or
GEMINI.md) is measured on its own text: the kit's standing-rules block (now the one-line pointer to the two JSONL
files), its marker lines included, and the kit's other lines (standing_rules_fit.own) are left out here; the effective rule lines in those JSONL files have the kit's
budget instead (standing_rules_fit.py), so the kit's rules never push the repository's text out and the rules are
never cut to fit it. Each message says which budget it names.
"""

import hashlib
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # a crash reports itself (kit_import.py); siblings load by path
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))


class _Sibling:
    """A sibling module, loaded at its first use: inside the guard that keeps the hooks silent, so a checkout that
    lacks one (a commit that left a release file out, #420, G409) costs a notice and never a session's hook error."""

    def __init__(self, name):
        self.name = name

    def __getattr__(self, attr):
        return getattr(sys.modules[_KIT.name].load(self.name), attr)


fit, table = _Sibling("standing_rules_fit"), _Sibling("quality_table")

ROOT_FILES = ("AGENTS.md", "memory/MEMORY.md")


def caps(rel):
    """[(unit, cap)] for a repository-relative path; [] when check.sh caps nothing there."""
    if rel == "AGENTS.md":
        return [("lines", 80)]
    if rel == "memory/MEMORY.md":
        return [("lines", 200), ("bytes", 25600)]
    if rel.endswith("/AGENTS.md"):
        return [("lines", 200)]
    return []


def counts(data):
    return {"lines": data.count(b"\n"), "bytes": len(data)}


def entry_file(rel):
    """Whether rel is an agent entry file, measured on its own text."""
    return rel == "AGENTS.md" or rel.endswith("/AGENTS.md") or rel in ("CLAUDE.md", "GEMINI.md")


def measured(rel, data):
    """The sizes the repository's caps measure: an agent entry file's own text, without the kit's pointer block."""
    return sizes(fit.own(data) if entry_file(rel) else data)


def host(rel):
    """Which budget a cap of rel is, for its messages."""
    return ("host budget: its own text, the lines the kit writes there are left out (the rules in the JSONL "
            "files have the kit budget)" if entry_file(rel) else "host budget")


def budget(root, rel):
    """[(unit, cap)] of an agent entry file's row in docs/QUALITY.md: hard lines, bytes, words (the first of each)."""
    found = table.row(root, rel) if rel.endswith("AGENTS.md") else None
    caps = dict(reversed(found["caps"])) if found else {}  # reversed: the first of each unit wins
    return [(u, caps[u]) for u in ("lines", "bytes", "words") if u in caps]


def split_line(*args, **kwargs):
    return table.split_line(*args, **kwargs)


def entry_files(root):
    r = subprocess.run(["git", "-C", str(root), "ls-files", "-co", "--exclude-standard", "--", "AGENTS.md",
                        "*/AGENTS.md", "memory/MEMORY.md"], capture_output=True, text=True)
    return sorted({*r.stdout.splitlines(), "AGENTS.md", "memory/MEMORY.md"} if r.returncode == 0 else ROOT_FILES)


def sizes(data):
    return {**counts(data), "words": len(data.decode("utf-8", "replace").split())}


def snapshot(root):
    return {rel: measured(rel, (root / rel).read_bytes()) for rel in entry_files(root) if (root / rel).is_file()}


def kit_state(root):
    """The clone's kit state folder (<git-common-dir>/agent-kit, absolute: never the caller's working folder), or None
    outside a git repository."""
    try:
        base = subprocess.run(["git", "-C", str(root), "rev-parse", "--path-format=absolute", "--git-common-dir"],
                              capture_output=True, text=True).stdout.strip()
    except OSError:
        return None
    return Path(base) / "agent-kit" if base else None


def warned_state(root):
    """file -> sha256 of the bytes the last cap warning was about, in the clone's kit state (not the working tree)."""
    d = kit_state(root)
    try:
        return json.loads((d / "caps-warned.json").read_text()) if d else {}
    except (OSError, ValueError):
        return {}


def record_warning(root, rel, data):
    d = kit_state(root)
    if not d:
        return
    try:
        d.mkdir(parents=True, exist_ok=True)
        state = warned_state(root)
        state[rel] = hashlib.sha256(data).hexdigest()
        (d / "caps-warned.json").write_text(json.dumps(state))
    except OSError:
        pass


def grown(root, before):
    """One warning per file over a cap: init's managed blocks grew it, or a host's own text already took it over and
    the first commit would refuse it. Said once per state of the file: a rerun of init on an unchanged, already-warned
    file stays quiet; trim the repository's own text to get under the cap."""
    out = []
    warned = warned_state(root)
    for rel in entry_files(root):
        f = root / rel
        if not f.is_file():
            continue
        data = f.read_bytes()
        data = fit.own(data) if entry_file(rel) else data  # a new kit block alone is no new state of the file
        now = sizes(data)
        over = [f"{now[u]}/{cap} {u}" for u, cap in dict.fromkeys([*caps(rel), *budget(root, rel)]) if now[u] > cap]
        if over and warned.get(rel) != hashlib.sha256(data).hexdigest():
            out.append(f"warning: init's managed blocks took {rel} past its cap ({', '.join(dict.fromkeys(over))}; "
                       f"{host(rel)}): the first commit refuses it. Merge or move the repository's own content out "
                       "of it before committing.")
            record_warning(root, rel, data)
    return out


SPLIT = "tooling/agent-kit/prompts/SPLIT-FILE.prompt"  # what the committing agent does about a size refusal (G960)
GUIDE = "tooling/agent-kit/prompts/INIT-AGENTS.prompt"  # and about a folder without an AGENTS.md, or no command (G982)
MISSING = re.compile(r"forgotten AGENTS\.md: (.*?/)(?: \(|$)|no AGENTS\.md command row")
PATHISH = re.compile(r"(?!/)[\w.@+-]*(?:/[\w.@+-]+)+|\.?[\w-]+(?:\.[\w-]+)*\.[A-Za-z]\w*")


def refused(root, lines):
    """The file each size refusal in LINES is about, once each. Every checker words its line its own way: it is the
    first thing on the line that is a staged path (whole, spaces too) or a file here, else the first that looks like a
    path (a submodule's file). A checker's own path counts only when the line names nothing else."""
    def checker(path):
        return path.startswith((".githooks/check-", ".githooks/gates.d/"))
    r = subprocess.run(["git", "-C", str(root), "diff", "--cached", "--name-only", "--no-renames", "-z"],
                       capture_output=True)
    staged = [p for p in r.stdout.decode("utf-8", "replace").split("\0") if p]
    out = []
    for line in lines:
        words = [(m.start(), m[0].rstrip(".")) for m in PATHISH.finditer(line)
                 if not re.search(r"[\w/:]$", line[:m.start()]) and not m[0].startswith("/")]
        known = [(m.start(), p) for p in staged if p in line
                 for m in re.finditer(rf"(?<![\w./-]){re.escape(p)}(?![\w/-]|\.\w)", line)]
        known += [(at, w) for at, w in words if (Path(root) / w).is_file()]
        best = min(known or words, key=lambda k: (checker(k[1]), k[0], -len(k[1])), default=None)
        if best and best[1] not in out:
            out.append(best[1])
    return out


def split_hint(root, lines):
    """The commit hook's one line for a size refusal: the files, and the prompt to follow now."""
    found = refused(root, lines)
    named = ", ".join(found[:5]) + (f" and {len(found) - 5} more" if len(found) > 5 else "") or "the file named above"
    how = (f"read {SPLIT} and follow it now" if (Path(root) / SPLIT).is_file()
           else "split it by concern now (docs/QUALITY.md)")
    return f"hint: size refusal: {named}: {how}; never raise a limit or baseline to pass."


def guide_hint(root, found):
    """The commit hook's one line for the MISSING matches FOUND: each folder without an AGENTS.md and the empty command rows."""
    folders = list(dict.fromkeys(m[1] for m in found if m[1]))
    named = [f"no AGENTS.md in {', '.join(folders[:8])}" + (f" and {len(folders) - 8} more" if len(folders) > 8 else "")
             ] if folders else []
    named += ["no real command in the root AGENTS.md"] if any(not m[1] for m in found) else []
    how = (f"read {GUIDE} and follow it now" if (Path(root) / GUIDE).is_file() else "write it now (docs/GROWTH.md)")
    return f"hint: {'; '.join(named)}: {how}."


def hints(root, lines):
    """The hook's hint lines for the refusals LINES: size and missing guides, one line each."""
    found = [m for line in lines if (m := MISSING.search(line))]
    size = [line for line in lines if not MISSING.search(line)]
    return [*([split_hint(root, size)] if size or not found else []), *([guide_hint(root, found)] if found else [])]


def main(argv):
    if argv[:1] == ["--snapshot"] and len(argv) == 2:
        print(json.dumps(snapshot(Path(argv[1]))))
        return 0
    if argv[:1] == ["--own"] and len(argv) == 2:
        try:
            data = Path(argv[1]).read_bytes()
            now = sizes(fit.own(data))
        except (OSError, ImportError) as exc:  # a missing sibling: said in one line, never a traceback (G409)
            print(f"instruction_caps: {exc}", file=sys.stderr)
            return 1
        print(now["lines"], now["bytes"], now["words"])
        return 0
    if argv[:1] == ["--refused"] and len(argv) == 2:
        print("\n".join(hints(Path(argv[1]), sys.stdin.buffer.read().decode("utf-8", "replace").splitlines())))
        return 0
    if argv[:1] == ["--grown"] and len(argv) == 2:
        try:
            before = json.loads(sys.stdin.read() or "{}")
        except ValueError:
            before = {}
        for line in grown(Path(argv[1]), before):
            print(line)
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
