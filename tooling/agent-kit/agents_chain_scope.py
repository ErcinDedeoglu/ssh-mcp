"""Which paths the chain gate judges: the kit's own roots, generated and vendored trees, `.qualityignore`
declarations and submodules. Rules only; agents_chain_lib.py holds a run's state and re-exports every name."""

import fnmatch
import functools
import re

KIT_ROOTS = {
    "docs",
    "memory",
    "openspec",
    "tooling",
    ".github",
    ".opencode",
    ".claude",
    ".githooks",
}
SKIP_DIRS = {
    "node_modules",
    "dist",
    "build",
    "coverage",
    ".next",
    "__pycache__",
    ".venv",
    "venv",
    ".turbo",
    ".git",
    "target",
    "vendor",
    "vendors",
    "vendored",
    "third_party",
    "external",
    "generated",
    ".tools",
}

# Quality's committed exclusion list. Exact repo-relative paths, trailing-slash
# directory names, and shell-style globs; negation unsupported. This is the
# authoritative signal that a tree is not ours to gate — several repos already ship
# one with `vendor/` in it, and a `.qualityignore` entry is a human decision the
# audit still re-checks, unlike a `.gitmodules` entry which is structural.
QUALITY_IGNORE = ".qualityignore"
FAIL_CLOSED_OWNERS = {"vendor", "vendors", "vendored", "third_party", "external", "generated"}
SKIP_FILES = {"AGENTS.md", "CLAUDE.md", "GEMINI.md", ".gitkeep"}

# The quality control dir holds `size-baseline.json` and
# `cohesion-reviews.json` — control data, not product. But a product folder could
# legitimately be named `quality/`, so it only counts as a kit dir once the contract
# that owns it exists. Keyed by the top-level dir, then the marker that proves the
# kit is installed. Never blanket-skip a name a product might use.
CONDITIONAL_KIT_ROOTS = {"quality": "docs/QUALITY.md"}


def parse_quality_ignore(lines):
    """(patterns, problems) of `.qualityignore` lines. Fail closed on a malformed line:
    a pattern we cannot parse is a pattern that silently stops gating a tree."""
    patterns, problems = [], []
    for lineno, line in enumerate(lines, 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("!") or stripped.startswith("/") or ".." in stripped.split("/"):
            problems.append(
                f"{QUALITY_IGNORE}:{lineno} unsafe or unsupported pattern '{stripped}' "
                "(only relative paths, dir names, and globs; no negation)"
            )
            continue
        patterns.append(stripped)
    return patterns, problems


@functools.lru_cache(maxsize=8)
def compiled(patterns):
    """(trees, names, path globs, name globs) of the PATTERNS tuple, read once: a call per pattern and path was most
    of the chain gate's time in a large repository (#708). A pattern without a glob character is only ever equality."""
    cores = [core for core in (pat.rstrip("/") for pat in patterns) if core]
    paths, names = [c for c in cores if "/" in c], [c for c in cores if "/" not in c]

    def globs(found):
        found = [fnmatch.translate(c) for c in found if re.search(r"[*?\[]", c)]
        return re.compile("|".join(found)).match if found else None
    return frozenset(paths), frozenset(names), globs(paths), globs(names)


def pattern_ignored(rel, patterns):
    """True when the repo has declared this path not ours to gate."""
    if not patterns:
        return False
    trees, names, path_glob, name_glob = compiled(tuple(patterns))
    parts = rel.split("/")
    if not names.isdisjoint(parts) or (name_glob and name_glob(parts[-1])):
        return True
    if trees:
        if rel in trees:
            return True
        cut = rel.find("/")
        while cut >= 0:  # each folder above the path
            if rel[:cut] in trees:
                return True
            cut = rel.find("/", cut + 1)
    return bool(path_glob and path_glob(rel))


def pattern_owner(rel, patterns):
    """The declared exclusion that owns this path, when it means 'not ours'."""
    if not patterns:
        return None
    parts = rel.split("/")
    for pat in patterns:
        core = pat.rstrip("/")
        if "/" in core:
            if rel == core or rel.startswith(core + "/") or fnmatch.fnmatch(rel, core):
                hit = core
            else:
                continue
        elif core in parts or fnmatch.fnmatch(parts[-1], core):
            hit = core
        else:
            continue
        for part in parts:
            if part in FAIL_CLOSED_OWNERS or part in SKIP_DIRS:
                return hit
        return None
    return None


def path_skipped(rel, sidecars, conditional):
    """True for a sidecar, a kit root (`conditional`: the conditional ones installed here) or a generated tree."""
    if not rel:
        return False
    parts = rel.split("/")
    if any(rel == p or rel.startswith(p + "/") for p in sidecars):
        return True
    if parts[0] in KIT_ROOTS or parts[0] in conditional:
        return True
    for part in parts:
        if part in SKIP_DIRS or part.startswith(".") or part.endswith(".agent"):
            return True
    return False


def under_submodule(rel, subs):
    for sm in subs:
        if rel == sm or rel.startswith(sm + "/"):
            return True
    return False
