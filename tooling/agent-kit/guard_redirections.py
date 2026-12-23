"""The shared-clone guard's redirection reader: a command line without its redirections, heredocs and comments.

A heredoc's body is data: it leaves the command line, and a HEREDOC word stands where its operator was, so the
parser (guard_command_parser.py) can still tell when a shell reads it as its script (`bash <<'EOF'`). Every other
redirection loses its operator, fd and target, so `git stash 2>&1` or `> out.txt` is no argument; a target that holds
a substitution keeps it, since the substitution still runs. Comments go too. Nothing here runs a command.
"""

import re

HEREDOC = "__agent_kit_heredoc_{}__"  # the word a heredoc leaves in its command; its body is kept aside
HEREDOC_WORD = re.compile(r"__agent_kit_heredoc_(\d+)__")
REDIRECT = re.compile(r"&>>?|<>|>>|>\||>&|<&|>|<")
WORD_END = set(" \t\n;&|()<>")
BOUNDARY = " \t\n;&|()"


def shell_word(command, i):
    """(end, text, quoted) of the shell word starting at I: its quotes and backslashes are read, not kept."""
    text, quoted, quote = [], False, None
    while i < len(command):
        ch = command[i]
        if quote:
            if ch == quote:
                quote = None
            elif ch == "\\" and quote == '"' and command[i + 1:i + 2] in ('"', "\\", "$", "`"):
                i += 1
                text.append(command[i])
            else:
                text.append(ch)
        elif ch in "'\"":
            quote = quoted = ch
        elif ch == "\\" and i + 1 < len(command):
            quoted = True
            i += 1
            text.append(command[i])
        elif command.startswith("$(", i):  # a substitution is one piece of the word, spaces and all
            j, depth = i + 2, 1
            while j < len(command) and depth:
                depth += {"(": 1, ")": -1}.get(command[j], 0)
                j += 1
            text.append(command[i:j])
            i = j
            continue
        elif ch in WORD_END:
            break
        else:
            text.append(ch)
        i += 1
    return i, "".join(text), bool(quoted)


def drop_fd(out):
    """Take a redirection's fd number (the `2` of `2>&1`) off the end of OUT: digits that are a whole word."""
    k = len(out)
    while k and len(out[k - 1]) == 1 and out[k - 1].isdigit():
        k -= 1
    if k < len(out) and (not k or out[k - 1][-1:] in BOUNDARY):
        del out[k:]


def heredoc_bodies(command, i, pending, docs):
    """Read the bodies of the PENDING heredocs from index I on into DOCS; the index past the last delimiter line.
    A heredoc with no delimiter line runs to the end, as the shell reads it."""
    for delimiter, tabs, key in pending:
        lines = []
        while i < len(command):
            end = command.find("\n", i)
            end = len(command) if end < 0 else end
            line, i = command[i:end], end + 1
            if (line.lstrip("\t") if tabs else line) == delimiter:
                break
            lines.append(line)
        docs[key][0] = "\n".join(lines)
    return min(i, len(command))


def redirections_out(command, docs):
    """COMMAND without its redirections and comments, read the way the shell reads them (quotes, `$( )` levels,
    `$(( ))`). A heredoc (`<<`, `<<-`, any delimiter quoting) leaves a HEREDOC word and its body goes to DOCS as
    [body, quoted]; the body starts after the line that holds its operator. A here-string stays as written."""
    out, pending, frames = [], [], [[None, 0]]  # per `$( )` level: the open quote and the open parentheses
    i, n = 0, len(command)
    while i < n:
        ch, frame = command[i], frames[-1]
        start = not i or command[i - 1] in BOUNDARY
        if frame[0] == "'":
            frame[0] = None if ch == "'" else "'"
        elif ch == "\\":
            out.append(command[i:i + 2])
            i += 2
            continue
        elif command.startswith("$(", i) and not command.startswith("$((", i):
            frames.append([None, 0])
            out.append("$(")
            i += 2
            continue
        elif frame[0] == '"':
            frame[0] = None if ch == '"' else '"'
        elif ch in "'\"":
            frame[0] = ch
        elif command.startswith("$((", i) or (start and command.startswith("((", i)):  # arithmetic, not redirection
            j, depth = i + 2 + (ch == "$"), 2
            while j < n and depth:
                depth += {"(": 1, ")": -1}.get(command[j], 0)
                j += 1
            out.append(command[i:j])
            i = j
            continue
        elif ch == "(":
            frame[1] += 1
        elif ch == ")" and frame[1]:
            frame[1] -= 1
        elif ch == ")" and len(frames) > 1:
            frames.pop()
        elif ch == "#" and start:  # a comment runs to the end of its line; the newline stays
            j = command.find("\n", i)
            i = j if j >= 0 else n
            continue
        elif ch == "\n" and pending:
            out.append("\n")
            i, pending = heredoc_bodies(command, i + 1, pending, docs), []
            continue
        elif command.startswith("<<<", i):
            out.append("<<<")
            i += 3
            continue
        elif command.startswith("<<", i):
            j = i + 2 + command.startswith("<<-", i)
            while j < n and command[j] in " \t":
                j += 1
            end, delimiter, quoted = shell_word(command, j)
            if delimiter or quoted:
                drop_fd(out)
                docs.append([None, quoted])
                out.append(f" {HEREDOC.format(len(docs) - 1)} ")
                pending.append((delimiter, command.startswith("<<-", i), len(docs) - 1))
                i = end
                continue
        elif (ch in "<>" or command.startswith("&>", i)) and command[i + 1:i + 2] != "(":
            j = REDIRECT.match(command, i).end()
            while j < n and command[j] in " \t":
                j += 1
            end = j if command[j:j + 2] in ("<(", ">(") else shell_word(command, j)[0]
            target = command[j:end]
            drop_fd(out)
            out.append(f" {target if '$(' in target or '`' in target else ''} ")  # a substitution still runs
            i = end
            continue
        out.append(ch)
        i += 1
    return "".join(out)
