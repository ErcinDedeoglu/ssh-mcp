#!/usr/bin/env python3
"""Shared-clone rules the DSH policy applies to each tool call: keep a shared clone's index and working tree safe
while several sessions use it.

In the main worktree of the session's own clone (never a linked worktree, a submodule or another repository):
- everyone: a whole-tree discard is refused (`git reset --hard`, `git checkout -f` or `-- .`, `git switch
  --discard-changes`, `git restore .`, `git clean -f`, `git stash` with no paths or `.`): it throws away other
  sessions' uncommitted work. So is `--autostash` on merge, rebase or pull, which stashes it all. Sync by merge
  (docs/PARALLEL.md) and drop only your own paths by name;
- a delegated agent: `git add`, `commit`, `reset`, `restore --staged`, `rm` and `stash`
  (but `stash list|show`) are refused: the shared index is the lead's. Work in your own worktree (`tooling/agent-kit/worktree.py
  start NAME`), or land files written in the clone with `worktree.py carry NAME PATH... -m MSG --push`.
- with lanes (lanes.py): an Edit or Write into another lane's home `memory/lanes/<KEY>/` is refused; a lane
  writes only its own home and tells others through its NOTICES.md. A Read of another lane's private record is
  refused unless the reading lane is an `observer`; every lane may read every NOTICES.md.
- gate stamps (gate_stamp.py): in any repository, a tool call or command naming the clone's stamp secret, stamps
  or verdicts (`.git/agent-kit/gate-secret`, `stamps/`, `verdicts/`) is refused; only `gate_stamp.py record`,
  which runs the gates, writes a stamp. A command that provably only reads stamps or verdicts passes (stamp_reads).
Commands are read (guard_command_parser.py) with a shell tokenizer (a quoted `|` or `;` is not a separator) and followed into `bash -c`,
`sh -c`, `eval`, `$( )`, backticks and wrappers (`env`, `sudo`, `command`, `xargs`, ...); options match the way git
reads them, abbreviations (`--ha`), bundles (`-fd`, `-SW`) and all. A heredoc's body is data unless a shell reads it
as its script (`bash <<'EOF'`), and a redirection's target is no argument (guard_redirections.py).
`verdict(command, cwd, subagent)`, `stamp_verdict(text, reads)`, `lane_access_verdict(path, write)` are the pure rules;
the DSH bundle's policy (agent-kit/dsh/host/policy/policy.py) calls them before each tool call.
"""

import importlib.util
import os
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]
(DEPTH, GIT_GLOBAL_WITH_VALUE, SEPARATORS, SHELLS, WRAPPERS, git_calls, has_opt, paths_of, simple_commands,
 substitutions) = kit.names("guard_command_parser",  # the parser's names stay reachable here
    "DEPTH GIT_GLOBAL_WITH_VALUE SEPARATORS SHELLS WRAPPERS git_calls has_opt paths_of simple_commands substitutions")
is_main_worktree, main_clone, out = kit.names("landed", "is_main_worktree main_clone out")

SUBAGENT_REFUSED = {"add", "commit", "reset", "stash", "rm"}
ALT = ("work in your own worktree: `python3 tooling/agent-kit/worktree.py start <name>`; land files written in "
       "the clone: `python3 tooling/agent-kit/worktree.py carry <name> <paths> -m <msg> --push`")


def whole_tree_discard(args):
    sub, rest = args[0], args[1:]
    paths = paths_of(rest)
    every = any(p in (".", ":/", "*", ":/*", "./") for p in paths)
    if sub == "reset" and has_opt(rest, "--hard"):
        return True
    if sub in ("checkout", "switch") and (has_opt(rest, "--force", "f") or has_opt(rest, "--discard-changes")):
        return True
    if sub == "checkout" and every:
        return True
    if sub == "restore" and every and (has_opt(rest, "--worktree", "W") or not has_opt(rest, "--staged", "S")):
        return True
    if sub == "clean" and has_opt(rest, "--force", "f"):
        return True
    if sub == "stash" and (not rest or rest[0] in ("push", "save") or rest[0].startswith("-")):
        words = rest[1:] if rest and rest[0] in ("push", "save") else list(rest)
        for k in range(len(words) - 1, -1, -1):  # an option's value is not a path
            if words[k] in ("-m", "--message", "--pathspec-from-file") and k + 1 < len(words) and "--" not in words[:k]:
                del words[k:k + 2]
        named = paths_of(words)
        if any(w.startswith("--pathspec-from-file") for w in rest):
            named = named or ["<file>"]
        if rest and rest[0] == "save":
            named = []  # `stash save <message>`: the words are a message, never paths
        return not named or any(p in (".", ":/", "*", ":/*", "./") for p in named)
    return False


def autostash(args):
    sub, rest = args[0], args[1:]
    return sub in ("merge", "rebase", "pull") and has_opt(rest, "--autostash")


def verdict(command, cwd, subagent, shared=is_main_worktree):
    """None to allow, else the refusal text."""
    for at, args in git_calls(command, cwd):
        sub = args[0]
        if sub not in SUBAGENT_REFUSED | {"checkout", "switch", "restore", "clean", "merge", "rebase", "pull"}:
            continue
        if not os.path.isdir(at) or not shared(at):
            continue
        if whole_tree_discard(args):
            return (f"refused `git {' '.join(args)}` in the shared clone {at}: it discards every session's "
                    f"uncommitted work. Sync by merge (docs/PARALLEL.md); drop only your own paths by name.")
        if autostash(args):
            return (f"refused `git {' '.join(args)}` in the shared clone {at}: --autostash stashes every "
                    f"session's uncommitted work and may not put it back. Merge without it (git merge, then commit).")
        read_only = sub == "stash" and len(args) > 1 and args[1] in ("list", "show")
        staged = sub == "restore" and has_opt(args[1:], "--staged", "S")
        if subagent and not read_only and (sub in SUBAGENT_REFUSED or staged):
            return f"refused `git {' '.join(args)}` for a subagent in the shared clone {at}; {ALT}."
    return None


def shared_main(project):
    """The predicate: AT is the main worktree of the session's own clone (PROJECT's), not a submodule. Git runs
    only when a command has a git call worth judging: most Bash calls have none."""
    found = []

    def check(at):
        if not found:
            found.append(main_clone(project))
        home = found[0]
        if home is None or out(at, "rev-parse", "--show-superproject-working-tree"):
            return False  # outside the project, or a submodule: its own repository
        return is_main_worktree(at) and os.path.realpath(str(main_clone(at) or "")) == os.path.realpath(str(home))
    return check


EDITS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
STAMP_FILES = re.compile(r"gate-secret|agent-kit[/\\]+(stamps|verdicts)\b", re.I)  # macOS ignores case
SECRET = re.compile(r"gate-secret", re.I)
STORE_FILES = re.compile(r"agent-kit[/\\]+(gate-secret|stamps|verdicts)\b", re.I)  # in a path with its links followed
# The one command shape that may read stamps or verdicts, matched on the raw text: `PROGRAM OPTIONS PATHS`, one space
# between words, `2>/dev/null` allowed at the end. No character here means anything to a shell, so a word is the
# argument the program gets. A PATH part never starts with `-` and is never `.` or `..`. The first stamps or verdicts
# folder in a path is the one that counts: one way to match, so no command makes this slow.
PART = r"\.?[A-Za-z0-9_][A-Za-z0-9_.-]*"
STORE = r"agent-kit/(?:stamps|verdicts)"
PATHS = rf"(?: (?:/|\./)?(?:(?!{STORE}[ /]){PART}/)*{STORE}(?:/{PART})*/?)+"
READS = re.compile("(?:" + "|".join((
    rf"ls(?: -[1AFSadhlrt]+)*{PATHS}", rf"stat{PATHS}", rf"du(?: -[hks]+)*{PATHS}", rf"cat(?: -n)?{PATHS}",
    rf"(?:head|tail)(?: -[0-9]+| -[cn] [0-9]+)?{PATHS}", rf"wc(?: -[clw]+)*{PATHS}",
    rf"grep(?: -[EFHchilnovwx]+)* [A-Za-z0-9_]+{PATHS}",
    rf"find{PATHS}(?: -(?:maxdepth|mindepth) [0-9]+| -type [df]| -m(?:min|time) [+-]?[0-9]+| -name {PART}| -print)*",
)) + r")(?: 2>/dev/null)?")


def stamp_reads(command, cwd="."):
    """True only when the whole COMMAND is one READS shape that does not name the secret, and every path in it, its
    links followed from CWD, stays in a stamps or verdicts folder: every other form keeps the refusal (#707)."""
    if not READS.fullmatch(command) or SECRET.search(command):
        return False
    real = [os.path.realpath(os.path.join(cwd, word)) for word in command.split(" ") if STAMP_FILES.search(word)]
    return all((at := STORE_FILES.search(path)) and not SECRET.search(at[0]) for path in real)


def stamp_verdict(text, reads=lambda text: False):
    """None to allow, else the refusal: a stamp is written by running the gates, never by hand. READS says whether
    TEXT only reads (stamp_reads, for a shell command)."""
    if text and STAMP_FILES.search(text) and not reads(text):
        return ("refused: the gate-stamp secret, stamps and verdicts are written only by "
                "`python3 tooling/agent-kit/gate_stamp.py record`, which runs the gates first. Run that, or "
                "commit and let the hook run the full gates.")
    return None
LANE_HOME = re.compile(r"^memory/lanes/([^/]+)/")


def lane_verdict(rel, own, write, observer=False):
    """None to allow, else the refusal. A lane writes only its own home (`memory/lanes/<KEY>/`); it reads another
    lane's home only through its NOTICES.md, unless it is an observer (then it reads every home, read-only)."""
    m = LANE_HOME.match(rel or "")
    if not m or own is None or m.group(1) == own:
        return None
    other = m.group(1)
    if write:
        return (f"refused: {rel} is lane {other}'s home, written only by that lane's sessions. Your lane is "
                f"{own}: write in memory/lanes/{own}/, tell other lanes in memory/lanes/{own}/NOTICES.md, or ask "
                f"lane {other}'s session.")
    if observer or rel == f"memory/lanes/{other}/NOTICES.md":
        return None
    return (f"refused: {rel} is lane {other}'s private record. Lane {own} reads only "
            f"memory/lanes/{other}/NOTICES.md (an observer lane may read every home).")


def lane_access_verdict(path, write):
    path = os.path.abspath(os.path.expanduser(path))
    probe = os.path.dirname(path)
    while not os.path.isdir(probe) and probe != os.path.dirname(probe):
        probe = os.path.dirname(probe)
    up = probe  # no git for the common case: the nearest checkout has no lanes registry
    while not os.path.exists(os.path.join(up, ".git")) and up != os.path.dirname(up):
        up = os.path.dirname(up)
    if not os.path.isfile(os.path.join(up, "memory", "lanes", "lanes.json")):
        return None
    top = out(probe, "rev-parse", "--show-toplevel")
    if not top or not (Path(top) / "memory" / "lanes" / "lanes.json").is_file():
        return None
    lanes = kit.load("lanes")  # only repositories with lanes need it
    try:
        own = lanes.own_key(top)
        observer = bool(own and (lanes.settings(top, own) or {}).get("observer"))
    except (lanes.LaneError, ValueError):
        return None
    rel = os.path.relpath(os.path.realpath(path), os.path.realpath(top))
    return lane_verdict(rel, own, write, observer)
