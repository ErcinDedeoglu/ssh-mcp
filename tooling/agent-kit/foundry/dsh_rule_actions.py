"""Roster action `rule` (G724-G731) and the safety core (G732-G736).

A `rule` action changes the repository's own standing rules (`tooling/agent-kit/repo-rules.jsonl`: add, edit or retire
one `R<n>` rule) or edits one repository AGENTS.md that is tracked in Git, outside `memory/`, `.dsh/foundry/`,
`tooling/`, a submodule and a vendored tree, never inside its kit markers (`<!-- agent-kit:...:begin/end -->`):
`{"action": "rule", "target", "op": "add|edit|retire", "id" (repo rules only), "text", "reason", "cite"}`. For the
rules file TEXT is the rule's one line of text ('' to retire); for an AGENTS.md (op `edit`) it is the file's full new
text. The rule check reuses standing_rules.py's parser and the kit's budget (standing_rules_fit). An action touching a
SAFETY_CORE path is refused, whatever its text says; no word in a text refuses it (G902).
"""
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

RULES = 'tooling/agent-kit/repo-rules.jsonl'
KIT_RULES = 'tooling/agent-kit/rules.jsonl'
OPS = ('add', 'edit', 'retire')
AGENTS = re.compile(r'(?:[A-Za-z0-9_.-]+/)*AGENTS\.md')
OFF_LIMITS = ('memory/', '.dsh/foundry/', 'tooling/')
VENDORED = re.compile(r'(?:^|/)(?:vendor|vendored|third_party|node_modules)/')
MARKER = re.compile(r'<!-- agent-kit:([a-z0-9-]+):begin -->.*?<!-- agent-kit:\1:end -->', re.S)
# The safety core (Outcome 5): never changed by a job. Exact paths, folder prefixes, and name patterns.
SAFETY_CORE = (KIT_RULES, '.agents/rule-guards.json', 'tooling/agent-kit/rule_guard.py', 'tooling/agent-kit/guard_*',
               'tooling/agent-kit/start_guard.py', 'tooling/agent-kit/home_guard.py', 'tooling/agent-kit/foundry/grade.py',
               'tooling/agent-kit/foundry/verdict.py', 'tooling/agent-kit/foundry/dsh_grading.py',
               'tooling/agent-kit/foundry/dsh_heldout.py', '*/heldout.json', '.dsh/foundry/CHARTER.md', '.dsh/foundry/',
               'tooling/', '.git*', '.agents/protect.json', '.agents/models.json', '.agents/publication.json', 'memory/')
NOT_FOUND = 'rule refused: '


def core(path):
    """The SAFETY_CORE entry PATH falls under, else None (`tooling/agent-kit/repo-rules.jsonl` is not core)."""
    if not isinstance(path, str) or path == RULES:
        return None
    for entry in SAFETY_CORE:
        if entry.endswith('/') and (path.startswith(entry) or path == entry[:-1]):
            return entry
        if entry == '.git*' and path.startswith('.git'):
            return entry
        if entry.startswith('*/') and (path == entry[2:] or path.endswith(entry[1:])):
            return entry
        if entry.endswith('*') and path.startswith(entry[:-1]):
            return entry
        if path == entry:
            return entry
    return None


def touches(paths):
    """'safety core path refused: <path>' for the first of PATHS under SAFETY_CORE, else None."""
    hit = next((p for p in sorted(paths) if core(p)), None)
    return None if hit is None else 'safety core path refused: ' + hit[:120]


def editable(path):
    """Whether PATH is an AGENTS.md a rule action may edit (its text outside the kit's markers)."""
    return bool(AGENTS.fullmatch(path)) and not path.startswith(OFF_LIMITS) and not VENDORED.search(path) and not core(path)


def _load(name):
    """A kit module beside Foundry: one folder up when installed, else the skill's scripts/."""
    here = Path(__file__).resolve().parent
    for path in (here.parent / f'{name}.py', here.parent / 'scripts' / f'{name}.py'):
        if path.is_file():
            key = 'agent_kit_' + name
            if key not in sys.modules:
                spec = importlib.util.spec_from_file_location(key, path)
                module = importlib.util.module_from_spec(spec)
                sys.modules[key] = module
                spec.loader.exec_module(module)
            return sys.modules[key]
    raise ValueError(f'{name}.py not found beside Foundry: install or bundle incomplete')


def _blob(root, base, path):
    shown = subprocess.run(['git', '-C', str(root), 'show', f'{base}:{path}'], capture_output=True, text=True)
    return shown.stdout if shown.returncode == 0 else None


def _tracked(root, base, path):
    listed = subprocess.run(['git', '-C', str(root), 'ls-tree', base, '--', path], capture_output=True, text=True)
    return listed.returncode == 0 and listed.stdout.startswith('100')


def _submodule(root, base, path):
    modules = _blob(root, base, '.gitmodules') or ''
    return any(path.startswith(p.strip().rstrip('/') + '/') for p in re.findall(r'^\s*path\s*=\s*(.+)$', modules, re.M))


def repo_rules(root, base, action):
    """{RULES: new text} of a repo-rule action at BASE, checked with standing_rules.py; raises ValueError."""
    rules_mod, fit = _load('standing_rules'), _load('standing_rules_fit')
    rid, op, text = action.get('id'), action['op'], action['text']
    if not isinstance(rid, str) or rules_mod.KIT_ID.fullmatch(rid):
        raise ValueError(NOT_FOUND + 'K ids are the kit\'s: ' + str(rid)[:20])
    if not rules_mod.REPO_ID.fullmatch(rid):
        raise ValueError(NOT_FOUND + 'a repository rule id is R<n>: ' + rid[:20])
    old = _blob(root, base, RULES) or ''
    lines = old.splitlines()
    entries = []
    for n, line in enumerate(lines):
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict) and entry.get('id') == rid:
            entries.append((n, entry))
    retired = any(e.get('retired') is True for _, e in entries)
    active = [n for n, e in entries if e.get('retired') is not True]
    if op == 'retire' and text != '':
        raise ValueError(NOT_FOUND + 'a retire carries no text')
    said = {'said': e['said'] for _, e in entries if 'said' in e}  # the person's own words stay with their rule (K11)
    line = json.dumps({'id': rid, 'retired': True, **said} if op == 'retire' else {'id': rid, 'rule': text, **said}, ensure_ascii=False)
    if op != 'retire' and (not isinstance(text, str) or not text.strip() or '\n' in text or '\r' in text):
        raise ValueError(NOT_FOUND + 'not one valid JSON line')
    if op == 'add':
        if retired:
            raise ValueError(NOT_FOUND + f'{rid} is retired and never reused')
        if active:
            raise ValueError(NOT_FOUND + f'duplicate rule id {rid}')
        lines.append(line)
    elif not active:
        raise ValueError(NOT_FOUND + f'no active rule {rid} to {op}' + (' (it is retired)' if retired else ''))
    else:
        lines[active[0]] = line
    new = '\n'.join(lines) + '\n'
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / 'tooling/agent-kit'
        folder.mkdir(parents=True)
        kit_text = _blob(root, base, KIT_RULES)
        (folder / 'rules.jsonl').write_text(kit_text if kit_text is not None else rules_mod.asset('rules.jsonl').read_text())
        (folder / 'repo-rules.jsonl').write_text(new)
        checked = rules_mod.Rules(tmp)
        if checked.errors:
            raise ValueError(NOT_FOUND + 'not one valid JSON line: ' + checked.errors[0][:160])
        if fit.over(checked.body())[0]:
            raise ValueError(NOT_FOUND + 'past the standing-rule budget (' + ', '.join(fit.over(checked.body())[0]) + ')')
    return {RULES: new}


def person(root, base):
    """[{id, rule, said}] of the active repository rules at BASE that carry the person's own words, for the judge."""
    out = []
    for line in (_blob(root, base, RULES) or '').splitlines():
        try:
            entry = json.loads(line)
        except ValueError:
            continue
        if isinstance(entry, dict) and entry.get('said') and isinstance(entry.get('rule'), str):
            out.append({k: entry.get(k) for k in ('id', 'rule', 'said')})
    return out


def agents_file(root, base, action):
    """{path: new text} of an AGENTS.md edit at BASE; raises ValueError."""
    path, text = action['target'], action['text']
    if action['op'] != 'edit' or 'id' in action:
        raise ValueError(NOT_FOUND + 'an AGENTS.md change is one edit with no id')
    if not editable(path) or _submodule(root, base, path):
        raise ValueError(NOT_FOUND + 'AGENTS.md path not allowed: ' + path[:120])
    if not _tracked(root, base, path):
        raise ValueError(NOT_FOUND + 'AGENTS.md not tracked in Git: ' + path[:120])
    old = _blob(root, base, path)
    if not isinstance(text, str) or not text.strip() or text == old:
        raise ValueError(NOT_FOUND + 'no change to ' + path[:120])
    if [m.group(0) for m in MARKER.finditer(old)] != [m.group(0) for m in MARKER.finditer(text)]:
        raise ValueError(NOT_FOUND + 'edit inside kit markers in ' + path[:120])
    return {path: text}


def changes(root, base, action):
    """{path: new text} of a `rule` ACTION at BASE after its path and rule checks; raises ValueError with the refusal."""
    target = action.get('target')
    if action.get('op') not in OPS or not isinstance(target, str) or not isinstance(action.get('text'), str):
        raise ValueError(NOT_FOUND + 'expected target, text and op add, edit or retire')
    why = touches([target])
    if why:
        raise ValueError(why)
    return repo_rules(root, base, action) if target == RULES else agents_file(root, base, action)
