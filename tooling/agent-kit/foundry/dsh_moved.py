"""A change whose file the trunk changed since the job read it (G990-G995): put onto the newest text, for a judge to rule on.

`check` finds it before a landing: nothing that landed first, and nothing a person committed, is ever overwritten. Where
the two edits are in different places a three-way merge is the new change; where they meet, its author writes it once
more. Either way the whole new text goes to a judge step, whose brief names the commit it was put onto (`onto`), before
it lands. One such round per change. Refused instead: a file created or removed on the trunk meanwhile, one the person's
own unpushed commits changed, and a file that moves once more.
"""
import difflib
import importlib.util
import json
from pathlib import Path


def sibling(name):
    spec = importlib.util.spec_from_file_location('foundry_' + name, Path(__file__).with_name(name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


RULES = 'tooling/agent-kit/repo-rules.jsonl'


class Moved(Exception):
    """ANSWER: {onto, landed {path: diff}, trunk {path: newest text}, action (the merged change, None: write it again)}."""

    def __init__(self, answer):
        super().__init__('moved')
        self.answer = answer


def texts(action):
    """{path: text} ACTION rewrites whole; of the rules file only its own rule. Lines derived from the base are not here."""
    if action['action'] == 'rule':
        return {action['target']: action['text']}
    if action['action'] == 'skill':
        own = f".agents/skills/{action['name']}/"
        return {own + 'SKILL.md': action.get('text'), **{own + 'scripts/' + n: t for n, t in (action.get('scripts') or {}).items()}}
    return dict(action['changes'])


def replaced(action, new):
    """ACTION with the texts NEW {path: text}."""
    if action['action'] == 'rule':
        return dict(action, text=new[action['target']])
    if action['action'] == 'skill':
        out = dict(action, text=new.pop(f".agents/skills/{action['name']}/SKILL.md"))
        return dict(out, scripts={p.rsplit('/', 1)[1]: t for p, t in new.items()}) if new else out
    return dict(action, changes=new)


def seen(root, commit, path, action):
    """What ACTION rewrites in PATH at COMMIT, None where it is not there: the file, or its one rule's lines."""
    text = sibling('dsh_roles').blob(root, commit, path, optional=True)
    if path != RULES or text is None:
        return text

    def own(line):
        try:
            return json.loads(line).get('id') == action.get('id')
        except (ValueError, AttributeError):
            return False
    return '\n'.join(filter(own, text.splitlines())) or None


def merge(path, was, ours, now):
    """OURS and NOW, both made from WAS, as one text; None where they meet. A skill's version is landing's, never merged."""
    undo, lf = sibling('dsh_undo'), sibling('dsh_skill_actions').lf
    if path == RULES:
        return None
    if undo.SKILL.fullmatch(path):
        was, ours, now = (undo.versionless(lf(t))[0] for t in (was, ours, now))
    if was.endswith('\n') and not ours.endswith('\n'):
        ours += '\n'
    out = undo.three_way(ours.encode(), was.encode(), now.encode())
    return None if out is None else out.decode()


def check(root, read, base, action, again, asked=False):
    """Nothing when BASE, the trunk, still has what ACTION was written on at READ; else raise Moved, or ValueError when
    it is refused. AGAIN: it had its one round. ASKED: as dsh_gate.check takes it."""
    ours, git = texts(action), sibling('dsh_roles').git
    at = lambda commit: {p: seen(root, commit, p, action) for p in ours}
    was, now = (at(read), at(base)) if read != base else ({}, {})
    paths = [p for p in was if was[p] != now[p]]
    if not paths:
        return
    names = ', '.join(paths)
    if again:
        raise ValueError('changed on the trunk once more while it was judged on the newer text: ' + names)
    start = at(git(root, 'merge-base', read, base).decode().strip())
    if any(start[p] != was[p] for p in paths):
        raise ValueError('commits of this checkout that are not on the trunk changed it: ' + names)
    if any(now[p] is None or was[p] is None and p != RULES for p in paths):
        raise ValueError('created or removed on the trunk since this job read it: ' + names)
    if RULES in paths and action['op'] != 'add':
        sibling('dsh_gate').check(root, base, action, asked)  # a rule retired there has nothing left to edit
    if action.get('op') == 'retire':
        new = action  # its text is made from the newest one when it lands
    else:
        done = {p: merge(p, was[p], ours[p], now[p]) if p in paths else ours[p] for p in ours}
        new = None if None in done.values() else replaced(action, done)
    lines = lambda text: (text or '').splitlines()
    raise Moved(dict(onto=base, action=new, trunk={p: now[p] for p in paths}, landed={
        p: '\n'.join(difflib.unified_diff(lines(was[p]), lines(now[p]), 'read', 'trunk', lineterm='')) for p in paths}))
