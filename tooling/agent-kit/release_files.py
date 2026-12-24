#!/usr/bin/env python3
"""The files a release installed here, and the ones a commit leaves out (#420: G408, G411, G412).

  release_files.py index ROOT   check.sh --index: a `fail:` line for the listed files the staged snapshot lacks
  release_files.py tree ROOT    plain check.sh: a `warn:` line for the listed files untracked or missing here
  release_files.py head ROOT    the background upgrade's land: a `fail:` line for the listed files its commit lacks
  release_files.py list ROOT    the listed files, one per line
  release_files.py new ROOT < BEFORE   init, at the end: one line naming the files to stage, given what
                                       `untracked ROOT` printed before it wrote (G410)
  release_files.py untracked ROOT      the untracked files here, one per line

Listed: every file the kit's record names (tooling/agent-kit/kit-files.sha256), Foundry's modules under
tooling/agent-kit/foundry/ among them (one record since 3.0.0). A path the repository decided to keep out of git
is never named; an ignored one nobody decided about is (`undecided`, #712). A refresh committed with `git add -u` and named folders once left a release's new files untracked:
every gate passed, since check.sh runs the kit from the working tree where they sat, and every other checkout and
clone lacked them (its hooks crashed at session start). A listed file that is here but untracked is named with the
`git add` that fixes it; one missing from the working tree too, with /agent-kit, which restores it (G412). Each mode
exits 1 when it names a file, else 0; nothing here writes.
"""

import fnmatch
from pathlib import Path
import re
import subprocess
import sys

RECORD = "tooling/agent-kit/kit-files.sha256"


def git(root, *args):
    r = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


def listed(root, ref=None):
    """The repository-relative paths the install record lists (the working tree's, or REF's), sorted."""
    try:
        text = git(root, "show", f"{ref}:{RECORD}") if ref else (Path(root) / RECORD).read_text()
    except OSError:
        text = None
    out = {line.split("  ", 1)[1].strip() for line in (text or "").splitlines() if "  " in line}
    return sorted(p for p in out if p and not p.startswith("/") and ".." not in Path(p).parts)


def ignored(root, paths):
    """{path: (the file holding the ignore rule, the rule)} for each of PATHS git ignores."""
    if not paths:
        return {}
    r = subprocess.run(["git", "-C", str(root), "check-ignore", "-v", "--stdin", "-z"],
                       input="\0".join(paths) + "\0", capture_output=True, text=True)
    f = r.stdout.split("\0")
    return {f[i + 3]: (f[i], f[i + 2]) for i in range(0, len(f) - 3, 4) if not f[i + 2].startswith("!")}


def deleted(root, paths):
    """Those of PATHS a commit removed while the record it left still listed them: a person's deletion. A file the kit
    itself retired leaves the record in the same commit."""
    text = git(root, "log", "-z", "-m", "--no-renames", "--diff-filter=D", "--name-only", "--format=%x01%H", "HEAD",
               "--", *[f":(literal){p}" for p in paths]) if paths else ""
    last = {}  # the newest removal of each path
    for part in (text or "").split("\x01")[1:]:
        commit, *names = part.split("\0")
        for name in names:
            last.setdefault(name.lstrip("\n"), commit)
    lists = {c: set(listed(root, c)) for c in set(last.values())}
    return {p for p, c in last.items() if p in lists[c]}


def verdict(lines, path, fold=False):
    """What the ignore LINES say of PATH itself, a deny-by-default `*` aside: "want" (`!/` and its path), the path or
    folder a plain line names to keep it out, "?" (anything else touches it: ask), or None. Every exclusion counts until
    a later `!` line names the same; of the plain ones left, the one closest to the path. Read here because git reports
    only the first ignored folder's rule: under `*` it never reaches a later line. FOLD: git ignores case here."""
    parts, want, active = path.split("/"), False, set()  # ACTIVE: the paths plain lines keep out, "?" for the rest
    levels = ["/".join(parts[:i + 1]) for i in range(len(parts))]
    for line in lines:
        keep, rule = line.startswith("!"), line.strip().removeprefix("!").removeprefix("\\")
        name = re.sub(r"^(\*\*/|/)+|(/\*{0,2})+$", "", rule)
        # As git reads them: `[^a]` is "not a", `\.` a plain dot; a class such as `[[:alpha:]]` is any one character.
        name = re.sub(r"\\(.)", r"\1", re.sub(r"\[[^]]*\[:.*?:\][^]]*\]", "?", name)).replace("[^", "[!")
        if not name or line.startswith("#"):
            continue
        if not name.strip("*"):  # the deny-all itself, or `!*/`, which may take back a folder's line
            active = {"?"} if keep and active else active
            continue
        deep = rule.lstrip("/").startswith("**/") or "/" not in rule.rstrip("/")  # git matches it at any depth
        globs = {("*/" if deep else "") + n for n in (name, name.replace("**/", ""))}  # `a/**/b` is `a/b` too
        hit = next((at for at in levels for glob in globs if fnmatch.fnmatchcase(
            *((x.lower() if fold else x) for x in (("/" if deep else "") + at, glob)))), None)
        if not hit or hit == path and rule.rstrip("*").endswith("/"):  # `<path>/` means a folder of that name
            continue
        plain = not set(name) & set("*?[")
        if not keep:
            active, want = active | {hit if plain else "?"}, False
        elif plain and not deep and hit == path:
            active, want = set(), True
        elif plain and (hit in active or all(len(hit) <= len(at) for at in active - {"?"})):
            active = active - {hit}  # names one of them, or a folder above them all
        elif active:
            active = {"?"}
    return "want" if want else max(active - {"?"}, key=len, default="?" if active else None)


def rule_of(root):
    """The function that says what the repository's .gitignore files say of a path git ignores (its SOURCE and RULE there,
    from `ignored`): as `verdict`, a nested file's answer from the root."""
    try:
        lines = (Path(root) / ".gitignore").read_text(errors="replace").splitlines()
    except OSError:
        lines = []
    fold = (git(root, "config", "--type=bool", "core.ignorecase") or "").strip() == "true"

    def says(path, source, rule):
        folder, said = Path(source).parent, verdict(lines, path, fold)
        if said is None and Path(source).name == ".gitignore" and not folder.is_absolute() and folder != Path("."):
            said = verdict([rule], Path(path).relative_to(folder).as_posix(), fold)
            said = said if said in (None, "?") else (folder / said).as_posix()
            return said, rule
        return said, next((x for x in reversed(lines) if verdict([x], path, fold) == said), rule)
    return says


def kept_out(root, paths):
    """{path: the .gitignore line} for those of PATHS the repository keeps out by their own name or a folder's. A path only
    a wildcard hides, or a person's own excludes file, is not one: whoever wrote it for the repository adds it with force."""
    says = rule_of(root)
    found = {p: says(p, *rule) for p, rule in ignored(root, paths).items()}
    return {p: line for p, (said, line) in found.items() if said not in (None, "?", "want")}


def undecided(root, paths, have):
    """(ignored, open): the git-ignored PATHS, and {path: "add" or "ask"} for those nobody decided to keep out (#712).

    Decided: the repository's .gitignore names the file, or a folder of it in which HAVE holds no listed file
    (`verdict`), or a commit deleted it while the record listed it. A bare `*`, or a person's own excludes file, says
    nothing about the repository's wish: "add". Any other rule, or a history cut short that could hide a deletion:
    "ask"."""
    rules = ignored(root, paths)
    if not rules:
        return set(), {}
    kit, out, wanted, answer = [p for p in listed(root) if p in have], {}, set(), rule_of(root)
    for path, (source, rule) in rules.items():
        says, nested = answer(path, source, rule)[0], source.endswith("/.gitignore") and not Path(source).is_absolute()
        if says == "want":
            wanted.add(path)
        elif says not in (None, "?") and (says == path or not any(p.startswith(says + "/") for p in kit)):
            continue
        unread = says is None and (nested or source == ".gitignore" and rule.strip("/*"))  # a rule not understood
        out[path] = "ask" if unread or says not in (None, "want") else "add"
    history = [p for p in out if p not in wanted]
    for path in deleted(root, history):
        out.pop(path, None)
    if history and (git(root, "rev-parse", "--is-shallow-repository") or "").strip() == "true":
        before = set(listed(root, "HEAD"))
        out.update({p: "ask" for p in history if p in out and p in before})
    return set(rules), out


def survey(root, where):
    """(plain, open): the listed paths WHERE ("index" or "head") lacks, those git does not ignore and `undecided`'s."""
    names = git(root, "ls-files", "-z") if where == "index" else git(root, "ls-tree", "-r", "-z", "--name-only",
                                                                     "HEAD")
    if names is None:
        return [], {}
    have = set(names.split("\0"))
    missing = [p for p in listed(root) if p not in have]
    # The record itself, which it does not list, matters as much as a file it lists.
    record = [RECORD] if where == "index" and RECORD not in have and (Path(root) / RECORD).is_file() else []
    kept, open_ = undecided(root, missing + record, have)  # one ask for them all, never one per path (G490)
    return [p for p in missing if p not in kept], open_


def hidden(root):
    """The untracked files git ignores here."""
    names = git(root, "ls-files", "-o", "-i", "--exclude-standard", "-z")
    return {p for p in (names or "").split("\0") if p}


def made(clone, before):
    """The unlisted files init wrote in an upgrade's private CLONE that a deny-by-default rule hides (AGENTS.md, docs,
    memory on a first setup). BEFORE: `hidden` there before init ran."""
    paths = sorted(p for p in hidden(clone) - before - {*listed(clone), RECORD} if "__pycache__" not in p)
    have = set((git(clone, "ls-files", "-z") or "").split("\0"))
    return [p for p, state in undecided(clone, paths, have)[1].items() if state == "add"]


def kept_line(root):
    """One line naming the listed files .gitignore keeps out of git on purpose, or None (G913)."""
    have = set((git(root, "ls-files", "-z") or "").split("\0"))
    plain, open_ = survey(root, "index")
    kept = [p for p in listed(root) if p not in have and p not in plain and p not in open_]
    return (f"{len(kept)} kit file(s) are kept out of git by .gitignore, so clones and upgrades go without them: "
            f"{', '.join(kept[:5])}{f' and {len(kept) - 5} more' if len(kept) > 5 else ''}. To have the kit commit one, add "
            "the line `!/<its path>` to .gitignore") if kept else None


def left_out(root, where):
    """(here, gone): the listed paths WHERE lacks and nobody decided to keep out, split by whether the working tree
    has them."""
    plain, open_ = survey(root, where)
    missing = sorted([*plain, *open_])
    here = [p for p in missing if (Path(root) / p).is_file()]
    return here, [p for p in missing if p not in here]


def said_ignored(root, open_):
    """The line naming the listed files .gitignore hides and nobody decided about, with both ways out (#712)."""
    here = [p for p in sorted(open_) if (Path(root) / p).is_file()]
    gone = [p for p in sorted(open_) if p not in here]
    fix = ([f"Commit them: git add -f -- {' '.join(here)}"] if here else []) + (
        [f"Missing from this checkout too, /kit upgrade restores and commits them: {' '.join(gone)}"] if gone else [])
    return (f"{len(open_)} release file(s) are ignored by git and missing from the commit, so every other checkout and "
            f"clone lacks them (#712). {'. '.join(fix)}. To keep one out on purpose, add the line `/<its path>` to "
            ".gitignore")


def unclear(root):
    """Why an upgrade cannot tell whether an ignored release file is meant to stay out, with the two choices, or None."""
    ask = sorted(p for p, state in survey(root, "index")[1].items() if state == "ask")
    return (f"{len(ask)} release file(s) are ignored by git and in no commit, and nothing says whether that is meant: "
            f"{', '.join(ask)}. For each, add one line at the end of .gitignore and commit it, then retry: "
            f"`!/<path>` to have the kit commit it (`!/{ask[0]}`), or `/<path>` to keep it out (`/{ask[0]}`)"
            ) if ask else None


def said(here, gone, what):
    """The lines naming them, with the fix."""
    out = []
    if here:
        out.append(f"{len(here)} release file(s) here are not in {what}, so every other checkout and clone lacks them "
                   f"(#420): {', '.join(here)}. Stage them: git add -- {' '.join(here)}")
    if gone:
        out.append(f"{len(gone)} release file(s) the install records list are missing from this checkout: "
                   f"{', '.join(gone)}. /agent-kit restores them and commits them (a repair when the versions match)")
    return out


def untracked(root):
    names = git(root, "ls-files", "-z", "-o", "--exclude-standard")
    return sorted(p for p in (names or "").split("\0") if p)


def new(root, before):
    """init's closing line: the files this run left untracked (new here, or a release file never committed)."""
    was = set(before)
    fresh = [p for p in untracked(root) if p not in was]
    plain, open_ = survey(root, "index")
    paths = sorted({*fresh, *(p for p in plain if (Path(root) / p).is_file())})
    open_ = missing_at(root, "HEAD", open_)  # one HEAD has is a deletion staged just now
    ignored_line = f"init: {said_ignored(root, open_)}" if open_ else None
    if not paths:
        return ignored_line
    return (f"init: {len(paths)} new file(s) to commit with the kit (by path, never `git add -A` in a shared "
            f"checkout): git add -- {' '.join(paths)}" + (f"\n{ignored_line}" if ignored_line else ""))


def missing_at(root, ref, paths):
    """The PATHS the tree of REF lacks (all of them when REF is unknown)."""
    names = git(root, "ls-tree", "-r", "-z", "--name-only", ref)
    have = set(names.split("\0")) if names is not None else set()
    return [p for p in paths if p not in have]


def main(argv):
    if len(argv) != 2 or argv[0] not in ("index", "tree", "head", "list", "new", "untracked"):
        print(__doc__, file=sys.stderr)
        return 2
    mode, root = argv[0], Path(argv[1])
    if mode == "list":
        print("\n".join(listed(root)))
        return 0
    if mode == "untracked":
        print("\n".join(untracked(root)))
        return 0
    if mode == "new":
        line = new(root, sys.stdin.read().splitlines())
        if line:
            print(line)
        return 0
    plain, open_ = survey(root, "head" if mode == "head" else "index")
    open_ = missing_at(root, "HEAD", open_)  # one HEAD has is a deletion staged just now, not a file left out
    here = [p for p in plain if (root / p).is_file()]
    gone = [p for p in plain if p not in here]
    what = {"index": "the staged snapshot", "tree": "git (untracked)", "head": "the commit"}[mode]
    lines = said(here, gone, what)
    for line in lines:
        print(("warn: " if mode == "tree" else "fail: ") + line)
    if open_:  # a warning, in every mode but the land's: the repository's everyday commits are not held up for it
        print(("fail: " if mode == "head" else "warn: ") + said_ignored(root, open_))
    if mode == "tree" and (kept := kept_line(root)):
        print("warn: " + kept)
    elif not lines and not open_ and mode != "head":
        print(f"ok: every release file the install records list is in {what if mode == 'index' else 'git'}")
    return 1 if lines or open_ else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
