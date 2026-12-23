"""Reads the staged quality controls: contract budgets, root files, baseline, reviews, ignore list."""
import json
import re
import subprocess

CONTRACT = "docs/QUALITY.md"
BASELINE = "quality/size-baseline.json"
REVIEWS = "quality/cohesion-reviews.json"
CLASSES = ("Root agent entry file", "Scoped agent entry file", "Handwritten production source",
           "Handwritten tests", "Handwritten docs", "Handwritten config or schema")


class ControlError(Exception):
    pass


def git(*args):
    return subprocess.run(["git", *args], capture_output=True, check=True).stdout


def names(raw):
    return [p for p in raw.decode("utf-8", "surrogateescape").split("\0") if p]


def blob(path, rev=""):
    done = subprocess.run(["git", "show", f"{rev}:{path}"], capture_output=True)
    return done.stdout if done.returncode == 0 else None


def control(path):
    data = blob(path)
    if data is None:
        raise ControlError(f"{path} is missing from the commit")
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ControlError(f"{path} is not UTF-8") from exc


def entries(path, key, text=None):
    try:
        rows = json.loads(control(path) if text is None else text)[key]
        table = {row["path"]: row for row in rows}
    except (ValueError, KeyError, TypeError) as exc:
        raise ControlError(f"{path} is malformed: {exc!r}") from exc
    if len(table) != len(rows):
        raise ControlError(f"{path} lists a path twice")
    return table


def number(text, unit):
    found = re.search(r"([\d,]+)\s*" + unit, text)
    return int(found[1].replace(",", "")) if found else None


def budgets(contract):
    table = {}
    for line in contract.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 4 and cells[0] in CLASSES:
            if cells[0] in table:
                raise ControlError(f"{CONTRACT} has two budget rows for {cells[0]}")
            kib = number(cells[3], "KiB")
            table[cells[0]] = {"split": number(cells[1], "lines"), "lines": number(cells[2], "lines"),
                               "bytes": kib and kib * 1024, "words": number(cells[3], "words")}
    for name in CLASSES:
        row = table.get(name)
        if not row or not (row["split"] and row["lines"] and row["bytes"]):
            raise ControlError(f"{CONTRACT} has no complete budget row for {name}")
    return table


def root_files(contract):
    section = re.search(r"^## Root files\n(.*?)(?=^## |\Z)", contract, re.S | re.M)
    listed = set(re.findall(r"`([^`/]+)`", section[1])) if section else set()
    if not listed:
        raise ControlError(f"{CONTRACT} has no root file list")
    return listed


def ignore_patterns():
    lines = [line.strip() for line in control(".qualityignore").splitlines()]
    patterns = [line for line in lines if line and not line.startswith("#")]
    for p in patterns:
        if p.startswith(("/", "!")) or ".." in p.split("/") or patterns.count(p) > 1:
            raise ControlError(f".qualityignore has an unsafe or repeated pattern: {p}")
    return patterns
