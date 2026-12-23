"""Check every proposed `.dsh/agents/<name>.md` against the dsh-useragents rules before a gate judges it.

The rules mirror the plugin's own checker (`bin/check.js`) so a file Foundry lands is one the plugin loads with the
authority it was meant to have:

- the `name` equals the filename stem, matches the plugin's name rule and avoids the reserved prefixes;
- the frontmatter parses and holds only the plugin's keys plus Foundry's `skills`; no key pins a model (`provider`,
  `model`, `reasoningEffort`: every agent runs on the session's model); the body is not empty;
- `tools` is an explicit list (omitted or "*" inherits the parent's tools);
- no listed tool is above the ceiling: the committed `.agents/protect.json` `deniedTools`, else the plugin default;
  the built-in spawn tools (subagent, subagent_fork, workflow) only where the committed file already listed them;
- every `calls` entry names another agent that exists at the candidate (the committed tree plus the proposal), and
  none adds a reserved-prefix agent (`kit-`, `foundry-`) the committed file did not already call (G781);
- `maxChildren`, when present, is an integer from 1 to 20;
- every `skills` entry names a skill that exists at the candidate (`.agents/skills/<skill>/SKILL.md` committed, in
  the proposal, or created by another kept action of the same roster job) (G742).

`check(root, base, changes)` returns one {file, code, message} per problem; an empty list means every agent file
in CHANGES passes. Committed files are read at BASE only, never from the working copy.
"""
import importlib.util
import json
from pathlib import Path
import re

AGENT_FILE = re.compile(r'\.dsh/agents/([^/]+)\.md')
SKILL_FILE = re.compile(r'\.agents/skills/([^/]+)/SKILL\.md')
NAME = re.compile(r'[a-z][a-z0-9-]{2,49}')
RESERVED = ('foundry-', 'kit-')  # the skill's own agents; the 2.x upgraders are gone
# The dsh-useragents default ceiling (policy.js DEFAULT_DENIED_TOOLS), used when protect.json has no deniedTools.
DEFAULT_DENIED = ('plugin_manager', 'schedule_create', 'schedule_edit', 'create_goal', 'update_goal',
                  'send_agent_message')
SPAWN = ('subagent', 'subagent_fork', 'workflow')
PROTECT = '.agents/protect.json'


def _sibling(name):
    spec = importlib.util.spec_from_file_location('foundry_check_' + name, Path(__file__).with_name(name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def ceiling(root, base, roles=None):
    """The denied tools: the committed protect.json `deniedTools` when present, else the plugin default."""
    roles = roles or _sibling('dsh_roles')
    raw = roles.blob(root, base, PROTECT, optional=True)
    data = json.loads(raw) if raw else {}
    denied = data.get('deniedTools') if isinstance(data, dict) else None
    if denied is None:
        return list(DEFAULT_DENIED)
    if not isinstance(denied, list) or not all(isinstance(t, str) and t.strip() for t in denied):
        raise ValueError('invalid .agents/protect.json deniedTools')
    return [t.strip() for t in denied]


def agents_at(root, base, changes, roles, extra=()):
    """Agent names at the candidate: committed `.dsh/agents/<name>.md` files, the ones CHANGES adds and EXTRA (agents
    other actions kept beside these changes add, in a roster job of several actions)."""
    listed = roles.git(root, 'ls-tree', '-z', '--name-only', base, '--', '.dsh/agents/').decode().split('\0')
    names = set(extra)
    for path in [p for p in listed if p] + list(changes):
        found = AGENT_FILE.fullmatch(path)
        if found:
            names.add(found.group(1))
    return names


def _fields(text, front):
    """(fields, body) of an agent file, or raise ValueError when its frontmatter does not parse as a mapping."""
    fields, body, _ = front.frontmatter(text)
    if not isinstance(fields, dict):
        raise ValueError('frontmatter is not a mapping')
    return fields, body


def check_file(path, text, incumbent, denied, names, keys, front, pinned=(), skills=None):
    """Problems of one agent file. INCUMBENT is the committed text of the same path, or None for a new agent."""
    problems = []

    def fail(code, message):
        problems.append({'file': path, 'code': code, 'message': message})

    stem = AGENT_FILE.fullmatch(path).group(1)
    if not NAME.fullmatch(stem):
        fail('invalid-name', f'filename stem "{stem}" must match ^[a-z][a-z0-9-]{{2,49}}$')
    elif stem.startswith(RESERVED) and not (incumbent is not None and stem in _sibling('dsh_roles').KIT_EVOLVABLE):
        fail('reserved-name', f'"{stem}" uses a reserved prefix ({", ".join(RESERVED)})')
    try:
        fields, body = _fields(text, front)
    except ValueError as error:
        fail('invalid-frontmatter', str(error)[:200])
        return problems
    name = fields.get('name')
    if not isinstance(name, str) or not NAME.fullmatch(name):
        fail('invalid-name', 'name is required and must match ^[a-z][a-z0-9-]{2,49}$')
    elif name != stem:
        fail('name-mismatch', f'name "{name}" must equal the filename stem "{stem}"')
    if set(fields) & set(pinned):
        fail('model-pin', "an agent may not pin a model: it runs on the session's model")
    extra = sorted(set(fields) - keys - set(pinned))
    if extra:
        fail('unknown-key', 'frontmatter keys outside dsh-useragents and skills: ' + ', '.join(extra))
    if not body.strip():
        fail('empty-body', 'the body (system prompt) must not be empty')
    tools = fields.get('tools')
    if tools is None or tools == '*' or not isinstance(tools, list) or '*' in tools:
        fail('implicit-tools', 'tools is omitted or "*"; list tools explicitly')
    elif not all(isinstance(t, str) and t.strip() for t in tools):
        fail('invalid-frontmatter', 'tools entries must be non-empty strings')
    else:
        above = sorted({t.strip() for t in tools} & set(denied))
        if above:
            fail('above-ceiling', f'tools lists {", ".join(above)}, which the ceiling denies')
        had = set()
        if incumbent is not None:
            try:
                before = _fields(incumbent, front)[0].get('tools')
                had = set(before) if isinstance(before, list) else set()
            except ValueError:
                had = set()
        spawned = sorted({t.strip() for t in tools} & set(SPAWN) - had)
        if spawned:
            fail('spawn-tool', f'tools adds the built-in spawn tool {", ".join(spawned)}; only a person grants it')
    calls = fields.get('calls')
    had_calls = set()
    if incumbent is not None:
        try:
            before = _fields(incumbent, front)[0].get('calls')
            had_calls = set(before) if isinstance(before, list) else set()
        except ValueError:
            had_calls = set()
    if calls is not None:
        if not isinstance(calls, list):
            fail('unknown-call', 'calls must be a list of agent names')
        else:
            for callee in calls:
                if callee == stem or (isinstance(name, str) and callee == name):
                    fail('self-call', 'calls itself')
                elif isinstance(callee, str) and callee.startswith(RESERVED) and callee not in had_calls:
                    fail('reserved-name', f'calls "{callee}", a reserved agent ({", ".join(RESERVED)}): only a person '
                                          'connects one')
                elif not isinstance(callee, str) or callee not in names:
                    fail('unknown-call', f'calls "{callee}", which is not an agent at the candidate')
    listed = fields.get('skills')
    if skills is not None and listed is not None:
        for skill in listed if isinstance(listed, list) else [listed]:
            if not isinstance(skill, str) or skill not in skills:
                fail('unknown-skill', f'skills names "{skill}", which is not a skill at the candidate')
    limit = fields.get('maxChildren')
    if 'maxChildren' in fields and (type(limit) is not int or not 1 <= limit <= 20):
        fail('invalid-max-children', 'maxChildren must be an integer from 1 to 20')
    return problems


def skills_at(root, base, changes, roles, extra=()):
    """Skill names at the candidate: committed `.agents/skills/<name>/SKILL.md`, the ones CHANGES adds and EXTRA."""
    listed = roles.git(root, 'ls-tree', '-z', '-r', '--name-only', base, '--', '.agents/skills/').decode().split('\0')
    found = {m.group(1) for p in [*listed, *changes] for m in [SKILL_FILE.fullmatch(p or '')] if m}
    return found | set(extra)


def check(root, base, changes, extra=(), skills=()):
    """Problems of every `.dsh/agents/<name>.md` in CHANGES ({path: text}) at BASE plus CHANGES; [] when all pass.
    EXTRA names agents that other kept actions of the same roster job add (their `calls` may name them); SKILLS the
    skills they create (a `skills:` entry may name them)."""
    agent_paths = sorted(p for p in changes if AGENT_FILE.fullmatch(p))
    if not agent_paths:
        return []
    roles = _sibling('dsh_roles')
    denied = ceiling(root, base, roles)
    names = agents_at(root, base, changes, roles, extra)
    known = skills_at(root, base, changes, roles, skills)
    problems = []
    for path in agent_paths:
        try:
            incumbent = roles.blob(root, base, path, optional=True)
        except ValueError:
            incumbent = None
        problems += check_file(path, changes[path], incumbent, denied, names, roles.KEYS, roles.front, roles.PINNED,
                               known)
    return problems
