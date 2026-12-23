"""The shared-clone guard's command parser: the git calls a shell command line makes, and git's option rules.

Commands are read with a shell tokenizer (a quoted `|` or `;` is not a separator) and followed into `bash -c`,
`sh -c`, `eval`, `$( )`, backticks, `<( )` and wrappers (`env`, `sudo`, `command`, `xargs`, ...); options match the
way git reads them, abbreviations (`--ha`), bundles (`-fd`, `-SW`) and all. Redirections and comments go first
(guard_redirections.py): a heredoc's body is data, never commands (only the `$( )` and backticks of an unquoted one
run), unless a shell reads it as its script (`bash <<'EOF'`); a redirection's target is no argument (`git stash 2>&1`).
No git runs here: guard_shared_clone.py judges.
"""

import importlib.util
from pathlib import Path
import sys
import os
import re
import shlex
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]

HEREDOC_WORD, redirections_out = kit.names("guard_redirections", "HEREDOC_WORD redirections_out")


SEPARATORS = {";", "&&", "||", "|", "&", "|&", "\n", "(", ")", "{", "}", "!"}
WRAPPERS = {"sudo", "command", "exec", "time", "nice", "nohup", "env", "builtin", "xargs", "timeout"}
SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
GIT_GLOBAL_WITH_VALUE = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--super-prefix",
                         "--config-env", "--attr-source", "--list-cmds"}
DEPTH = 6


def substitutions(command, quoting=True):
    """Bodies of $( ), backticks and unquoted <( ) / >( ) outside single quotes, outermost first (nested ones come
    from recursion). QUOTING false reads a heredoc body, where quotes are plain characters."""
    out_, i, quote = [], 0, None
    while i < len(command):
        ch = command[i]
        if quote == "'":
            quote = None if ch == "'" else quote
        elif ch == "\\":
            i += 1
        elif ch == "'" and quote is None and quoting:
            quote = "'"
        elif ch == '"' and quoting:
            quote = None if quote == '"' else '"'
        elif ((ch == "$" and command[i + 2:i + 3] != "(") or (ch in "<>" and quote is None and quoting)) \
                and command[i + 1:i + 2] == "(":
            depth, j = 1, i + 2
            while j < len(command) and depth:
                depth += {"(": 1, ")": -1}.get(command[j], 0)
                j += 1
            out_.append(command[i + 2:j - 1])
            i = j
            continue
        elif ch == "`":
            j = command.find("`", i + 1)
            if j < 0:
                break
            out_.append(command[i + 1:j])
            i = j
        i += 1
    return out_


def simple_commands(command):
    """Word lists of each simple command, split by a shell tokenizer: a quoted `|` or `;` stays in its word. Comments
    are gone already (redirections_out), so a `#` inside a word stays in it and never hides the next line."""
    lex = shlex.shlex(command, posix=True, punctuation_chars=";&|()<>")
    lex.whitespace = " \t\r"
    lex.whitespace_split = True
    lex.commenters = ""
    try:
        tokens = []
        for tok in lex:
            tokens.extend(["\n"] if tok == "\n" else [tok])
    except ValueError:  # unbalanced quotes: fall back to plain words, still split on separators
        tokens = re.findall(r"&&|\|\||[;|&()\n]|[^\s;|&()]+", command)
    words = []
    for tok in tokens:
        parts = tok.split("\n") if "\n" in tok and not tok.strip() == "\n" else [tok]
        for k, part in enumerate(parts):
            if k:
                yield words
                words = []
            if part in SEPARATORS or (part and set(part) <= set(";&|()")):
                if words:
                    yield words
                words = []
            elif part and not re.fullmatch(r"\d*[<>]+&?\d*", part):
                words.append(part)
    if words:
        yield words


def reads_stdin(words):
    """True when the shell of WORDS reads its script from stdin: `-s`, `-`, or no script operand."""
    k = 1
    while k < len(words) and words[k][:1] in "-+" and words[k] not in ("-", "--"):
        if words[k][:2] != "--" and words[k][0] == "-" and "s" in words[k][1:]:
            return True
        k += 2 if words[k] in ("-o", "+o", "-O", "+O") else 1
    k += k < len(words) and words[k] == "--"
    return k >= len(words) or words[k] == "-"


def git_calls(command, cwd, depth=0, docs=None):
    """(directory, git subcommand args) for each git invocation, following `cd DIR`, `git -C DIR`, wrappers such
    as `env`/`sudo`, nested shells (`bash -c '...'`, `eval ...`, `$( ... )`, backticks, `<( )`) and a heredoc a
    shell reads as its script. Any other heredoc body is data: only the substitutions of an unquoted one run."""
    if depth > DEPTH:
        return
    docs = [] if docs is None else docs
    first = len(docs)
    command = redirections_out(command, docs)
    mine = docs[first:]
    for inner in substitutions(command):
        yield from git_calls(inner, cwd, depth + 1, docs)
    for body, quoted in mine:
        for inner in [] if quoted else substitutions(body or "", quoting=False):
            yield from git_calls(inner, cwd, depth + 1, docs)
    here = cwd
    for words in simple_commands(command):
        heredocs = [int(m.group(1)) for m in map(HEREDOC_WORD.fullmatch, words) if m]
        words = [w for w in words if not HEREDOC_WORD.fullmatch(w)]
        while words and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0]):
            words = words[1:]  # VAR=value prefixes
        if words and os.path.basename(words[0]) in WRAPPERS:  # sudo -u me git ..., env X=1 git ...: skip to it
            k = next((k for k, w in enumerate(words) if os.path.basename(w) in SHELLS | {"git", "eval"}), None)
            words = words[k:] if k is not None else []
        if not words:
            continue
        head = os.path.basename(words[0])
        if head == "cd" and len(words) > 1:
            here = os.path.normpath(os.path.join(here, os.path.expanduser(words[1])))
            continue
        if head in SHELLS:
            for k, w in enumerate(words[1:], 1):
                if w.startswith("-") and not w.startswith("--") and "c" in w[1:] and k + 1 < len(words):
                    yield from git_calls(words[k + 1], here, depth + 1, docs)
                    break
            else:
                for key in heredocs if reads_stdin(words) else []:  # `bash <<'EOF'`: the body is its script
                    yield from git_calls(docs[key][0] or "", here, depth + 1, docs)
            continue
        if head == "eval":
            yield from git_calls(" ".join(words[1:]), here, depth + 1, docs)
            continue
        if head != "git":
            continue
        at, i = here, 1
        while i < len(words) and words[i].startswith("-"):
            opt = words[i].split("=", 1)[0]
            if opt == "-C" and i + 1 < len(words):
                at = os.path.normpath(os.path.join(at, os.path.expanduser(words[i + 1])))
                i += 2
            elif opt in GIT_GLOBAL_WITH_VALUE and "=" not in words[i] and i + 1 < len(words):
                i += 2
            else:
                i += 1
        if i < len(words):
            yield at, words[i:]


def has_opt(args, long, short=None):
    """True when ARGS (before `--`) carry the long option, an unambiguous prefix git accepts (`--ha` for `--hard`,
    `--h` for `--hard`: git takes any unambiguous one), or the short letter alone or in a bundle (`-fd`)."""
    for a in args:
        if a == "--":
            return False
        name = a.split("=", 1)[0]
        if name.startswith("--") and len(name) >= 3 and long.startswith(name):
            return True
        if short and len(a) > 1 and a[0] == "-" and a[1] != "-" and short in a[1:]:
            return True
    return False


def paths_of(args):
    """Path arguments: everything after `--`, else the non-option words."""
    if "--" in args:
        return args[args.index("--") + 1:]
    return [a for a in args if not a.startswith("-")]
