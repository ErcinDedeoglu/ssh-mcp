"""One judged change as one gated commit, in a detached worktree beside the checkout (dsh_land lands it)."""
from contextlib import contextmanager
import importlib.util
import os
from pathlib import Path
import re
import signal
import stat
import subprocess
import sys
import threading

HOOKS_S = 600
EVIDENCE = re.compile(r'memory/daily/\d{4}-\d{2}-\d{2}/foundry-[a-f0-9]{8}-a\d+\.md')


class Refused(ValueError):
    """This change does not land; the job goes on."""


def sibling(name):
    spec = importlib.util.spec_from_file_location('foundry_' + name, Path(__file__).with_name(name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@contextmanager
def isolated():
    """The review tree's own git calls never read the person's global git configuration; the push does."""
    before = os.environ.get('GIT_CONFIG_GLOBAL')
    os.environ['GIT_CONFIG_GLOBAL'] = '/dev/null'
    try:
        yield
    finally:
        os.environ.pop('GIT_CONFIG_GLOBAL') if before is None else os.environ.update(GIT_CONFIG_GLOBAL=before)


@contextmanager
def supervised():
    """End this process group when the Host that started it is gone."""
    host, done = os.getppid(), threading.Event()

    def watch():
        while not done.wait(0.2):
            if os.getppid() != host and os.getpgrp() == os.getpid():
                os.killpg(os.getpid(), signal.SIGKILL)
    threading.Thread(target=watch, daemon=True).start()
    try:
        yield
    finally:
        done.set()


def write_reviewed(tree, base, target, data, landing):
    """Replace a committed regular file, or create a new one, in the review tree. Never follow a link."""
    path = tree / target
    parent = path.parent
    if parent.exists() and parent.resolve(strict=True) != parent:
        raise ValueError('indirect parent for ' + target)
    original = landing.git(tree, '--no-replace-objects', 'cat-file', 'blob', f'{base}:{target}', text=False)
    if original.returncode:
        if path.exists() or path.is_symlink():
            raise ValueError('new file already present: ' + target)
        parent.mkdir(parents=True, exist_ok=True)
        if parent.resolve(strict=True) != parent:
            raise ValueError('indirect parent for ' + target)
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644), 'wb') as stream:
            stream.write(data)
        return
    with os.fdopen(os.open(path, os.O_RDWR | os.O_NOFOLLOW), 'r+b') as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or stream.read() != original.stdout:
            raise ValueError('file differs from the reviewed base: ' + target)
        stream.seek(0)
        stream.write(data)
        stream.truncate()


def action_label(a):
    """How a commit subject names one landed action: `rule add R3`, `skill create <name>`, `change agent <name>`."""
    if a['action'] == 'rule':
        rule = a.get('rule') or {}
        return f"rule {rule.get('op')} {rule.get('id') or rule.get('target')}"
    if a['action'] == 'skill':
        return f"skill {(a.get('skill') or {}).get('op')} {(a.get('skill') or {}).get('name')}"
    return f"{a['action']} agent {', '.join(a['agents'])}"


def record_evidence(tree, candidate, subject, stream):
    """Where the checkout has the kit, its commit gate wants today's evidence: write one note with the kit's own
    `daily.py`. Returns {path: bytes} of the note, the only file a reviewed commit may add beside the
    candidate; its own file (STREAM), so another change's undo never conflicts; {} where the checkout has no kit."""
    daily = Path(tree) / 'tooling/agent-kit/daily.py'
    if not daily.is_file():
        return {}
    run = subprocess.run([sys.executable, '-I', '-B', str(daily), 'note', '--stream', stream, '--reviewed', '--note',
                          f'{subject}: ' + ', '.join(sorted(candidate))], cwd=tree, capture_output=True, text=True)
    path = run.stdout.strip()
    if run.returncode or not EVIDENCE.fullmatch(path):
        raise ValueError('cannot record evidence for the reviewed commit: ' + run.stderr.strip()[-200:])
    return {path: (Path(tree) / path).read_bytes()}


def stage(kit, tree, written):
    """Stage WRITTEN by name, with force: Foundry wrote these files, and a deny-by-default .gitignore hides the new ones
    (G911, #780)."""
    wl = kit.load('worktree_landing')
    added = wl.git(tree, 'add', '-f', '--', *written)
    if added.returncode:
        raise Refused(f"cannot stage {', '.join(written)}: {wl.last_lines(added, 4, 200)}")


def keep_out(kit, tree, item, written, records):
    """WRITTEN less the RECORDS the repository's .gitignore names, each noted in ITEM; any other file it names refuses."""
    out = kit.load('release_files').kept_out(tree, list(written))
    for path in [p for p in out if p not in records]:
        raise Refused(f'.gitignore keeps out {path} (`{out[path]}`): remove that line, or add `!/{path}` after it')
    item['notes'] = item['notes'] + [f'{p} is left out: .gitignore keeps it out (`{line}`)' for p, line in out.items()]
    return {p: data for p, data in written.items() if p not in out}


def commit(kit, root, row, base, item, files):
    """(tree, tip, {path: bytes}): FILES, their records and the daily note as one gated commit on BASE."""
    wl = kit.load('worktree_landing')
    tree = Path(root).parent / f"{Path(root).name}-foundry-{row['job']}-{item['id']}"
    who = [part for key in ('user.name', 'user.email') if (v := wl.out(root, 'config', key)) for part in ('-c', f'{key}={v}')]
    with isolated():
        if tree.exists() or tree.is_symlink() or wl.git(root, 'worktree', 'add', '--detach', str(tree), base).returncode:
            raise Refused('cannot create the review tree')
        candidate = {p: t.encode() for p, t in files.items()}
        records = sibling('dsh_skill_versions').changelogs(root, base, row['job'], [item], candidate)
        written = {**candidate, **{p: t.encode() for p, t in records.items()}}
        written = keep_out(kit, tree, item, written, {*records, '.agents/skills/INDEX.md'})
        for path, data in written.items():
            write_reviewed(tree, base, path, data, wl)
        stage(kit, tree, written)
        subject = 'Foundry: ' + action_label(item)
        note = record_evidence(tree, written, subject, f"foundry-{row['job'][:8]}-{item['id']}")
        if note := keep_out(kit, tree, item, note, note) if note else {}:
            stage(kit, tree, note)
        written.update(note)
        one = sibling('dsh_records').one_line
        body = [f"Why: {one(item['reason'])}"] + [f'Judge: {one(r)}' for r in item['reasons'][:3]] + \
            [f'Follow up: {one(n)}' for n in item['notes'][:5]] + ['Undo: python3 tooling/agent-kit/foundry/dsh_undo.py <this commit> && git push']
        made = wl.git(tree, *who, 'commit', '-q', '-m', f"{subject} after independent review ({row['job']})",
                      '-m', '\n'.join(body), timeout=HOOKS_S)
        if made.returncode:
            raise Refused(f'the commit gates refused it (kept in {tree}): {wl.last_lines(made, 4, 400)}')
        tip = wl.out(tree, 'rev-parse', 'HEAD')
        wl.reviewed_commit(tree, base, tip, written)
    return tree, tip, written
