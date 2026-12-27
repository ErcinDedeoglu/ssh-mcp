"""Skill versions and changelogs (FLAGFIX, G780). Every SKILL.md a Foundry skill action, or an agent action's own skill
file, writes carries `version: <semver>` in its frontmatter, computed here and never taken from the optimizer: a create
gets 1.0.0 (a version the text carries is replaced), a change the minor version above the one committed at base (1.0.0
when the base has none, so 1.1.0), and a retire keeps the version (`dsh_skill_actions.written` stamps it). Landing writes
`.agents/skills/<name>/CHANGELOG.md` (created on the first entry, appended after) in the change's own commit. An entry names the skill's `scripts/` files the same action writes (G804).
A kit-shipped skill (peer-messages, use-subagents, paratactic) is bumped the same way from the version in its SKILL.md at base, and its existing
CHANGELOG.md gets the entry.
"""
import importlib.util
from pathlib import Path
import re
import time

SEMVER = re.compile(r'(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)')
SKILL = re.compile(r'\.agents/skills/([a-z][a-z0-9-]{2,49})/SKILL\.md')
FIRST = '1.0.0'


def sibling(name):
    spec = importlib.util.spec_from_file_location('foundry_' + name, Path(__file__).with_name(name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def log_path(name):
    return f'.agents/skills/{name}/CHANGELOG.md'


def version_of(text):
    """The semver `version:` in TEXT's frontmatter, else None."""
    head = re.match(r'\A---\n(.*?)\n---', (text or '').replace('\r\n', '\n'), re.S)
    found = re.search(r'^version:\s*["\']?([^"\'\s]+)["\']?\s*$', head.group(1) if head else '', re.M)
    return found.group(1) if found and SEMVER.fullmatch(found.group(1)) else None


def next_version(current, op):
    """The version a skill gets: OP create 1.0.0, change the minor above CURRENT's (the committed text; 1.0.0 when it
    has none), retire CURRENT's own (None: unchanged)."""
    if op == 'create':
        return FIRST
    if op == 'retire':
        return version_of(current)
    major, minor, _ = (int(n) for n in SEMVER.fullmatch(version_of(current) or FIRST).groups())
    return f'{major}.{minor + 1}.0'


def changelogs(root, base, job, actions, candidate):
    """{path: text} of each landed skill's CHANGELOG.md: one entry per SKILL.md among the landed ACTIONS' targets
    (CANDIDATE: {path: bytes}); OP the skill action's own, else create when absent at BASE, else change."""
    records, out = sibling('dsh_records'), {}
    for a in actions:
        for path in a.get('targets') or []:
            found = SKILL.fullmatch(path)
            if not found or path not in candidate:
                continue
            before = records._blob(root, base, path)
            op = (a.get('skill') or {}).get('op') if a.get('action') == 'skill' else ('create' if before is None else 'change')
            text = candidate[path].decode() if isinstance(candidate[path], bytes) else candidate[path]
            name, version = found.group(1), version_of(text) or '-'
            own = f'.agents/skills/{name}/scripts/'  # G804: the scripts the same action writes
            scripts = sorted(p[len(own):] for p in a.get('targets') or [] if p.startswith(own))
            entry = (f"- {time.strftime('%Y-%m-%d')} job {job[:12]}: {op} ({a['id']}) at base {base}, version {version}"
                     f"{'; scripts ' + ', '.join(scripts) if scripts else ''}. Reason: "
                     f"{records.one_line(a.get('reason'), 400)} Undo: revert the commit job {job} landed "
                     f"(`/kit report {job}` names it): `python3 tooling/agent-kit/foundry/dsh_undo.py <commit> && git push`.")
            out[log_path(name)] = records._append(records._blob(root, base, log_path(name)),
                                                  f'# {name} changelog\n\nEvery version of this skill, newest last; '
                                                  'Foundry\'s entries are written only by landing.\n\n',
                                                  entry, records.RECORD_CAP)
    return out
