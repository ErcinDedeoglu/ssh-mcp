"""The lists an AGENTS.md laid out as kits before 1.14 wrote it held as rules, and the helpers that find them
(standing_rules_legacy.py's adopt; its migrate names what K4 contradicts).

K4 and K5 were the Boundaries section's `### Ask first` and `### Never` lists. Repositories reshaped them, and each
shape is the repository's own text for that rule:
- a heading that goes on (`### Ask first (unless the person already said yes)`), its words kept in the rule;
- a paragraph before the items, kept in the rule before them;
- an inline item, `- Ask first: a, b.` or `- **Never:** c.`, taken as written (emphasis dropped).
A list becomes one rule line, `Ask first: a; b; c.`: each item's own final period goes, so the items never join as
`a.; b`. An Ask-first list left anywhere else stays where it is, and migrate names it (kept_asks): the kit's K4 says
to ask first only before what breaks something, so a stricter list of the repository's own belongs in an R rule.
"""

import re

LISTS = {"K4": "Ask first", "K5": "Never"}
ITEM = re.compile(r"^[-*+]\s+")
MARKER = re.compile(r"^\s*<!-- agent-kit:([a-z0-9-]+):(begin|end) -->\s*$")
ASK = re.compile(r"^\s*(?:#{1,6}\s+|[-*+]\s+|[0-9]+\.\s+)?(?:\*\*|__)?ask first\b", re.I)


def section(lines, heading):
    """(start, end) of the `## heading` section (a heading that goes on, `## MUST - Always`, counts): its heading
    line and the line after its last."""
    want = heading.lower()
    for i, line in enumerate(lines):
        text = line.strip().lower()
        if text == want or (text.startswith(want) and not text[len(want)].isalnum()):
            j = next((k for k in range(i + 1, len(lines)) if lines[k].startswith("## ")), len(lines))
            return i, j
    return None, None


def item_end(lines, i):
    """The line after a list item that starts at i (its indented continuation lines included)."""
    j = i + 1
    while j < len(lines) and lines[j].startswith((" ", "\t")) and lines[j].strip():
        j += 1
    return j


def in_blocks(lines):
    """Indices of the lines inside a managed block (markers included): the kit's generated text, never a rule's."""
    out, tag = set(), None
    for i, line in enumerate(lines):
        m = MARKER.match(line)
        if m and m.group(2) == "begin" and tag is None:
            tag = m.group(1)
        if tag is not None:
            out.add(i)
            if m and m.group(2) == "end" and m.group(1) == tag:
                tag = None
    return out


def joined(lines):
    return " ".join(line.strip() for line in lines)


def listed(head, items, lead=""):
    """A list as one rule line: `Ask first: a; b; c.` (the lead paragraph, if any, before the items)."""
    text = "; ".join(item[:-1] if item.endswith(".") else item for item in items)
    text = " ".join(part for part in (lead, text) if part)
    return f"{head}: {text}" + ("" if text.endswith(".") else ".")


def inline(line, head):
    """The rule text of an inline `- Ask first: ...` item for HEAD, or None."""
    text = re.sub(r"(\*\*|__)", "", ITEM.sub("", line.strip(), count=1)).strip()
    m = re.match(rf"({re.escape(head)}\b[^:]*):\s*(\S.*)$", text, re.I)
    return f"{m.group(1).strip()}: {m.group(2)}" if m else None


def subsection(lines, h, e, head):
    """(rule text, the line after the subsection) for the `### HEAD...` heading at h."""
    title = re.sub(r"^#+\s*", "", lines[h].strip()).rstrip(":").strip()
    lead, j = [], h + 1
    while j < e and not ITEM.match(lines[j]) and not lines[j].startswith("#"):
        if lines[j].strip():
            lead.append(lines[j].strip())
        j += 1
    items = []
    while j < e and ITEM.match(lines[j]):
        k = item_end(lines, j)
        items.append(ITEM.sub("", joined(lines[j:k]), count=1))
        j = k
    while j < e and not lines[j].strip():
        j += 1
    return listed(title or head, items, " ".join(lead)), j


def boundaries(lines, found, slot):
    """Take K4 and K5 out of the Boundaries section into FOUND; its heading goes too once nothing else is under it
    (SLOT, the rules section's place, takes it when none is set yet)."""
    s, e = section(lines, "## Boundaries")
    if s is None:
        return
    for rid, head in LISTS.items():
        blocked = in_blocks(lines)
        sub = re.compile(rf"^###\s+{re.escape(head)}\b", re.I)
        h = next((i for i in range(s + 1, e) if i not in blocked and sub.match(lines[i].strip())), None)
        if h is not None:
            found[rid], j = subsection(lines, h, e, head)
        else:
            h = next((i for i in range(s + 1, e) if i not in blocked and ITEM.match(lines[i])
                      and inline(joined(lines[i:item_end(lines, i)]), head)), None)
            if h is None:
                continue
            j = item_end(lines, h)
            found[rid] = inline(joined(lines[h:j]), head)
        del lines[h:j]
        e -= j - h
    if all(not line.strip() for line in lines[s + 1:e]):
        del lines[s:e]
        if slot not in lines:
            lines.insert(s, slot)
            lines.insert(s + 1, "")


def kept_asks(text):
    """The lines outside managed blocks that still open an Ask-first list of the repository's own."""
    lines = text.splitlines()
    blocked = in_blocks(lines)
    return [line.strip() for i, line in enumerate(lines) if i not in blocked and ASK.match(line)]
