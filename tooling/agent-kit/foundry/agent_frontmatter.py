"""Agent and skill frontmatter: the YAML subset agent files use (maps, lists, scalars, quoted strings, full-line
comments), parsed strictly so a malformed file is reported instead of half-read. fdlib.py re-exports it.
"""
import json
import re


def _scalar(v):
    v = v.strip()
    if not v:
        return ""
    if v[0] == '"' and v.endswith('"') and len(v) >= 2:
        return json.loads(v)
    if v[0] == "'" and v.endswith("'") and len(v) >= 2:
        return v[1:-1].replace("''", "'")
    if v in ("true", "false"):
        return v == "true"
    if v in ("null", "~"):
        return None
    if re.fullmatch(r"-?\d+", v):
        return int(v)
    if v.startswith("[") and v.endswith("]"):
        inner = v[1:-1].strip()
        return [_scalar(x) for x in inner.split(",")] if inner else []
    return v


def parse_yaml(text):
    """Parse the YAML subset agent frontmatter uses. Raises ValueError on anything it does not understand, so a
    malformed file is reported instead of half-read."""
    lines = []
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        if "\t" in raw[: len(raw) - len(raw.lstrip())]:
            raise ValueError(f"tab indentation: {raw!r}")
        lines.append((len(raw) - len(raw.lstrip(" ")), raw.strip()))
    value, i = _block(lines, 0, lines[0][0] if lines else 0)
    if i != len(lines):
        raise ValueError(f"unexpected line: {lines[i][1]!r}")
    return value if value is not None else {}


def _block(lines, i, indent):
    if i >= len(lines):
        return None, i
    if lines[i][1].startswith("- ") or lines[i][1] == "-":
        return _list(lines, i, indent)
    return _map(lines, i, indent)


def _map(lines, i, indent):
    out = {}
    while i < len(lines) and lines[i][0] == indent and not lines[i][1].startswith("- "):
        line = lines[i][1]
        m = re.match(r'^("[^"]+"|[^:]+):(?:\s+(.*))?$', line)
        if not m:
            raise ValueError(f"not a key: {line!r}")
        key = m.group(1).strip().strip('"')
        rest = m.group(2)
        i += 1
        if rest is None or rest == "":
            if i < len(lines) and (lines[i][0] > indent or (lines[i][0] == indent and lines[i][1].startswith("- "))):
                out[key], i = _block(lines, i, lines[i][0])
            else:
                out[key] = None
        else:
            out[key] = _scalar(rest)
    if i < len(lines) and lines[i][0] > indent:
        raise ValueError(f"bad indentation: {lines[i][1]!r}")
    return out, i


def _list(lines, i, indent):
    out = []
    while i < len(lines) and lines[i][0] == indent and (lines[i][1].startswith("- ") or lines[i][1] == "-"):
        item = lines[i][1][2:].strip() if lines[i][1] != "-" else ""
        if re.match(r'^("[^"]+"|[A-Za-z_][\w.-]*):(\s|$)', item):
            # a map item: its first key sits on the dash line, the rest two columns deeper
            sub = [(indent + 2, item)]
            j = i + 1
            while j < len(lines) and lines[j][0] > indent:
                sub.append(lines[j])
                j += 1
            val, k = _map(sub, 0, indent + 2)
            if k != len(sub):
                raise ValueError(f"bad list item near: {sub[k][1]!r}")
            out.append(val)
            i = j
        elif item == "":
            val, i = _block(lines, i + 1, lines[i + 1][0])
            out.append(val)
        else:
            out.append(_scalar(item))
            i += 1
    return out, i


FM = re.compile(r"\A---\n(.*?)\n---\n?(.*)\Z", re.S)


def frontmatter(text):
    """(fields, body, raw frontmatter) of an agent or skill file; raises ValueError when there is none."""
    m = FM.match(text)
    if not m:
        raise ValueError("no frontmatter (the file must start with --- and close it with ---)")
    return parse_yaml(m.group(1)), m.group(2), m.group(1)
