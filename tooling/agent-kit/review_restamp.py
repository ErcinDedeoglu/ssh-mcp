"""Keep a repository's cohesion reviews valid across a kit refresh that only touched the kit's own blocks.

  review_restamp.py before TARGET STATE [--by NAME]  # before the write: which reviews hold, and the text they bind
  review_restamp.py after TARGET STATE [--by NAME]   # after it: restamp each one whose only change is the kit's text

A cohesion review (quality/cohesion-reviews.json, see references/quality.md) binds to its file's SHA-256, so the
refresh of a managed block (`<!-- agent-kit:<tag>:begin -->` ... `end -->`, the kit's text) used to invalidate the
review of a curated AGENTS.md and send an agent to restamp it by hand. Only a review that held before init is
restamped, and only when the file without its managed blocks is unchanged (a line someone wrote inside a block, which
init keeps right after it, counts as the block's): an authored change, or a review that was already stale, stays for
a person. The hash is replaced as text, so the file keeps its own formatting; every review bound to that hash (two
of one file, or of a file and its copy) must take the same new one. A review that held before init and that init
made stale without restamping it is named, with why. The root AGENTS.md of a kit before 1.14 is compared as init
lays it out (standing_rules_legacy.adopt): moving the tracked rules into the rules block is the kit's own change,
which leaves every line a person wrote word for word. `reviews` (or `entries`, `files`) is a list of rows with a `path`,
or a dict keyed by path; the file is written back in the shape it has. A file this can read no review in is left alone
and named; this never fails init.

NAME (`--by`, init by default) is who wrote, for the lines. Run from the skill folder by init.sh; installed in
tooling/agent-kit/ for a tool that writes the kit's own entries outside init.
"""

import hashlib
import importlib.util
import json
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent

REVIEWS = Path("quality") / "cohesion-reviews.json"
SKILLS = "the kit's own entries"
BLOCK = re.compile(r"<!-- agent-kit:([a-z0-9-]+):begin -->.*?<!-- agent-kit:\1:end -->", re.S)
END = re.compile(r"<!-- agent-kit:[a-z0-9-]+:end -->\s*$")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def authored(data, moved=()):
    """The file's text without the kit's managed blocks: what a person wrote. moved: lines that were inside a block
    before init, which a run right after a block's end marker may hold now (managed_block.py keeps them there)."""
    keep = {line.strip() for line in moved if line.strip()}
    lines, after_end = [], False
    for line in data.decode("utf-8", "replace").splitlines():
        if after_end and line.strip() in keep:
            continue
        after_end = bool(END.search(line))
        lines.append(line)
    text = BLOCK.sub("", "\n".join(lines))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(line.rstrip() for line in text.splitlines())).strip()


def load(name):
    """A kit module beside this one (kit_import.py: siblings load by path, under private names)."""
    spec = importlib.util.spec_from_file_location("agent_kit_kit_import", HERE / "kit_import.py")
    if spec.name not in sys.modules:
        spec.loader.exec_module(sys.modules.setdefault(spec.name, importlib.util.module_from_spec(spec)))
    return sys.modules[spec.name].load(name)


def settings(path):
    """The kit writes no harness settings file: no path has entries to separate."""
    return False


def text_of(path, data, moved=()):
    """What a person wrote in PATH: the repository's entries of the settings file, any other file's text without
    the kit's managed blocks."""
    return authored(data, moved)


def adopted(target, path, data):
    """The root AGENTS.md (or a link to it, like CLAUDE.md) as init lays it out (a pre-1.14 layout's tracked rules
    moved into the rules block, an earlier kit's stale line replaced, there and in the memory files that had one); any
    other file, or one this cannot adopt, as it is."""
    try:
        stale = load("stale_rule_lines")
        for rel in stale.LINES:
            if (target / path).resolve() == (target / rel).resolve():
                data = stale.fresh(rel, data)[0]
    except Exception:  # noqa: BLE001 - only the skill has that module, and this never fails init
        pass
    try:
        if (target / path).resolve() != (target / "AGENTS.md").resolve():
            return data
        legacy = load("standing_rules_legacy")
        return legacy.adopt(data.decode("utf-8", "replace"))[0].encode()
    except Exception:  # noqa: BLE001 - this never fails init
        return data


def changed(old, new):
    """The first line that differs, shortened: where to look."""
    a, b = old.splitlines(), new.splitlines()
    line = next((y or x for x, y in zip(a, b) if x != y), None)
    if line is None:
        line = b[len(a)] if len(b) > len(a) else a[len(b)]
    return f"first change: {line.strip()[:80]!r}"


def reviews(target):
    try:
        data = json.loads((target / REVIEWS).read_text())
    except (OSError, ValueError):
        return []
    return rows(data)


def held(data):
    """What holds the reviews in DATA, the parsed file: a list of rows, or a dict keyed by path. Under `reviews`, or
    `entries` or `files` as an earlier quality checker wrote it (#867), or at the top."""
    if not isinstance(data, dict):
        return data
    named = [data[k] for k in ("reviews", "entries", "files") if isinstance(data.get(k), (dict, list))]
    return next((h for h in named if h), named[0] if named else data)


def rows(data):
    """The reviews of DATA, the parsed file: a dict each, with `path` and `sha256`, whichever shape the file has."""
    rows = held(data)
    if isinstance(rows, dict):  # keyed by path: {"reviews": {"<path>": {"sha256": ...}}}
        rows = [{"path": path, **r} for path, r in rows.items() if isinstance(r, dict)]
    return [r for r in rows or [] if isinstance(r, dict) and isinstance(r.get("path"), str)
            and re.fullmatch(r"[0-9a-f]{64}", str(r.get("sha256", "")))]


def lines(target, path):
    try:
        return (target / path).read_bytes().count(b"\n")
    except OSError:
        return None


def before(target, state, by="init"):
    held, found = {}, reviews(target)
    try:
        unread = not found and b"sha256" in (target / REVIEWS).read_bytes()
    except OSError:
        unread = False
    if unread:
        print(f"review_restamp: no review in {REVIEWS.as_posix()} could be read, so none is renewed when {by} changes a "
              "reviewed file: keep them under `reviews`, each with its `path` and `sha256`")
    for review in found:
        path = target / review["path"]
        try:
            data = path.read_bytes()
        except OSError:
            continue
        if digest(data) == review["sha256"]:
            text = data.decode("utf-8", "replace")
            inside = [line for m in BLOCK.finditer(text) for line in m.group(0).splitlines()[1:-1]]  # no markers
            held[review["path"]] = {"sha256": review["sha256"],
                                    "authored": text_of(review["path"], adopted(target, review["path"], data)),
                                    "inside": inside}
    Path(state).write_text(json.dumps({"held": held}))
    return 0


def after(target, state, by="init"):
    try:
        saved = json.loads(Path(state).read_text())
    except (OSError, ValueError):
        return 0
    held = saved.get("held", {}) if isinstance(saved, dict) else {}
    plan, stale = {}, []  # plan: old hash -> {path: new hash}
    for path, old in held.items():
        try:
            data = (target / path).read_bytes()
        except OSError:
            continue
        new = digest(data)
        if new == old["sha256"]:
            continue
        now = text_of(path, data, old.get("inside", ()))
        if now == old["authored"]:
            plan.setdefault(old["sha256"], {})[path] = new
        elif settings(path):
            stale.append((path, f"{by} changed entries that are not the kit's "
                                f"({changed(old['authored'], now)})"))
        else:
            stale.append((path, f"{by} changed its text outside the kit's managed blocks "
                                f"({changed(old['authored'], now)})"))
    rows = reviews(target)
    text = (target / REVIEWS).read_text() if plan else ""
    restamped = []
    for old, paths in plan.items():
        bound = [r["path"] for r in rows if r["sha256"] == old]  # every review bound to this hash
        news = {paths.get(p) for p in bound}
        why = (f"its hash is also the review of {', '.join(sorted(set(bound) - set(paths)))}, which {by} did not "
               "change the same way" if None in news else
               f"the files reviewed under its hash ({', '.join(sorted(paths))}) changed differently" if len(news) > 1
               else f"its hash appears {text.count(old)} times in {REVIEWS.as_posix()}, not once per review"
               if text.count(old) != len(bound) else None)
        if why:
            stale.extend((p, why) for p in paths)
            continue
        text = text.replace(old, news.pop())
        restamped.extend(paths)
    if restamped:
        (target / REVIEWS).write_text(text)
    for path in sorted(restamped):
        print(f"review_restamp: restamped the cohesion review of {path}: {by} changed only "
              + (SKILLS if settings(path) else "its managed blocks"))
    for path, why in sorted(stale):
        print(f"review_restamp: the cohesion review of {path} went stale and was not restamped: {why}; "
              "review the file again, rewrite its rationale for what the file holds now (never append to it), and "
              "record its new hash")
    return 0


def main(argv):
    by = argv[4] if len(argv) == 5 and argv[3] == "--by" and argv[4].strip() else "init"
    if len(argv) not in (3, 5) or argv[0] not in ("before", "after") or (len(argv) == 5 and by == "init"):
        print(__doc__, file=sys.stderr)
        return 2
    try:
        return {"before": before, "after": after}[argv[0]](Path(argv[1]).resolve(), argv[2], by)
    except OSError as e:
        print(f"review_restamp: {argv[0]} skipped ({e})")
        return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
