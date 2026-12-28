"""Landing a worktree on the trunk for worktree.py: fetch, merge origin/<trunk>, push, and retry a rejected push.

Only what can succeed on retry is retried (retry_kind, G199): a push behind the trunk (another clone pushed first)
and a transient transport error (of the fetch or the push) wait a growing, jittered backoff and land again: at most 8
rounds within 480 s (AGENT_KIT_BACKOFF_S scales the waits, AGENT_KIT_LAND_DEADLINE_S moves the deadline); each shows
the push's last lines, once while they repeat. Anything else (a pre-push or remote hook, a protected branch, auth, a
missing path) fails the same way again, so it stops after one push with its last lines (a hook's cause) and why it
was not retried. A merge that stops on a conflict is left for the agent to resolve in the worktree; one whose commit the
gates refuse stays staged there with how to conclude or abort it (G218). After a push the main clone fast-forwards
when it is on the trunk and git allows it, past its untracked copies of the files the push added with the same bytes.
"""

import hashlib
import importlib.util
import json
import os
from pathlib import Path
import random
import re
import sys
import time

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]
git, out, retained_tree = kit.names("landed", "git out retained_tree")
headless_here = kit.names("peer_sessions", "headless_here")[0]


ROUNDS, DEADLINE_S = 8, 480


def say(*a):
    print("worktree:", *a, file=sys.stderr)


def last_lines(r, lines=12, chars=1500):
    """The last lines of a refused push's output, git's `hint:` lines left out: a hook prints its progress first and
    its cause last, and the hints after it would push the cause out of the bound."""
    kept = [x for x in f"{r.stdout or ''}\n{r.stderr or ''}".splitlines() if x.strip() and not x.startswith("hint:")]
    return "\n".join(kept[-lines:])[-chars:]


def backoff(n):
    scale = float(os.environ.get("AGENT_KIT_BACKOFF_S", "1"))
    return scale * min(30.0, 2.0 ** n) * random.uniform(0.5, 1.5)


# Said at every landing: the DSH policy refuses a message to another session whose first line has no kind, so the
# first message after a landing should not be the one it refuses.
PEER_NOTE = ("peers: tell each session on this repository that this landing changes something for with one "
             "send_agent_message (or `/kit notice <id> NOTICE: ...`) whose first line starts with its kind: `NOTICE: "
             "landed {commit} on {branch}; <what it must do>` (ASK: what you need, PROPOSE <id>: before landing a "
             "shared change; tooling/agent-kit/peer-guide.md). A message without a kind is refused; "
             "a delegated agent puts it into its report, and its lead sends it. Who they are: /kit peers")


def peers_on(path):
    """The peers hooks run here: the kit's peers.py is present and not turned off for the clone."""
    if os.environ.get("AGENT_KIT_PEERS", "").lower() == "off" or not Path(__file__).with_name("peers.py").is_file():
        return False
    return out(path, "config", "--get", "agent-kit.peers").lower() != "off"


def fetch(repo, branch):
    r = git(repo, "fetch", "-q", "origin", branch)
    if r.returncode:
        say(f"fetch origin {branch} failed: {r.stderr.strip()[-300:]}")
    return r.returncode == 0


def equal_copies(clone, branch):
    """{path: bytes} of the clone's untracked files that origin/<branch> adds with the same bytes (a carry's new files,
    G342): the fast-forward brings each back as it is, and git refuses to write over an untracked file."""
    if git(clone, "merge-base", "--is-ancestor", "HEAD", f"origin/{branch}").returncode:
        return {}
    copies = {}
    added = git(clone, "diff", "-z", "--name-only", "--diff-filter=A", "HEAD", f"origin/{branch}").stdout
    for rel in filter(None, added.split("\0")):
        f = clone / rel
        if f.is_file() and not f.is_symlink() and not out(clone, "ls-files", "--", rel):
            theirs = git(clone, "cat-file", "blob", f"origin/{branch}:{rel}", text=False)
            if theirs.returncode == 0 and theirs.stdout == f.read_bytes():
                copies[rel] = theirs.stdout
    return copies


def fast_forward_clone(clone, branch):
    """Why the clone, on BRANCH, stays where it is, else None. An ignored file of the person's is never replaced (G911)."""
    if out(clone, "symbolic-ref", "-q", "--short", "HEAD") != branch:
        return None
    copies = equal_copies(clone, branch)
    for rel in copies:
        (clone / rel).unlink()
    r = git(clone, "merge", "-q", "--ff-only", "--no-overwrite-ignore", f"origin/{branch}")
    for rel, body in copies.items() if r.returncode else ():  # not moved: each copy back as it was
        if not (clone / rel).exists():
            (clone / rel).write_bytes(body)
    if r.returncode:
        say(f"publication succeeded, but local {branch} did not fast-forward to origin/{branch} "
            f"(sync {clone} when free): {(r.stdout + r.stderr).strip()[-300:]}")
    return " ".join(last_lines(r).split())[:300] if r.returncode else None


# git's own words for a failure the next try can get past: the network (TRANSIENT), or a trunk that moved (BEHIND:
# a fast-forward refused, or a remote ref another push updated first). Everything else is final (REFUSED first).
TRANSIENT = re.compile(r"could not resolve host|temporary failure in name resolution|failed to connect to|"
                       r"connection timed out|operation timed out|connection reset|connection closed by|"
                       r"the remote end hung up|early eof|rpc failed|unexpected disconnect|"
                       r"(?:http|returned error:?) ?5\d\d\b", re.I)
BEHIND = re.compile(r"\[rejected\].*\((?:fetch first|non-fast-forward)\)|\[remote rejected\].*\((?:cannot lock "
                    r"ref|failed to update ref|incorrect old value)", re.I)
REFUSED = re.compile(r"\[remote rejected\]|hook declined|authentication failed|permission denied|"
                     r"could not read username|returned error:? ?40[13]\b|\bdenied to\b", re.I)


def retry_kind(r):
    """"behind" (merge the trunk, push again), "transient" (push again), or None: the same push fails the same way."""
    said = f"{r.stdout or ''}\n{r.stderr or ''}"
    if BEHIND.search(said):
        return "behind"
    if REFUSED.search(said):
        return None
    return "transient" if TRANSIENT.search(said) else None


def not_retried(r, path):
    """Why a refused push was not tried again, in git's words where it has them."""
    said = f"{r.stdout or ''}\n{r.stderr or ''}"
    remote = re.search(r"\[remote rejected\][^(\n]*\(([^)\n]+)\)", said)
    if remote:
        return f"the remote refused it ({remote.group(1)})"
    if re.search(r"authentication failed|permission denied|could not read username|returned error:? ?40[13]\b|"
                 r"\bdenied to\b", said, re.I):
        return "origin refused the credentials (authentication or permission)"
    hook = out(path, "rev-parse", "--path-format=absolute", "--git-path", "hooks/pre-push")
    if hook and os.access(hook, os.X_OK) and "[rejected]" not in said:
        return "the pre-push hook refused it"
    return "git refused it in a way another try does not change (not the network, not a moved trunk)"


def reviewed_commit(path, base, tip, expected):
    """A reviewed change is immutable. A merge, hook-added file or mode change requires new review."""
    if not expected or any(not re.fullmatch(r'(?:[a-f0-9]{40}|[a-f0-9]{64})', rev) for rev in (base, tip)):
        raise ValueError('missing review scope or commit identity')
    def read(*args):
        result = git(path, '--no-replace-objects', *args, text=False)
        if result.returncode:
            raise ValueError('cannot inspect reviewed commit')
        return result.stdout

    headers = read('cat-file', 'commit', tip).split(b'\n\n', 1)[0].splitlines()
    if [line for line in headers if line.startswith(b'parent ')] != [b'parent ' + base.encode()]:
        raise ValueError('reviewed parent changed')
    changes = read('diff-tree', '-r', '--no-commit-id', '--no-renames', '--no-abbrev', '--raw', '-z', base, tip)
    parts = changes.split(b'\0')
    if parts[-1] or len(parts) != 2 * len(expected) + 1:
        raise ValueError('unexpected changed paths')
    seen = set()
    for header, name in zip(parts[::2], parts[1::2]):
        old_mode, mode, _, blob, status = header.split()
        rel = name.decode()
        # A reviewed change may modify a regular file or add a new one; never delete, rename or change a mode.
        modified = old_mode == b':100644' and status == b'M'
        added = old_mode == b':000000' and status == b'A'
        if (rel not in expected or rel in seen or mode != b'100644' or not (modified or added)
                or read('cat-file', 'blob', blob.decode()) != expected[rel]):
            raise ValueError('reviewed bytes, mode or scope changed')
        seen.add(rel)


def destination(path):
    urls = out(path, 'remote', 'get-url', '--push', '--all', 'origin').splitlines()
    if len(urls) != 1 or urls[0] != out(path, 'remote', 'get-url', 'origin'):
        raise ValueError('ambiguous publication destination')
    return hashlib.sha256(urls[0].encode()).hexdigest()


def reconcile(path, intent):
    """Observe an interrupted publication. This operation never retries or alters a ref."""
    ref = intent['ref']
    if (not ref.startswith('refs/heads/') or git(path, 'check-ref-format', ref).returncode
            or destination(path) != intent['destination']):
        raise ValueError('branch or publication destination changed')
    lines = out(path, 'ls-remote', '--exit-code', 'origin', ref).splitlines()
    if len(lines) != 1 or not lines[0].endswith('\t' + ref):
        raise ValueError('remote branch could not be verified')
    head = lines[0].split('\t')[0]
    state = {intent['tip']: 'landed', intent['base']: 'interrupted'}.get(head)
    if state:
        return state
    if not git(path, 'merge-base', '--is-ancestor', head, intent['base']).returncode:
        # The remote lags base (local main is ahead of origin): not a moved remote — pushing base/tip
        # fast-forwards it (#694).
        return 'interrupted'
    return 'conflict'


def pending_job(path, job, intent):
    """Checkpoint under the caller's clone lock before Git can contact the receiver."""
    if (job['status'] != 'prepared' or job['incumbent'] != intent['base'] or path.is_symlink()
            or json.loads(path.read_bytes()) != job):
        raise ValueError('job changed before publication')
    checkpoint = dict(job, status='publishing', publication=intent, publishing_at=time.time())
    kit.load('nested_steps')._write(path, checkpoint)
    with path.open('rb') as stream:
        os.fsync(stream.fileno())
    directory = os.open(path.parent, os.O_RDONLY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)
    return checkpoint


def push_reviewed(path, branch, base, tip, expected, *, pending=None, dispatch=git):
    """Publish a gated revision once. Never merge, force, or retry an ambiguous transport result."""
    reviewed_commit(path, base, tip, expected)
    return push_snapshot(path, branch, base, tip, pending, dispatch)


def push_trunk(path, ref, tip, dispatch):
    """Both landing policies publish one branch, never incidental tags or submodules."""
    return dispatch(path, '--no-replace-objects', 'push', '-q', '--no-follow-tags', '--recurse-submodules=no',
                    'origin', f'{tip}:{ref}')


def push_snapshot(path, branch, base, tip, pending, dispatch):
    """One normal push after the caller has validated the exact commit and parent."""
    ref = 'refs/heads/' + branch
    intent = dict(ref=ref, base=base, tip=tip, destination=destination(path))
    before = reconcile(path, intent)
    if before == 'landed':
        return 'already-landed'
    if before != 'interrupted':
        raise ValueError('remote moved; repeat evaluation')
    if pending is not None:
        pending(dict(intent))
        if destination(path) != intent['destination']:
            raise ValueError('publication destination changed')
    result = push_trunk(path, ref, tip, dispatch)
    if reconcile(path, intent) != 'landed':
        raise ValueError('publication refused or unconfirmed')
    return 'landed' if not result.returncode else 'confirmed-after-error'


def push(path, branch):
    """Merge origin/<branch> and push, retrying only a push behind the trunk or a transient transport error.
    0 pushed, 1 stopped."""
    deadline = time.time() + float(os.environ.get("AGENT_KIT_LAND_DEADLINE_S", DEADLINE_S))
    said = None
    for n in range(1, ROUNDS + 1):
        f = git(path, "fetch", "-q", "origin", branch)
        if f.returncode and retry_kind(f) != "transient":
            say(f"fetch origin {branch} failed: {f.stderr.strip()[-300:]}")
            return 1
        if f.returncode:
            kind, p = "transient", f
        else:
            m = git(path, "merge", "--no-edit", f"origin/{branch}")
            if m.returncode and not out(path, "diff", "--name-only", "--diff-filter=U") and \
                    out(path, "rev-parse", "-q", "--verify", "MERGE_HEAD"):
                say(f"merged origin/{branch} in {path}, but the commit gates refused the merge's commit (G218); the "
                    f"merge is staged there: do what they ask, then `git commit --no-edit` and finish again (or "
                    f"`git merge --abort` to drop it):\n{(m.stdout + m.stderr).strip()[-800:]}")
                return 1
            if m.returncode:
                say(f"merging origin/{branch} stopped in {path}; resolve it there (keep both sides' intent, note the "
                    f"resolution in your daily log), commit, then finish again:\n{(m.stdout + m.stderr).strip()[-800:]}")
                return 1
            p = push_trunk(path, 'refs/heads/' + branch, 'HEAD', git)
            if p.returncode == 0:
                short = out(path, "rev-parse", "--short", "HEAD")
                print(f"pushed {short} to origin/{branch}")
                if peers_on(path) and not headless_here():  # a headless session messages no one
                    print(PEER_NOTE.format(commit=short, branch=branch))
                sys.stdout.flush()  # before any local fast-forward warning on stderr
                return 0
            kind = retry_kind(p)
        why = last_lines(p)
        if kind is None:
            say(f"push refused; its last lines:\n{why}")
            say(f"not retried: {not_retried(p, path)}, and the same push would be refused again; the commits are "
                f"safe in {path}; fix the cause, then finish again")
            return 1
        wait = backoff(n)
        how = ("rejected" if kind == "behind" else
               "failed on the way to origin (a transport error: tried again)")
        say(f"{'fetch' if p is f else 'push'} round {n} {how}" + (" the same way" if why == said else
                                                                   f"; its last lines:\n{why}"))
        said = why
        if n == ROUNDS or time.time() + wait > deadline:
            say(f"gave up after {n} rounds; the commits are safe in {path}; finish again later")
            return 1
        time.sleep(wait)
    return 1
