"""A report's text for `feedback.py send`, from the command line, a file or stdin (G450).

A shell reads its own syntax inside double quotes: a backtick there runs a command and `$(...)` too, so
--said "REFUSED: run `check.sh`" loses its backticks before the client sees it (#416, sent twice because of it).
Each text option therefore also takes its text from a file, `--what-file PATH`, or from stdin, `--what -` (one option
per call), and then the shell never sees the text:

    python3 tooling/agent-kit/feedback.py send --skill agent-kit --kind note --title "one line" --what - <<'EOF'
    the text, `backticks` and $(...) kept as written
    EOF

Single quotes keep the text as written too, except a single quote itself. A title read this way is joined into one
line; other text keeps its lines, without the trailing newline a file or heredoc ends with.
"""
import sys

FIELDS = ("title", "what", "expected", "tried", "said", "rule")
STDIN = "-"


def add(parser):
    """Add `--<field>-file PATH` beside each text option of the send PARSER."""
    for field in FIELDS:
        parser.add_argument(f"--{field}-file", metavar="PATH",
                            help=f"read --{field}'s text from PATH (or give --{field} - to read it from stdin): "
                                 "backticks and $(...) arrive as written")


def tidy(field, text):
    return " ".join(text.split()) if field == "title" else text.strip("\n")


def resolve(args, error, stdin=None):
    """Fill each text field of ARGS that names a file or stdin with that text; ERROR(message) on a misuse."""
    readers = [f for f in FIELDS if getattr(args, f, None) == STDIN]
    if len(readers) > 1:
        error(f"only one option can read stdin, and {', '.join('--' + f for f in readers)} each gave '-': "
              "give the others --<option>-file PATH")
    for field in FIELDS:
        path = getattr(args, f"{field}_file", None)
        value = getattr(args, field, None)
        if path is not None and value is not None:
            error(f"--{field} and --{field}-file both given: give one")
        if path is not None:
            try:
                with open(path, encoding="utf-8", errors="replace") as f:
                    value = f.read()
            except OSError as e:
                error(f"--{field}-file {path}: {e.strerror or e}")
        elif value == STDIN:
            value = (stdin or sys.stdin).read()
        else:
            continue
        setattr(args, field, tidy(field, value) or None)
    if getattr(args, "title", None) is None:
        error("--title (or --title-file) is required")
