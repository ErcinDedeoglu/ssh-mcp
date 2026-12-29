"""The checkout-context blocks of a daily log (knowledge_context.py renders them): their fields, whether one stands
for the current checkout, and splitting the blocks a union merge fused. daily.py re-exports every name."""

from collections import Counter
import importlib.util
import re
import sys
from pathlib import Path
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]

BEGIN, END, fenced = kit.names("knowledge_context", "BEGIN END fenced")

KEYS = ("Branch", "Revision", "Owner", "Child-revision")
BLOCK = re.compile(re.escape(BEGIN) + r"\n(.*?)" + re.escape(END), re.S)


def fields(block):
    return dict(line.split(": ", 1) for line in block.strip().splitlines() if ": " in line)


def matches(block, current):
    """A fused block (one key twice) never stands for the current checkout."""
    keys = [r.split(": ", 1)[0] for r in block.strip().splitlines() if ": " in r]
    if len(keys) != len(set(keys)):
        return False
    have = fields(block)
    return all(have.get(k) == current.get(k) for k in KEYS)


def replay_parents(tree):
    """Stopped picks and their parents. Review ancestry survives edits to the staged blob."""
    directory = tree.git("rev-parse", "--absolute-git-dir", optional=True).strip()
    if not directory:
        return {}
    result = {}
    for name in ("CHERRY_PICK_HEAD", "REBASE_HEAD"):
        state = Path(directory) / name
        if not state.is_file():
            continue
        commit = state.read_text().strip()
        if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", commit):
            raise ValueError(f"invalid {name}")
        result[commit] = tree.git("rev-list", "-1", "--parents", commit, "--").split()[1:]
    return result


def parent_logs(tree):
    """Index every version by its path before the merge or replay, once per tree."""
    tips = dict(zip(tree.merge_heads, tree.merge_oids)) if tree.merging() else {}
    # Subtract the unpicked parents, not the pick: the latter can supply a real review.
    for parents in replay_parents(tree).values():
        for parent in parents:
            if parent not in tips:
                tips[parent] = tree.tree_oids(parent)
    if not tips:
        return {}
    daily = kit.load("knowledge_layout").DAILY_PATH
    logs = {}
    for head, side in [("HEAD", tree.head_oids), *tips.items()]:
        for path, (_, blob) in side.items():
            if daily.search(path):
                logs.setdefault(path, []).append((head, blob))
    return logs


def merge_sources(tree, path):
    """Parent logs of this path, including an intact log moved to another stream."""
    if tree.daily_sources is None:
        tree.daily_sources = parent_logs(tree)
    if not tree.daily_sources:
        return [("HEAD", path, tree.before(path))]

    def versions(source):
        return [(head, source, tree.blob(blob)) for head, blob in tree.daily_sources.get(source, ())]

    sources = versions(path)
    # A rename changes neither the evidence nor its author. Also recognize a subsequent
    # append to a moved log, but do not charge the writer for every other stream's reviews.
    text = tree.read(path)
    if not text or any(body == text for _, _, body in sources):
        return sources
    oid = tree.oid_now(path)
    # Identify the old path first. Identical blobs there can have independent origins.
    moved, longest = None, 0
    for old, copies in tree.daily_sources.items():
        if old == path:
            continue
        for _, blob in copies:
            if blob == oid:
                return sources + versions(old)
            if old not in tree.paths:
                prior = tree.blob(blob)
                if len(prior) > longest and text.startswith(prior):
                    moved, longest = old, len(prior)
    return sources + versions(moved) if moved else sources


def line_origins(tree, head, path, body):
    """The committed path, revision and line, independent of local blame ignore lists."""
    result = tree.git("blame", "--line-porcelain", "--no-textconv", "--ignore-revs-file", "", head, "--", path,
                      optional=True)
    origins = re.findall(r"^([0-9a-f]{40,64} \d+) \d+(?: \d+)?$", result, re.M)
    paths = re.findall(r"^filename (.*)$", result, re.M)
    lines = body.splitlines()
    if len(origins) == len(paths) == len(lines):
        return list(zip(paths, origins, lines))
    return []


def inherited(tree, path):
    """Parent texts with the line numbers already counted through another parent.

    Only logs present on several heads need Git's line origins. The same original
    commit and line are shared history; identical bytes written separately are not.
    Keep each whole text for parsing context blocks and fences. On missing origins,
    count every copy rather than credit an imported review.
    """
    if path not in tree.daily_history:
        sources = merge_sources(tree, path)
        parents, seen = [], set()
        for head, source, body in sources:
            skip = set()
            if len(sources) > 1:
                origins = line_origins(tree, head, source, body)
                skip = {i for i, origin in enumerate(origins) if origin in seen}
                seen.update(origins)
            parents.append((body, skip))
        tree.daily_history[path] = parents
    return tree.daily_history[path]


def adds_lines(tree, path):
    """A daily union may keep each inherited occurrence once, in any order."""
    old = Counter(line for body, skip in inherited(tree, path)
                  for i, line in enumerate(body.splitlines()) if i not in skip)
    return bool(Counter(tree.read(path).splitlines()) - old)


def fresh_lines(tree, path, text, current):
    """A review must be new both in the log and under this checkout's full identity.

    Count occurrences, not diff positions: moving a paragraph can make an unchanged
    declaration look like an insertion. A new copy under a new child pin still counts.
    """
    def counts(body, skip=()):
        lines = body.splitlines()
        code = fenced(lines)
        scoped = Counter()
        start, active = None, False
        for i, line in enumerate(lines):
            if i in code:
                continue
            if line == BEGIN:
                start, active = i + 1, False
            elif line == END and start is not None:
                active = matches("\n".join(lines[start:i]), current)
                start = None
            elif active and i not in skip:
                scoped[line.strip()] += 1
        return Counter(line.strip() for i, line in enumerate(lines) if i not in skip), scoped

    total, scoped = counts(text)
    for parent, skip in inherited(tree, path):
        prior, attributed = counts(parent, skip)
        total.subtract(prior)
        scoped.subtract(attributed)
    return total & scoped


def split_fused(text):
    """A union merge fuses two context blocks written for one revision on two branches into
    one block holding a key twice. Split it back into one block per value."""
    def one(m):
        rows = [r for r in m.group(1).strip().splitlines() if ": " in r]
        keys = [r.split(": ", 1)[0] for r in rows]
        dup = [k for k in dict.fromkeys(keys) if keys.count(k) > 1]
        if not dup:
            return m.group(0)
        blocks = []
        for i in range(keys.count(dup[0])):
            seen, out = {}, []
            for r, k in zip(rows, keys):
                seen[k] = seen.get(k, -1) + 1
                if keys.count(k) == 1 or seen[k] == i:
                    out.append(r)
            blocks.append(BEGIN + "\n" + "\n".join(out) + "\n" + END)
        return "\n\n".join(blocks)
    return BLOCK.sub(one, text)
