"""Portable sidecar ownership: one committed mapping for generator and gates."""
import importlib.util
import sys
import hashlib
import json
import os
import shlex
from pathlib import Path, PurePosixPath
import re
import subprocess
sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]

CONFIG = "tooling/agent-kit/knowledge.json"
RECORDS = ("NOTES.md", "RUNBOOK.md", "STEERS.md", "HISTORY.md",
           "MEMORY.md", "LESSONS.md", "DECISIONS.md")
HUB = "docs/submodules/AGENTS.md"


class Tree:
    def __init__(self, root, index=False):
        self.root = Path(root).resolve()
        self.index = index
        self.env = dict(os.environ)
        # Preserve an alternate index: it is the actual proposed commit.
        for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_PREFIX"):
            self.env.pop(key, None)
        self.entries, unmerged = {}, []
        for row in self.git("ls-files", "--stage", "-z", optional=True).split("\0"):
            if row:
                info, path = row.split("\t", 1)
                mode, oid, stage = info.split()
                if stage != "0":
                    if path not in unmerged:
                        unmerged.append(path)
                    continue
                self.entries[path] = (mode, oid)
        if unmerged:
            raise ValueError(f"unmerged index: {', '.join(unmerged)}: resolve each conflict, then stage the resolved "
                             f"paths ({shlex.join(['git', 'add', '--', *unmerged])}) and run this again")
        self.paths = set(self.entries)
        self.merge_heads = None
        self.daily_sources, self.daily_history = None, {}
        self.blobs = {}
        self.batch = None
        self.parsed, self.asked = ("", []), {}  # the .gitmodules text parsed last and its paths; before()'s answers
        # HEAD's blob ids, loaded once: equal ids mean equal bytes, so most changed()
        # answers need no read at all (one git process per file made big trees slow).
        self.head_oids = self.tree_oids("HEAD")
        if not index:
            self.paths.update(filter(None, self.git("ls-files", "--others",
                              "--exclude-standard", "-z", optional=True).split("\0")))

    def git(self, *args, optional=False):
        r = subprocess.run(["git", "-C", str(self.root), *args], env=self.env,
                           capture_output=True, text=True)
        if r.returncode and not optional:
            raise ValueError(r.stderr.strip() or f"git failed: {args}")
        return r.stdout if not r.returncode else ""

    def tree_oids(self, rev):
        """{path: (mode, blob id)} of a commit's blobs, from one `git ls-tree`; {} when rev does not resolve."""
        oids = {}
        for row in self.git("ls-tree", "-r", "-z", rev, optional=True).split("\0"):
            if row:
                info, path = row.split("\t", 1)
                mode, kind, oid = info.split()
                if kind == "blob":
                    oids[path] = (mode, oid)
        return oids

    def read(self, path):
        """The proposed text of path. Bytes are decoded as blob() does (no newline rewriting, undecodable bytes
        replaced), so the index, the working tree, HEAD and MERGE_HEAD compare alike and a binary file never
        raises."""
        if self.index:
            entry = self.entries.get(path)
            return self.blob(entry[1]) if entry and entry[0] in {"100644", "100755"} else ""
        p = self.root / path
        safe_path(self.root, path)
        return p.read_bytes().decode("utf-8", errors="replace") if p.is_file() else ""

    def blob(self, oid):
        """Blob text through one `git cat-file --batch` process, cached. A reply cut short raises: a gate never
        judges a partial file."""
        if oid not in self.blobs:
            if self.batch is None:
                self.batch = subprocess.Popen(["git", "-C", str(self.root), "cat-file", "--batch"], env=self.env,
                                              stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            self.batch.stdin.write(oid.encode() + b"\n")
            self.batch.stdin.flush()
            head = self.batch.stdout.readline().split()
            if len(head) != 3 or head[1] != b"blob":
                self.blobs[oid] = self.git("cat-file", "blob", oid)
            else:
                data = self.batch.stdout.read(int(head[2]) + 1)
                if len(data) != int(head[2]) + 1:
                    raise ValueError(f"git cat-file --batch cut blob {oid} short")
                self.blobs[oid] = data[:-1].decode("utf-8", errors="replace")
        return self.blobs[oid]

    def close(self):
        if self.batch is not None:
            self.batch.stdin.close()
            self.batch.wait()
            self.batch.stdout.close()
            self.batch = None

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass

    def oid_now(self, path):
        """Blob id of the proposed content (index entry, or the working file hashed as git does)."""
        if self.index:
            entry = self.entries.get(path)
            return entry[1] if entry else None
        p = self.root / path
        if not p.is_file() or p.is_symlink():
            return None
        data = p.read_bytes()
        digest = hashlib.sha256 if len(self.entries.get(path, (None, ""))[1]) == 64 else hashlib.sha1
        return digest(b"blob %d\0" % len(data) + data).hexdigest()

    def before(self, path):
        head = self.head_oids.get(path)
        if head and head[0] in {"100644", "100755"}:
            return self.blob(head[1])
        if path not in self.asked:
            self.asked[path] = self.git("show", f"HEAD:{path}", optional=True)
        return self.asked[path]

    def merging(self):
        """Read this worktree's MERGE_HEAD file: rev-parse --verify sees only its first commit."""
        if self.merge_heads is None:
            name = self.git("rev-parse", "--git-path", "MERGE_HEAD", optional=True).rstrip("\n")
            state = self.root / name
            self.merge_heads = state.read_text().splitlines() if name and state.is_file() else []
            if any(not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", h) for h in self.merge_heads):
                raise ValueError("invalid MERGE_HEAD")
            self.merge_oids = [self.tree_oids(h) for h in self.merge_heads]
        return bool(self.merge_heads)

    def merged(self, path):
        """Incoming versions of path, read through blob() just like the index."""
        if not self.merging():
            return ()
        if DAILY_PATH.search(path):
            versions = kit.load("daily_context_blocks").merge_sources(self, path)
            return tuple(body for head, source, body in versions if head != "HEAD" or source != path)
        return tuple(self.blob(side[path][1]) for side in self.merge_oids if path in side)

    def changed(self, path):
        head, oid = self.head_oids.get(path), self.oid_now(path)
        if head and head[1] == oid:
            return False
        if not self.merging():
            return self.read(path) != self.before(path)
        # Compare bytes by id: two different binary edits can decode to the same text.
        if any(oid == side.get(path, (None, None))[1] for side in self.merge_oids):
            return False
        # The union rule and the review gate must count shared history the same way.
        if DAILY_PATH.search(path):
            return kit.load("daily_context_blocks").adds_lines(self, path)
        return True

    def modules(self):
        text = self.read(".gitmodules")  # read on every call, parsed once: callers ask per changed file
        if text != self.parsed[0]:
            self.parsed = (text, self.module_paths(text))
        for path in self.parsed[1]:
            safe_path(self.root, path)
        return list(self.parsed[1])

    def module_paths(self, text):
        r = subprocess.run(["git", "config", "--null", "--file", "-", "--get-regexp",
                            r"^submodule\..*\.path$"], input=text, env=self.env, capture_output=True, text=True)
        if r.returncode not in (0, 1):
            raise ValueError("invalid .gitmodules: " + r.stderr.strip())
        paths = [row.split("\n", 1)[1] for row in r.stdout.split("\0") if row]
        if len(paths) != len(set(paths)):
            raise ValueError("duplicate submodule paths")
        return sorted(paths)


# A dated log is <base>/daily/<date>.md (one shared file per owner and day) or
# <base>/daily/<date>/<stream>.md (one file per work stream, so parallel sessions and
# clones never append to the same file). Streams are kebab-case.
DATE = re.compile(r"\d{4}-\d{2}-\d{2}")
STREAM = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
DAILY_PATH = re.compile(r"(?:^|/)daily/\d{4}-\d{2}-\d{2}(?:\.md|/[a-z0-9]+(?:-[a-z0-9]+)*\.md)$")


def is_daily(path, base):
    rest = path[len(base) + 7:].split("/") if path.startswith(base + "/daily/") else []
    if len(rest) == 1:
        return rest[0].endswith(".md") and bool(DATE.fullmatch(rest[0][:-3]))
    return (len(rest) == 2 and bool(DATE.fullmatch(rest[0])) and rest[1].endswith(".md")
            and bool(STREAM.fullmatch(rest[1][:-3])))


def daily_logs(tree, base):
    if tree.index:
        return sorted(p for p in tree.paths if is_daily(p, base))
    folder = tree.root / base / "daily"
    found = [*folder.glob("????-??-??.md"), *folder.glob("????-??-??/*.md")]
    return sorted(p for p in (str(f.relative_to(tree.root)) for f in found) if is_daily(p, base))


def safe_path(root, path):
    if not isinstance(path, str) or not path or str(PurePosixPath(path)) != path:
        raise ValueError(f"non-canonical path: {path!r}")
    if path.startswith(("/", "~")) or any(p in {".", "..", ".git"} for p in path.split("/")):
        raise ValueError(f"unsafe path: {path}")
    if any(c in path for c in "\n\r\t\\`|<>\0"):
        raise ValueError(f"unsupported path characters: {path!r}")
    p = Path(root)
    for part in path.split("/"):
        p /= part
        if p.is_symlink():
            raise ValueError(f"symlink in knowledge path: {path}")
    return path


def overlaps(a, b):
    return a == b or a.startswith(b + "/") or b.startswith(a + "/")


def resolve(tree, discover=False):
    modules = tree.modules()
    raw = tree.read(CONFIG)
    if not raw and (CONFIG in tree.paths or (not tree.index and (tree.root / CONFIG).exists())):
        raise ValueError(f"{CONFIG}: empty configuration")
    data = json.loads(raw) if raw else {"version": 1, "layout": "docs", "root": "docs/submodules", "sidecars": {}}
    if not isinstance(data, dict) or set(data) != {"version", "layout", "root", "sidecars"} or type(data["version"]) is not int or data["version"] != 1:
        raise ValueError(f"{CONFIG}: expected version, layout, root, sidecars (version 1)")
    if data["layout"] not in {"docs", "beside"} or not isinstance(data["sidecars"], dict):
        raise ValueError(f"{CONFIG}: invalid layout or sidecars")
    safe_path(tree.root, data["root"])
    if discover and not raw:
        preference = os.environ.get("AGENT_KIT_SIDECAR_LAYOUT") or tree.git(
            "config", "--get", "agentkit.sidecarlayout", optional=True).strip()
        if preference:
            if preference not in {"docs", "beside"}:
                raise ValueError("agentkit.sidecarlayout must be docs or beside")
            data["layout"] = preference
        else:
            beside = any((tree.root / (p + ".agent")).is_dir() for p in modules)
            central = any((tree.root / data["root"] / p.replace('/', '-')).is_dir() for p in modules)
            if beside and not central:
                data["layout"] = "beside"
    mapping = dict(data["sidecars"])
    orphaned = set(mapping) - set(modules)
    if orphaned:
        raise ValueError(f"{CONFIG}: removed submodules need explicit archive/mapping review: {sorted(orphaned)}")
    for path in modules:
        if path not in mapping:
            if not discover:
                raise ValueError(f"{CONFIG}: missing mapping for {path}; run submodules.sh")
            central = f"{data['root']}/{path.replace('/', '-')}"
            beside = path + ".agent"
            existing = [p for p in (central, beside) if (tree.root / p).exists()]
            if len(existing) > 1:
                raise ValueError(f"ambiguous sidecars for {path}: {existing}; map explicitly in {CONFIG}")
            mapping[path] = existing[0] if existing else (beside if data["layout"] == "beside" else central)
    for module, dest in mapping.items():
        safe_path(tree.root, dest)
        if any(overlaps(dest, sm) for sm in modules) or overlaps(dest, "tooling/agent-kit"):
            raise ValueError(f"sidecar overlaps protected tree: {module} -> {dest}")
        if dest in {"docs", "memory", "openspec"} or dest == str(Path(HUB).parent):
            raise ValueError(f"sidecar must have its own directory: {dest}")
        for other, other_dest in mapping.items():
            if other != module and overlaps(dest, other_dest):
                raise ValueError(f"sidecar collision: {module}, {other}; choose explicit distinct mappings")
    if modules and any(overlaps(str(Path(HUB).parent), sm) for sm in modules):
        raise ValueError("submodule overlaps the knowledge hub; choose a superproject kit layout first")
    data["sidecars"] = dict(sorted(mapping.items()))
    return data


if __name__ == "__main__":
    try:
        tree = Tree(sys.argv[1])
        for module in tree.modules():
            if any(overlaps(module, p) for p in ("docs", "memory", "openspec", "tooling/agent-kit", ".githooks", ".github", ".opencode", ".claude")):
                raise ValueError(f"submodule {module} overlaps installed kit paths; choose a superproject layout before init")
        data = resolve(tree, discover=True)
        load_projects = kit.load("project_layout").load
        load_projects(tree, data["sidecars"])
        print(json.dumps(data, indent=2))
    except (ValueError, OSError, TypeError) as exc:
        raise SystemExit(f"fail: knowledge layout: {exc}")
