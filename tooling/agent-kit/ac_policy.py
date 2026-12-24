"""What an AC record may hold here (ac-guide.md, Privacy): nothing, facts without text, or the message's text too.

  enabled(home)     False with `git config agent-kit.peers off` in the clone, or AGENT_KIT_PEERS=off: nothing is recorded
  bodies(home)      (state, why): text is stored only when the state is "on"; "off" is known, "unknown" is not. The
                    owner's word first: `git config agent-kit.ac-bodies on|off` for the clone, `ac-bodies=on|off` in the committed tooling/agent-kit/upgrade.conf for every clone. Else on only where
                    no one else can read it: no remote, or every remote a GitHub repository seen private this week
  look(home)        ask GitHub for that, through the person's own `gh`, at most once a day, after a message or before a sync
  bare(row, why)    a record without text and names
  private(text)     whether TEXT holds a key, a token or a password
"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]
out, local, save_local = kit.names("ac_store", "out local save_local")

CONF = "tooling/agent-kit/upgrade.conf"
DAY, FRESH = 86400, 7 * 86400  # asked once a day; an answer older than a week is no answer
NO, YES = ("off", "0", "false", "no"), ("on", "1", "true", "yes")
# What people write a secret as, beside the known token shapes (feedback_check.SHAPES). When in doubt the text goes; the
# record stays. The last line: 28 or more letters and digits in a row with all three of upper case, lower case and digits.
SAID = re.compile(r"""(?xi)
    (?:passwords?|passwd|passphrases?|passcodes?|pwd|secrets?|token(?!s["'`]?\s*[:=]\s*[\d,.]+\b)|credentials?|authorization|cookie|\w[_-]pass|\w[_-]key
       |(?:api|access|private|signing|encryption)[ ]?keys?)[\w-]*["'`]?\s*(?:[:=]|=>)\s*["'`]?[^\s"'`<]{3}
    |\bpass\s*=\s*\S{3} |\b(?:password|passphrase|passcode|pwd)\s+is\s+\S
    |--?(?:password|passwd|pass|pwd|token|secret|api-?key)[ =]+\S |\s(?:-u|--user)[ =]*[^\s:]+:\S
    |\bBearer\s+[\w.~+/-]{12} |://[^/\s@]*:[^/\s@]+@ |://[^/\s@]{8,}@ |/api/webhooks?/\S |hooks\.slack\.com/\S
    |[?&](?:sig|key|code|auth)=[\w%-]{8}
    |\b(?:npm_|glpat-|hf_|pypi-|dckr_pat_|dop_v1_|shpat_|xapp-|ya29\.|SG\.|AGE-SECRET-KEY-)[\w-]{10}
    |(?-i:(?<![A-Za-z0-9+/=])(?=[a-z0-9+]*[A-Z])(?=[A-Z0-9+]*[a-z])(?=[A-Za-z+]*[0-9])[A-Za-z0-9+]{28})""")


def private(text):
    check, holds = kit.load("feedback_check").SHAPES, kit.load("secret_check").holds
    written = json.dumps(text, ensure_ascii=False)  # check.sh reads the record as it is written
    return bool(any(holds(form.encode("utf-8", "replace")) for form in (text, written)) or SAID.search(text)
                or any(re.search(pattern, text) for _, _, pattern in check))


def bare(row, why):
    """ROW without what a person wrote and what the sessions are called: ids, times, kind and state stay."""
    out_ = {k: v for k, v in row.items() if k not in ("content", "evidence", "role", "fromName", "toName", "fromRepo", "toRepo")}
    return {**out_, "withheld": row.get("withheld") or why} if len(out_) < len(row) else row


def enabled(home):
    return (os.environ.get("AGENT_KIT_PEERS", "").lower() not in NO
            and out(home.root, "config", "--get", "agent-kit.peers").lower() not in NO)


def committed(home):
    """`ac-bodies` in the committed upgrade.conf (the last line counts), never an uncommitted edit."""
    value = ""
    for line in out(home.root, "show", f"HEAD:{CONF}").splitlines():
        key, eq, said = (part.strip() for part in line.partition("#")[0].partition("="))
        value = said.lower() if key == "ac-bodies" and eq else value
    return value


def remotes(home):
    rows = out(home.root, "config", "--get-regexp", r"^remote\..*\.(push)?url$").splitlines()
    return sorted({row.split(" ", 1)[1].strip() for row in rows if " " in row})


def print_of(urls):
    """What tells these remotes from others, without keeping an address that may hold a credential."""
    return hashlib.sha256("\n".join(urls).encode()).hexdigest()


def github(url):
    found = re.match(r"(?:https?://(?:[^@/]*@)?|ssh://git@|git@)github\.com[:/]([\w.-]+/[\w.-]+?)(?:\.git)?/?$", url, re.I)
    return found[1] if found else None


def owner(home):
    """(state, where) as the owner decided it, else None."""
    for said, where in ((out(home.root, "config", "--get", "agent-kit.ac-bodies").lower(), "git config agent-kit.ac-bodies"),
                        (committed(home), f"ac-bodies in {CONF}")):
        if said in YES + NO:
            return "on" if said in YES else "off", f"{where} says so"
    return None


def bodies(home, now=False):
    """NOW, before text is published: only an answer from this minute counts, not the one kept for the records."""
    if said := owner(home):
        return said
    urls, known = remotes(home), local(home, "visibility.json")
    if not urls:
        return "on", "the repository has no remote"
    if known.get("remotes") == print_of(urls) and time.time() - known.get("at", 0) < (60 if now else FRESH):
        if known.get("visibility"):
            return "on" if known["visibility"] == "private" else "off", f"the repository is {known['visibility']} on GitHub"
    return "unknown", "nothing here says the repository is private"


def look(home, ask=None, now=False):
    """Refresh what bodies() reads. ASK(name) says `private`, `internal`, `public` or, without an answer, ''."""
    urls, known = remotes(home), local(home, "visibility.json")
    recent = known.get("remotes") == print_of(urls) and time.time() - known.get("asked", 0) < DAY
    if owner(home) or not urls or recent and not now:
        return
    names = [github(url) for url in urls]
    seen = {(ask or asked)(name) if name else "" for name in dict.fromkeys(names)}
    at, said = time.time(), next((v for v in ("public", "internal", "", "private") if v in seen), "")
    if not said and known.get("remotes") == print_of(urls):  # no answer now (offline): the last one keeps its age
        save_local(home, "visibility.json", {**known, "asked": at})
    else:
        save_local(home, "visibility.json", {"remotes": print_of(urls), "asked": at, "at": at, "visibility": said})


def asked(name):
    if not shutil.which("gh"):
        return ""
    try:
        r = subprocess.run(["gh", "api", f"repos/{name}"], capture_output=True, text=True, timeout=8,
                           stdin=subprocess.DEVNULL, env=dict(os.environ, GH_PROMPT_DISABLED="1"))
        data = json.loads(r.stdout) if r.returncode == 0 else {}
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return ""
    said = data.get("visibility") if isinstance(data, dict) else ""
    return said if said in ("private", "internal", "public") else ""
