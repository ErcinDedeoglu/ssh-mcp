"""The size rows of a repository's docs/QUALITY.md: which row is a file's, and its split-review line and hard caps.

A row is read by its table's header, whatever the layout: the kit's own (`| Artifact class | Split review | Hard
maximum | Also |`, "80 lines", "8 KiB, 1,000 words"), a class table with a path column (`| class | paths | split
review (lines) | hard max (lines) | hard max (bytes) | hard max (words) |`, bare numbers taking the column's unit),
or the kit's row quoted alone without a header. With a path column a row is a file's when a path names it (the exact
path first, then a glob whose last part is literal, then any glob); without one, by the row's name: the kit's names,
a root or scoped AGENTS.md row under another (Root `AGENTS.md`), the config row for a JSON, YAML or TOML file
(G381). Library of instruction_caps.py and review_restamp.py; reading never fails a caller.
"""

from fnmatch import fnmatchcase
import re

BUDGETS = {"AGENTS.md": "Root agent entry file", "*/AGENTS.md": "Scoped agent entry file"}
KIT_HEADER = ["artifact class", "split review", "hard maximum", "also"]  # the kit's own row, with or without header
UNIT = {"line": "lines", "lines": "lines", "kib": "bytes", "kb": "bytes", "b": "bytes", "byte": "bytes",
        "bytes": "bytes", "word": "words", "words": "words"}
SCALE = {"kib": 1024, "kb": 1024}
VALUE = re.compile(r"(\d[\d,]*)\s*(kib|kb|bytes?|b|lines?|words?)?(?![\w])", re.I)
SEPARATOR = re.compile(r"\|?(\s*:?-+:?\s*\|)+\s*:?-*:?\s*\|?")


def tables(text):
    """Each markdown table of TEXT as (header cells, lowercased, [row cells]); a row without a header line of its
    own (the kit's row quoted alone) gets the kit's header when it has its four cells."""
    out, header, lines = [], None, text.splitlines()
    for i, line in enumerate(lines):
        s = line.strip()
        if not s.startswith("|"):
            header = None
            continue
        if SEPARATOR.fullmatch(s):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if header is not None:
            out[-1][1].append(cells)
        elif i + 1 < len(lines) and SEPARATOR.fullmatch(lines[i + 1].strip()):
            header = [c.lower() for c in cells]
            out.append((header, []))
        elif len(cells) == len(KIT_HEADER):
            out.append((KIT_HEADER, [cells]))
    return out


def roles(header):
    """Which column holds what: the row's name, its paths, its split-review line, and its caps (column, unit)."""
    paths = next((i for i, h in enumerate(header) if re.search(r"path|glob|pattern|files", h)), None)
    split = next((i for i, h in enumerate(header) if "split" in h), None)
    caps = []
    for i, h in enumerate(header):
        if i in (paths, split):
            continue
        if "hard" in h or "max" in h:
            caps.append((i, "bytes" if re.search(r"byte|kib", h) else "words" if "word" in h else "lines"))
        elif h == "also":
            caps.append((i, None))  # units written in the cell: 8 KiB, 1,000 words
    return {"name": 0 if paths != 0 else 1, "paths": paths, "split": split, "caps": caps}


def values(cell, unit):
    """[(unit, number)] in a cell: `80`, `80 lines`, `8 KiB, 1,000 words`; a bare number takes the column's unit."""
    out = []
    for m in VALUE.finditer(cell or ""):
        u = (m[2] or "").lower()
        if not (UNIT.get(u) or unit):
            continue
        out.append((UNIT.get(u) or unit, int(m[1].replace(",", "")) * SCALE.get(u, 1)))
    return out


def globbed(rel, pattern):
    return fnmatchcase(rel, pattern) or (pattern.startswith("**/") and fnmatchcase(rel, pattern[3:]))


def named_for(rel, name):
    """Whether a row NAME (no path column) is REL's class: the kit's row names, a root or scoped AGENTS.md row under
    another name ("Root `AGENTS.md`"), the config row for a JSON, YAML or TOML file."""
    n = re.sub(r"[`*_]", "", name).lower()
    agent = "agent" in n
    if rel == "AGENTS.md":
        return name == BUDGETS["AGENTS.md"] or (agent and "root" in n)
    if rel.endswith("/AGENTS.md"):
        return name == BUDGETS["*/AGENTS.md"] or (agent and re.search(r"scoped|nested|child", n) is not None)
    return rel.endswith((".json", ".yaml", ".yml", ".toml")) and "config" in n


def row(root, rel):
    """REL's row in docs/QUALITY.md: {"name", "split" (lines or None), "caps" [(unit, cap)]}, or None. A row with a
    path column is REL's when a path names it (the exact path first, then a glob whose last part is literal, then any
    glob); a table without one, by the row's name."""
    try:
        text = (root / "docs" / "QUALITY.md").read_text()
    except (OSError, UnicodeError):
        return None
    best = None
    for header, rows in tables(text):
        r = roles(header)
        for cells in rows:
            if len(cells) < len(header):
                continue
            if r["paths"] is not None:
                pats = [p.strip("`'\" ") for p in re.split(r"[,;\s]+", cells[r["paths"]]) if p.strip("`'\" ")]
                ranks = [0 if p == rel else 1 if globbed(rel, p) and not re.search(r"[*?\[]", p.rsplit("/", 1)[-1])
                         else 2 if globbed(rel, p) else None for p in pats]
                rank = min((k for k in ranks if k is not None), default=None)
            else:
                rank = 1 if named_for(rel, cells[r["name"]]) else None
            if rank is None or (best and best[0] <= rank):
                continue
            split = values(cells[r["split"]], "lines") if r["split"] is not None else []
            caps = [v for i, unit in r["caps"] for v in values(cells[i], unit)]
            best = (rank, {"name": cells[r["name"]].strip("` "), "caps": caps,
                           "split": next((n for u, n in split if u == "lines"), None)})
    return best[1] if best else None


def split_line(root, rel):
    """REL's split-review line in docs/QUALITY.md (lines), or None."""
    found = row(root, rel)
    return found["split"] if found else None
