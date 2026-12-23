"""The paths a Foundry change may write, and the repository's protection policy (G561, G901).

A change writes agent files, skill files, the repository's rules file or an AGENTS.md; nothing else is a Foundry change.
Protected paths (ALWAYS: the kit's tooling, hooks, instructions, publication and protection policy, Foundry's charter
and records; the repository's own `.agents/protect.json` list, read at the committed base) are refused, except the one
path a rule or skill action is for (`allowed`). Hidden cases (`heldout.json`) are never written by a model.
"""
import json
import os
from pathlib import Path, PurePosixPath
import importlib.util
import re
import subprocess

WRITES = re.compile(r'\.dsh/agents/[a-z][a-z0-9-]{2,49}(?:\.md|/cases\.json|/MEMORY\.md)|\.agents/skills/[a-z][a-z0-9-]{0,62}/'
                    r'(?:SKILL\.md|scripts/[a-z][a-z0-9_-]{0,39}\.(?:py|sh))')
ALWAYS = ('.git/', '.githooks/', 'tooling/', '.agents/protect.json', '.agents/models.json',
          '.agents/publication.json', '.agents/rule-guards.json', 'AGENTS.md', 'memory/', '.dsh/foundry/',
          '.agents/skills/INDEX.md')
REPO_RULES, INDEX = 'tooling/agent-kit/repo-rules.jsonl', '.agents/skills/INDEX.md'
MAX_FILES, MAX_BYTES = 24, 262144
HIDDEN = re.compile(r'\.dsh/agents/[^/]+/heldout\.json')


def sibling(name):
    spec = importlib.util.spec_from_file_location('foundry_' + name, Path(__file__).with_name(name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def safe(path):
    parts = PurePosixPath(path).parts
    return (isinstance(path, str) and path and not path.startswith('/') and '\\' not in path and '\x00' not in path
            and all(p not in ('', '.', '..') for p in parts) and str(PurePosixPath(*parts)) == path)


def protected(path, extra, allow=()):
    # Hidden cases are added by a person (dsh_heldout): a model cannot write salted hashes it may not know.
    # ALLOW: the protected paths one roster rule or skill action may write (allowed()); nothing else is lifted.
    under = lambda names: any(path == p.rstrip('/') or path.startswith(p.rstrip('/') + '/') for p in names)
    if path in allow and not under(extra) and not HIDDEN.fullmatch(path):
        return False
    return under((*ALWAYS, *extra)) or path.endswith('/AGENTS.md') or bool(HIDDEN.fullmatch(path))


def allowed(action, paths):
    """The protected paths ACTION may write among PATHS: a rule action its one target (the rules file or an AGENTS.md;
    dsh_rule_actions decides which), a skill action the skill index; every other action none."""
    kind, target = action.get('action'), action.get('target')
    if kind == 'rule' and isinstance(target, str) and (target == REPO_RULES or target.split('/')[-1] == 'AGENTS.md'):
        return {target} & set(paths)
    return {INDEX} & set(paths) if kind == 'skill' else set()


def validate(changes, protect, allow=()):
    """Refuse CHANGES ({path: text}) with an unsafe, protected or foreign path, or content that is no text."""
    if not isinstance(changes, dict) or not 1 <= len(changes) <= MAX_FILES:
        raise ValueError(f'a change touches 1 to {MAX_FILES} files')
    for path, text in changes.items():
        if not safe(path):
            raise ValueError('unsafe path: ' + repr(path))
        if protected(path, protect, allow):
            raise ValueError('protected path: ' + path)
        if path not in allow and not WRITES.fullmatch(path):
            raise ValueError('not a file Foundry changes: ' + path)
        if not isinstance(text, str) or len(text.encode()) > MAX_BYTES or '\x00' in text:
            raise ValueError('invalid content for ' + path)


def _git(root, *args, text=True):
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_CONFIG_NOSYSTEM='1', GIT_TERMINAL_PROMPT='0', GIT_NO_REPLACE_OBJECTS='1')
    return subprocess.run(['git', '-C', str(root), *args], capture_output=True, text=text, env=env, timeout=60)


def policy(root, base):
    """The repository's `.agents/protect.json` at the committed BASE: {'paths': extra protected paths}."""
    shown = _git(root, 'show', f'{base}:.agents/protect.json')
    if shown.returncode:
        return {'paths': []}
    data = json.loads(shown.stdout)
    paths = data.get('paths', []) if isinstance(data, dict) else None
    if not isinstance(paths, list) or not all(isinstance(p, str) and safe(p.rstrip('/')) for p in paths):
        raise ValueError('invalid .agents/protect.json')
    return {'paths': paths}
