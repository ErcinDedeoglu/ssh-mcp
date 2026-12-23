"""The `## Chain` section of an AGENTS.md: its grammar, where its links resolve, and the section a folder should
carry, and the body lines the template-stamp count judges. Pure arithmetic on repo-relative paths and text; no file
or git reads. agents_chain_lib.py re-exports every name."""

import os
import re


def dirname(rel):
    if "/" not in rel:
        return ""
    return rel.rsplit("/", 1)[0]


def basename(rel):
    return rel.rsplit("/", 1)[-1]


def rel_link(from_dir, target):
    start = from_dir if from_dir else "."
    return os.path.relpath(target, start).replace("\\", "/")


def resolve_link(from_dir, link):
    link = link.strip().replace("\\", "/")
    if not link or link.startswith("/") or link.startswith("~"):
        return None
    base = from_dir.split("/") if from_dir else []
    parts = []
    for comp in link.split("/"):
        if comp in ("", "."):
            continue
        if comp == "..":
            if parts:
                parts.pop()
            elif base:
                base.pop()
            else:
                return None
        else:
            parts.append(comp)
    return "/".join(base + parts)


def parse_chain(text):
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    starts = [i for i, line in enumerate(lines) if line.strip() == "## Chain"]
    if not starts:
        return None
    if len(starts) > 1:
        return {"error": "more than one ## Chain section"}
    body = []
    for line in lines[starts[0] + 1 :]:
        if line.startswith("## "):
            break
        body.append(line.strip())
    up = None
    downs = []
    none_down = False
    illegal = []
    for line in body:
        if not line:
            continue
        if line == "- Up: (root)":
            if up is not None:
                illegal.append("duplicate Up")
            up = "(root)"
        elif line.startswith("- Up: `") and line.endswith("`") and line.count("`") == 2:
            if up is not None:
                illegal.append("duplicate Up")
            up = line[len("- Up: `") : -1]
        elif line == "- Down: (none)":
            none_down = True
        elif line.startswith("- Down: `") and line.endswith("`") and line.count("`") == 2:
            downs.append(line[len("- Down: `") : -1])
        else:
            illegal.append(line)
    return {"up": up, "downs": downs, "none": none_down, "illegal": illegal}


def agents_rel(rel_dir):
    return "AGENTS.md" if rel_dir == "" else f"{rel_dir}/AGENTS.md"


def expected_fix(from_dir, parent, children):
    if parent is None:
        up = "- Up: (root)"
    else:
        up = f"- Up: `{rel_link(from_dir, agents_rel(parent))}`"
    lines = ["## Chain", up]
    if not children:
        lines.append("- Down: (none)")
    else:
        for child in sorted(children, key=lambda c: rel_link(from_dir, agents_rel(c))):
            lines.append(f"- Down: `{rel_link(from_dir, agents_rel(child))}`")
    return lines


def parent_of(rel, required):
    if rel == "":
        return None
    parts = rel.split("/")
    for i in range(len(parts) - 1, -1, -1):
        anc = "/".join(parts[:i])
        if anc in required:
            return anc
    return ""


# A line that appears in 4+ nested agent files is template boilerplate, not a rule.
# 4 mirrors the quality phase's "3+ recurrences" convention for something observed rather
# than assumed, plus one so a single shared line cannot condemn a file. The rule is a
# RATIO, not a count: a delta may legitimately repeat a few shared conventions, but a
# file whose body is mostly boilerplate is a template stamp — and the cheapest way to
# satisfy a threshold must not be pasting the template.
BOILERPLATE_HITS = 4
# A kit-managed block, begin to its own end marker: init writes the same block into every owner's AGENTS.md (the
# context policy, the project scope), so its lines are the kit's, never a stamp. A begin without its end hides nothing.
MANAGED = re.compile(r"^[ \t]*<!-- agent-kit:([a-z-]+):begin -->[ \t]*\n.*?^[ \t]*<!-- agent-kit:\1:end -->[ \t]*$",
                     re.S | re.M)


def body_lines(text):
    """Every prose line outside the `## Chain` section and outside kit-managed blocks. Headings, blanks, code
    fences, and the managed-by comment carry no rule, so they are not counted."""
    out = []
    in_chain = False
    text = MANAGED.sub("", text.replace("\r\n", "\n").replace("\r", "\n"))
    for raw in text.split("\n"):
        line = raw.strip()
        if line == "## Chain":
            in_chain = True
            continue
        if line.startswith("## "):
            in_chain = False
            continue
        if in_chain or not line or line.startswith("#") or line.startswith("```"):
            continue
        if line.startswith("<!--") or line.endswith("-->"):
            continue
        out.append(line)
    return out
