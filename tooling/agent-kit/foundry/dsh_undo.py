#!/usr/bin/env python3
"""Undo one change Foundry landed, whatever landed after it (G897).

  python3 tooling/agent-kit/foundry/dsh_undo.py COMMIT && git push

A plain `git revert` stops at the kit's gate, which wants a daily note, and conflicts where two changes added neighbouring
lines to the rules file or the skill index. This takes back only what COMMIT changed: in those lists and a skill's
changelog its own entries, in any other file the change itself, merged with later ones (a skill keeps its newest version
number). It commits through the repository's hooks and pushes nothing.
It refuses, and leaves the checkout as it was, when a later change rewrote the same text: undo that one first.
"""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

LISTS = {'tooling/agent-kit/repo-rules.jsonl': '{', '.agents/skills/INDEX.md': '- `'}  # path: how an entry line starts
SKILL = re.compile(r'\.agents/skills/[^/]+/SKILL\.md')
CHANGELOG = re.compile(r'\.agents/skills/[^/]+/CHANGELOG\.md')
EVIDENCE = re.compile(r'memory/daily/')  # what happened stays on record


def git(*args, check=True):
    run = subprocess.run(['git', *args], capture_output=True)
    if check and run.returncode:
        raise ValueError(run.stderr.decode(errors='replace').strip()[-600:] or 'git ' + args[0] + ' failed')
    return run


def blob(commit, path):
    """PATH's bytes at COMMIT; None where it does not exist."""
    run = git('cat-file', 'blob', f'{commit}:{path}', check=False)
    return None if run.returncode else run.stdout


def entries(old, new, now, start):
    """NOW without the entries NEW added to OLD, with the ones it replaced back in their place, and the ones it took out back at the end."""
    was, became, out = [(b or b'').decode().splitlines() for b in (old, new, now)]
    gone = [line for line in was if line.startswith(start) and line not in became]
    for line in [x for x in became if x.startswith(start) and x not in was]:
        if line not in out:
            raise ValueError('a later change rewrote the same entry: undo that one first')
        at = out.index(line)
        out[at:at + 1] = [gone.pop(0)] if gone else []
    return ('\n'.join(out + gone) + '\n').encode()


def versionless(text):
    """(TEXT without the `version:` line of its frontmatter, that line or '')."""
    head = re.match(r'---\n.*?^---$', text, re.S | re.M)
    line = head and re.search(r'^version\s*:.*\n', head.group(0), re.M)
    return (text[:line.start()] + text[line.end():], line.group(0)) if line else (text, '')


def three_way(ours, was, theirs):
    """OURS and THEIRS, both made from WAS, as one text; None where they changed the same lines."""
    with tempfile.TemporaryDirectory() as folder:
        names = [Path(folder, n) for n in ('ours', 'was', 'theirs')]
        for name, data in zip(names, (ours, was, theirs)):
            name.write_bytes(data)
        run = git('merge-file', '-p', *map(str, names), check=False)
    return None if run.returncode else run.stdout


def merged(path, old, new, now):
    """NOW with the step from OLD to NEW taken back; None: the file goes."""
    if now == new:
        return old
    if path in LISTS and now is not None:
        return entries(old, new, now, LISTS[path])
    if CHANGELOG.fullmatch(path) and now is not None:
        out, listed = entries(old, new, now, '- '), re.compile(rb'^- ', re.M)
        return out if listed.search(out) or old is not None and not listed.search(old) else None  # its last entry gone: no file
    if None in (old, new, now):
        raise ValueError(f'a later change touched {path}: undo that one first')
    version = ''
    if SKILL.fullmatch(path):  # every landed change writes the version: it is no text two changes meet in
        (old, _), (new, _), (now, version) = (versionless(b.decode()) for b in (old, new, now))
        old, new, now = old.encode(), new.encode(), now.encode()
    out = three_way(now, new, old)
    if out is None:
        raise ValueError(f'a later change rewrote the same text in {path}: undo that one first')
    return re.sub(rb'\A(---\n.*?^)(---$)', lambda m: m[1] + version.encode() + m[2], out, count=1, flags=re.S | re.M)


def undo(name):
    tip = git('rev-parse', '--verify', '--end-of-options', name + '^{commit}').stdout.decode().strip()
    subject = git('log', '-1', '--format=%s', tip).stdout.decode().strip()
    if not subject.startswith('Foundry: '):
        raise ValueError('not a change Foundry landed: ' + subject)
    if git('merge-base', '--is-ancestor', tip, 'HEAD', check=False).returncode:
        raise ValueError('this checkout does not have that commit: git pull first')
    if git('diff', '--cached', '--quiet', check=False).returncode:
        raise ValueError('something is staged here: commit or unstage it first')
    paths = [p for p in git('diff', '--no-renames', '--name-only', '-z', tip + '^', tip).stdout.decode().split('\0')
             if p and not EVIDENCE.match(p)]
    after = {}
    for path in paths:
        now = blob('HEAD', path)
        text = merged(path, blob(tip + '^', path), blob(tip, path), now)
        if text != now:
            after[path] = text
            if now is None and os.path.lexists(path):
                raise ValueError(f'{path} is there and not tracked: move it away first')
    if not after:
        raise ValueError('nothing left to undo')
    if git('status', '--porcelain', '--', *after).stdout.strip():
        raise ValueError('uncommitted changes in the same files: commit them first')
    title, note = f'Undo {tip[:12]}: {subject}', []
    try:
        for path, text in after.items():
            if text is None:
                Path(path).unlink()
            else:
                Path(path).parent.mkdir(parents=True, exist_ok=True)
                Path(path).write_bytes(text)
        git('add', '-A', '-f', '--', *after)  # force: a deny-by-default .gitignore may hide one (G911)
        if Path('tooling/agent-kit/daily.py').is_file():
            run = subprocess.run([sys.executable, '-I', '-B', 'tooling/agent-kit/daily.py', 'note', '--stream', 'undo-' + tip[:12],
                                  '--reviewed', '--stage', '--note', title], capture_output=True, text=True)
            staged = git('diff', '--cached', '--name-only', '-z').stdout.decode().split('\0')
            note = [p for p in staged if p and p not in after]
            if run.returncode:
                raise ValueError('no daily note: ' + (run.stderr or run.stdout).strip()[-400:])
        git('commit', '-q', '-m', title, '-m', f'This reverts commit {tip}.')
    except (ValueError, OSError):
        git('reset', '-q', check=False)
        for path in [*after, *note]:
            if blob('HEAD', path) is None:
                Path(path).unlink(missing_ok=True)
            else:
                git('checkout', '-q', 'HEAD', '--', path, check=False)
        raise
    return title


def main(argv):
    if len(argv) != 1 or argv[0].startswith('-'):
        print(__doc__, file=sys.stderr)
        return 2
    try:
        os.chdir(git('rev-parse', '--show-toplevel').stdout.decode().strip())
        print(undo(argv[0]) + ' (committed here; git push publishes it)')
    except (ValueError, OSError) as error:
        print(f'not undone: {error}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
