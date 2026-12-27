"""Foundry's `skill` change (G737-G743, G804, G903): create, change or retire one repository skill at
`.agents/skills/<name>/SKILL.md` for one agent, several agents or the whole repository.

`{"action": "skill", "name", "scope": "agent|agents|repo", "agents": [...] (not for repo), "op": "create|change|retire",
"intent" (one paragraph, until the skill builder wrote it) or "text" (the whole SKILL.md; '' to retire) and optional
"scripts" {"<name>.py"|"<name>.sh": text}, "reason", "cite"}`. The files are derived here, never proposed: the SKILL.md
(a create gets `owner: agent-kit:foundry`; a retire gains `retired: true`), its scripts, each listed agent's `skills:`
and, for scope `repo`, its line in `.agents/skills/INDEX.md`. Any repository skill may be changed or retired, whoever
wrote it: a landed change is one commit with an undo. A dropped script stays as committed; nothing is deleted.
"""
import importlib.util
import json
from pathlib import Path
import re
import subprocess

OWNER = 'agent-kit:foundry'
NAME = re.compile(r'[a-z][a-z0-9-]{2,49}')
INDEX = '.agents/skills/INDEX.md'
KIT_SKILLS = ('peer-messages', 'use-subagents', 'paratactic')  # init installs them on every run
PATH = re.compile(r'\.agents/skills/([a-z][a-z0-9-]{2,49})/SKILL\.md')
SCOPES, OPS = ('agent', 'agents', 'repo'), ('create', 'change', 'retire')
SCRIPT = re.compile(r'[a-z][a-z0-9_-]{0,39}\.(?:py|sh)')
MAX_SCRIPTS, SCRIPT_CHARS = 4, 16000
BLANK = ' \t\n\r\v\f\u00a0\ufeff'  # a script of only these is blank
INDEX_HEAD = ('# Repository skills\n\nSkills for every agent and the main session: read the one a task needs. '
              'Foundry skill actions maintain this list.\n\n')


def sibling(name):
    spec = importlib.util.spec_from_file_location('foundry_' + name, Path(__file__).with_name(name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def skill_path(name):
    return f'.agents/skills/{name}/SKILL.md'


def lf(text):
    """TEXT with CRLF and lone CR line ends made LF, so a SKILL.md saved with Windows line ends is read as any other
   """
    return (text or '').replace('\r\n', '\n').replace('\r', '\n')


def scripts_problem(scripts):
    """Why a builder's SCRIPTS are refused, else None."""
    if (not isinstance(scripts, dict) or not 1 <= len(scripts) <= MAX_SCRIPTS
            or not all(isinstance(n, str) and SCRIPT.fullmatch(n) for n in scripts)):
        return f'scripts is {{"<name>.py" or "<name>.sh": text}}, 1 to {MAX_SCRIPTS} files'
    if not all(isinstance(t, str) and t.strip(BLANK) and len(t) <= SCRIPT_CHARS and '\x00' not in t for t in scripts.values()):
        return f'each script is non-blank text of at most {SCRIPT_CHARS} code points, no NUL'
    return None


def shape(action):
    """Refuse a skill action of the wrong shape; returns the listed agents (none for scope repo)."""
    body = {'text': str, 'intent': str, 'scripts': dict}
    if (action.get('scope') not in SCOPES or action.get('op') not in OPS or not isinstance(action.get('name'), str)
            or not NAME.fullmatch(action['name']) or not any(k in action for k in ('text', 'intent'))
            or not all(isinstance(action[k], t) for k, t in body.items() if k in action)
            or ('intent' in action and not action['intent'].strip())):
        raise ValueError('invalid skill action')
    if action.get('scripts') and scripts_problem(action['scripts']):
        raise ValueError(scripts_problem(action['scripts']))
    agents = action.get('agents') or [] if action['scope'] != 'repo' else []
    if action['scope'] != 'repo' and (not isinstance(agents, list) or not agents or len(set(agents)) != len(agents)
                                      or not all(isinstance(a, str) and NAME.fullmatch(a) for a in agents)):
        raise ValueError('a skill that is not for the whole repository lists its agents')
    return agents


def exists(root, base, action, roles=None):
    """Refuse a create of a committed skill, or a change or retire of a missing one."""
    there = (roles or sibling('dsh_roles')).blob(root, base, skill_path(action['name']), optional=True) is not None
    if there != (action['op'] != 'create'):
        raise ValueError(('skill already exists: ' if there else 'no such skill: ') + action['name'])


def paths(action):
    """The files a skill action may change: its SKILL.md, the index (scope repo), the listed agents' files, and its own
    landing-written `CHANGELOG.md` (G780), and its `scripts/` files (G804)."""
    agents = action.get('agents') or [] if action.get('scope') != 'repo' else []
    own, scripts = f".agents/skills/{action['name']}/", action.get('scripts')
    return [skill_path(action['name'])] + ([INDEX] if action.get('scope') == 'repo' else []) + \
        [f'.dsh/agents/{a}.md' for a in agents] + [own + 'CHANGELOG.md'] + \
        ([own + 'scripts/' + n for n in sorted(scripts) if isinstance(n, str)] if isinstance(scripts, dict) else [])


def check_paths(changed, action):
    """Raise `skill action path not allowed: <path>` for any path outside paths(ACTION)."""
    allowed = set(paths(action))
    for path in sorted(changed):
        if path not in allowed:
            raise ValueError('skill action path not allowed: ' + str(path)[:120])


def _with_meta(text, roles, **fields):
    """TEXT with FIELDS set in its frontmatter (written as `key: value` lines; existing keys replaced)."""
    head = re.match(r'\A---\n(.*?)\n---\n?', text, re.S)
    lines = head.group(1).split('\n') if head else []
    body = text[head.end():] if head else text
    for key, value in fields.items():
        lines = [ln for ln in lines if not re.match(rf'{key}\s*:', ln)] + [f'{key}: {value}']
    return '---\n' + '\n'.join(lines) + '\n---\n' + body


def _listing(text, name, add):
    """An agent file's text with NAME added to (ADD) or removed from its `skills:` frontmatter list."""
    head = re.match(r'\A---\n(.*?)\n---\n', text, re.S)
    if not head:
        raise ValueError('agent file without frontmatter')
    lines = head.group(1).split('\n')
    at = next((i for i, ln in enumerate(lines) if ln.startswith('skills:')), None)
    listed = re.findall(r'[a-z][a-z0-9-]*', lines[at].split(':', 1)[1]) if at is not None else []
    new = sorted(set(listed) | {name}) if add else [s for s in listed if s != name]
    line = f"skills: [{', '.join(new)}]" if new else None
    if at is None:
        lines = lines + ([line] if line else [])
    else:
        lines = lines[:at] + ([line] if line else []) + lines[at + 1:]
    return '---\n' + '\n'.join(lines) + '\n---\n' + text[head.end():]


def _index(text, name, add, description):
    lines = [ln for ln in (text or INDEX_HEAD).rstrip('\n').split('\n') if not ln.startswith(f'- `{name}`')]
    if add:
        lines.append(f'- `{name}` (`{skill_path(name)}`): {description}')
    return '\n'.join(lines) + '\n'


def seed_index(target):
    """init: write INDEX, which AGENTS.md points at, when TARGET has none: one line per skill there that git does not
    ignore and nobody retired (G924). An existing list is never touched."""
    target = Path(target)
    dest = target / INDEX
    if dest.exists() or dest.is_symlink():
        return
    front, text = sibling('dsh_roles').front, None
    for path in sorted(dest.parent.glob('*/SKILL.md')):
        name = path.parent.name
        try:
            meta = front.frontmatter(path.read_text())[0]
        except (OSError, ValueError):
            meta = None
        meta = meta if isinstance(meta, dict) else {}
        if str(meta.get('retired')).lower() == 'true' or subprocess.run(
                ['git', '-C', str(target), 'check-ignore', '-q', '--', path.relative_to(target).as_posix()],
                capture_output=True).returncode == 0 and name not in KIT_SKILLS:
            continue
        text = _index(text, name, True, ' '.join(str(meta.get('description') or name).split())[:200].rstrip())
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(text or INDEX_HEAD)
    print(f'wrote {dest}')


def written(root, base, name, text, roles, op=None):
    """The SKILL.md text landed for skill NAME at BASE, for a `skill` action and an agent change's skill file alike (OP
    None: create when the file is absent, else change): LF line ends, the owner mark on a create, the version landing
    computes (never the model's, G780); it names itself and has a body."""
    current = roles.blob(root, base, skill_path(name), optional=True)
    op = op or ('create' if current is None else 'change')
    out = _with_meta(lf(text), roles, version=sibling('dsh_skill_versions').next_version(current, op),
                     **({'owner': OWNER} if op == 'create' else {}))
    meta, body, _ = roles.front.frontmatter(out)
    if not isinstance(meta, dict) or meta.get('name') != name or not body.strip():
        raise ValueError(f'the skill file must name itself {name} and have a body')
    return out


def changes(root, base, action, roles=None):
    """{path: new text} of a skill ACTION at BASE after the name and path checks; raises ValueError."""
    roles = roles or sibling('dsh_roles')
    agents = shape(action)
    exists(root, base, action, roles)
    name, op = action['name'], action['op']
    path = skill_path(name)
    if op == 'retire':
        text = _with_meta(lf(roles.blob(root, base, path)), roles, retired='true')
    elif 'text' not in action:
        raise ValueError('a skill is built before it lands')
    else:
        text = written(root, base, name, action['text'], roles, op)
    out = {path: text}
    for file, script in sorted((action.get('scripts') or {}).items()) if op != 'retire' else ():  # RECUR (G804)
        out[f'.agents/skills/{name}/scripts/{file}'] = lf(script)
    for agent in agents:
        incumbent = roles.blob(root, base, roles.agent_path(agent), optional=True)
        if incumbent is None:
            raise ValueError('a skill action lists only committed agents: ' + agent)
        listed = _listing(incumbent, name, op != 'retire')
        if listed != incumbent:
            out[roles.agent_path(agent)] = listed
    if action['scope'] == 'repo':
        meta = roles.front.frontmatter(text)[0]
        before = roles.blob(root, base, INDEX, optional=True)
        out[INDEX] = _index(before, name, op != 'retire', ' '.join(str((meta or {}).get('description') or name).split())[:200].rstrip())
    check_paths(out, action)
    return out
