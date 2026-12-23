"""What a repository's tracked files are made of: their sizes, languages, lines and folders (profile.json schema 2).

Only tracked files count (`git ls-files`); submodules (gitlinks) and symbolic links are left out, and nothing is
read over the network. A file's language comes from its extension or name in one small table (LANGUAGES); data files
(JSON, TOML, XML, CSV, lockfiles) count in the size, not as a language. Lines of code are the non-blank lines of text
files under 1 MiB (a NUL byte in the first 8 KiB makes a file binary). Counting stops reading files at the time
budget's deadline (DEADLINE seconds), so a huge repository still answers within the spec's 10 seconds; the counts it
read by then stand.

The kit's own folder (KIT: tooling/agent-kit/, Foundry's tools in it) is left out: every kit repository has
it, so it would only blur what the repository itself is made of (agent_setup says what the kit runs with).

The tree lists folders only, at depths 1 to 3: each with its files (all below it), its direct subfolders and its top
languages by lines. Past TREE_MAX folders the deepest go first (then the smallest), and what is left is sorted by path.
"""

import os
from pathlib import Path
import subprocess
import time

TREE_DEPTH, TREE_MAX = 3, 300
LOC_MAX = 1 << 20  # files of this size or more are not read for lines
DEADLINE = 7.0  # seconds of reading for lines, within the spec's 10-second budget
KIT = ("tooling/agent-kit/",)

LANGUAGES = {
    ".py": "Python", ".pyi": "Python", ".ipynb": "Jupyter Notebook",
    ".js": "JavaScript", ".mjs": "JavaScript", ".cjs": "JavaScript", ".jsx": "JavaScript",
    ".ts": "TypeScript", ".mts": "TypeScript", ".cts": "TypeScript", ".tsx": "TypeScript",
    ".go": "Go", ".rs": "Rust", ".java": "Java", ".kt": "Kotlin", ".kts": "Kotlin", ".scala": "Scala",
    ".groovy": "Groovy", ".gradle": "Groovy", ".c": "C", ".h": "C", ".cc": "C++", ".cpp": "C++", ".cxx": "C++",
    ".hpp": "C++", ".hh": "C++", ".cs": "C#", ".fs": "F#", ".vb": "Visual Basic", ".swift": "Swift",
    ".m": "Objective-C", ".mm": "Objective-C", ".rb": "Ruby", ".php": "PHP", ".pl": "Perl", ".pm": "Perl",
    ".lua": "Lua", ".r": "R", ".jl": "Julia", ".dart": "Dart", ".ex": "Elixir", ".exs": "Elixir", ".erl": "Erlang",
    ".hs": "Haskell", ".clj": "Clojure", ".ml": "OCaml", ".zig": "Zig", ".nim": "Nim", ".sol": "Solidity",
    ".sh": "Shell", ".bash": "Shell", ".zsh": "Shell", ".fish": "Shell", ".ps1": "PowerShell", ".bat": "Batchfile",
    ".cmd": "Batchfile", ".sql": "SQL", ".html": "HTML", ".htm": "HTML", ".css": "CSS", ".scss": "SCSS",
    ".sass": "SCSS", ".less": "Less", ".vue": "Vue", ".svelte": "Svelte", ".astro": "Astro",
    ".md": "Markdown", ".mdx": "Markdown", ".rst": "reStructuredText", ".tex": "TeX", ".yml": "YAML",
    ".yaml": "YAML", ".tf": "HCL", ".hcl": "HCL", ".nix": "Nix", ".proto": "Protocol Buffers",
    ".graphql": "GraphQL", ".gql": "GraphQL", ".cmake": "CMake", ".mk": "Makefile", ".asm": "Assembly",
    ".s": "Assembly", ".v": "Verilog", ".sv": "SystemVerilog", ".vhd": "VHDL", ".gd": "GDScript",
    ".glsl": "GLSL", ".hlsl": "HLSL", ".shader": "ShaderLab", ".elm": "Elm", ".cr": "Crystal",
}
NAMES = {"Dockerfile": "Dockerfile", "Containerfile": "Dockerfile", "Makefile": "Makefile", "makefile": "Makefile",
         "GNUmakefile": "Makefile", "CMakeLists.txt": "CMake", "Rakefile": "Ruby", "Gemfile": "Ruby",
         "Jenkinsfile": "Groovy", "Justfile": "Just", "justfile": "Just"}
LOCKFILES = {"package-lock.json", "yarn.lock", "pnpm-lock.yaml", "bun.lockb", "Cargo.lock", "poetry.lock", "uv.lock",
             "Pipfile.lock", "go.sum", "composer.lock", "Gemfile.lock", "Podfile.lock", "pubspec.lock", "mix.lock",
             "flake.lock", "packages.lock.json", "gradle.lockfile"}


def language(path):
    name = path.rsplit("/", 1)[-1]
    if name in LOCKFILES:
        return None
    if name in NAMES:
        return NAMES[name]
    if name.startswith("Dockerfile.") or name.endswith(".Dockerfile"):
        return "Dockerfile"
    dot = name.rfind(".")
    return LANGUAGES.get(name[dot:].lower()) if dot > 0 else None


def tracked(root):
    """The tracked regular files' paths, sorted (gitlinks, symbolic links and the kit's own folders out)."""
    out = subprocess.run(["git", "-C", str(root), "ls-files", "-s", "-z"], capture_output=True).stdout
    paths = set()
    for entry in out.split(b"\0"):
        if not entry:
            continue
        meta, _, path = entry.partition(b"\t")
        path = path.decode("utf-8", "surrogateescape")
        if meta.split(b" ")[0] in (b"160000", b"120000") or path.startswith(KIT):
            continue
        paths.add(path)
    return sorted(paths)


def lines(full, size):
    """Non-blank lines of a text file under LOC_MAX, else None."""
    if size >= LOC_MAX:
        return None
    try:
        with open(full, "rb") as f:
            data = f.read()
    except OSError:
        return None
    if b"\0" in data[:8192]:
        return None
    return sum(1 for line in data.splitlines() if line.strip())


def scan(root, paths, clock=time.monotonic):
    """[(path, bytes, loc or None, language or None)] of the tracked files present in the work tree."""
    deadline = clock() + DEADLINE
    files = []
    for path in paths:
        full = os.path.join(root, path)
        try:
            st = os.lstat(full)
        except OSError:
            continue
        if not os.path.isfile(full):
            continue
        loc = lines(full, st.st_size) if clock() < deadline else None
        files.append((path, st.st_size, loc, language(path)))
    return files


def ranked(counts):
    """Language names by lines, then bytes, then name."""
    return sorted(counts, key=lambda n: (-counts[n][2], -counts[n][1], n))


def languages(files):
    counts = {}
    for _, size, loc, lang in files:
        if lang:
            c = counts.setdefault(lang, [0, 0, 0])
            c[0], c[1], c[2] = c[0] + 1, c[1] + size, c[2] + (loc or 0)
    total = sum(c[2] for c in counts.values()) or 1
    return [{"name": n, "files": counts[n][0], "bytes": counts[n][1], "loc": counts[n][2],
             "share": round(counts[n][2] / total, 3)} for n in ranked(counts)]


def size(files):
    dirs = {p.rsplit("/", 1)[0] for p, *_ in files if "/" in p}
    folders = set()
    for d in dirs:
        parts = d.split("/")
        folders.update("/".join(parts[:i]) for i in range(1, len(parts) + 1))
    return {"files": len(files), "dirs": len(folders), "bytes": sum(f[1] for f in files),
            "loc": sum(f[2] or 0 for f in files)}


def tree(files):
    folders = {}
    for path, _, loc, lang in files:
        parts = path.split("/")[:-1]
        for depth in range(1, min(TREE_DEPTH, len(parts)) + 1):
            entry = folders.setdefault("/".join(parts[:depth]), {"depth": depth, "files": 0, "subs": set(), "langs": {}})
            entry["files"] += 1
            if len(parts) > depth:
                entry["subs"].add(parts[depth])
            if lang:
                c = entry["langs"].setdefault(lang, [0, 0, 0])
                c[2] += loc or 0
                c[0] += 1
    keep = sorted(folders, key=lambda p: (folders[p]["depth"], -folders[p]["files"], p))[:TREE_MAX]
    return [{"path": p, "depth": folders[p]["depth"], "files": folders[p]["files"], "dirs": len(folders[p]["subs"]),
             "top_languages": ranked(folders[p]["langs"])[:3]} for p in sorted(keep)]


def walk(root):
    """(files, size, languages, tree) of the repository at ROOT."""
    files = scan(Path(root), tracked(root))
    return files, size(files), languages(files), tree(files)
