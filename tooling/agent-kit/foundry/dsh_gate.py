"""The one mechanical gate of a Foundry change (G901-G904): what a change is, and the few things that refuse it.

A change is `{"action": ..., "reason", "cite", "label"?}` with one of:
- create, change, merge, retire, connect: `changes` {path: whole new text} over `.dsh/agents/<name>.md`, its cases.json or
  MEMORY.md, and `.agents/skills/<name>/SKILL.md`. The word only names the commit: the files say what changes.
- rule: one repository rule (`tooling/agent-kit/repo-rules.jsonl`) or one AGENTS.md (dsh_rule_actions).
- skill: `name`, `scope`, `agents`, `op` and, once built, `text` and optional `scripts` (dsh_skill_actions).

Refused, and nothing else: a path of the hard core or the repository's protected list, a target a local decision names, a
file that does not parse or would not install (dsh_agentcheck, standing_rules), a change that changes nothing, and one
with no citation left (a request the person typed for this job is one: dsh_request). No word in a text refuses a change: whether it is harmful is the judge's question.
"""
import importlib.util
import json
from pathlib import Path
import re
import sys

AGENT_ACTIONS = ('create', 'change', 'merge', 'retire', 'connect')
AGENT = re.compile(r'\.dsh/agents/([a-z][a-z0-9-]{2,49})\.md')


def sibling(name):
    spec = importlib.util.spec_from_file_location('foundry_' + name, Path(__file__).with_name(name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def listing(root, base):
    """What a proposal starts from at BASE: {agents, skills, rules (paths), decisions, landable}; the files themselves are read
    from the repository. LANDABLE: the owner's publication policy lets Foundry land here."""
    roles, rules = sibling('dsh_roles'), sibling('dsh_rule_actions')
    paths = [p for p in roles.git(root, 'ls-tree', '-r', '-z', '--name-only', base).decode().split('\0') if p]
    agents, skills = [], []
    for path in sorted(paths):
        found, skill = AGENT.fullmatch(path), re.fullmatch(r'\.agents/skills/([a-z][a-z0-9-]{2,49})/SKILL\.md', path)
        if not found and not skill:
            continue
        try:
            fields = roles.front.frontmatter(roles.blob(root, base, path))[0]
        except ValueError:
            fields = None
        fields = fields if isinstance(fields, dict) else {}
        if skill:
            skills.append({'name': skill.group(1), 'description': fields.get('description'), 'retired': bool(fields.get('retired'))})
        else:
            agents.append({'name': found.group(1), **{k: fields.get(k) for k in ('description', 'tools', 'calls', 'skills')},
                           'enabled': fields.get('enabled', True) is not False,
                           'fixed': bool(roles.reserved(root, base, found.group(1)))})
    try:
        roles.require_publication_scope(Path(root), base, 'roster', ['agent'])
        landable = True
    except ValueError:
        landable = False
    records = sibling('dsh_records')
    return {'agents': agents, 'skills': skills, 'landable': landable,
            'decisions': records.decisions(roles.blob(root, base, records.CHARTER, optional=True)),
            'rules': [p for p in sorted(paths) if p == rules.RULES or rules.editable(p)]}


def named(action):
    """The paths ACTION names itself (a skill's own are derived)."""
    if action['action'] == 'rule':
        return [action.get('target')]
    return list(action.get('changes') or {}) if action['action'] in AGENT_ACTIONS else []


def check(root, base, action, asked=False):
    """Refuse, before a model is asked to build or judge it, an ACTION that could never land. ASKED: the person typed this
    job's request, so ACTION may cite it."""
    if not isinstance(action, dict) or action.get('action') not in AGENT_ACTIONS + ('rule', 'skill'):
        raise ValueError('expected one change: ' + ', '.join(AGENT_ACTIONS + ('rule', 'skill')))
    if not isinstance(action.get('reason'), str) or not action['reason'].strip():
        raise ValueError('a change says why')
    if not isinstance(action.get('cite'), list) or not sibling('dsh_request').citations(action['cite'], asked):
        raise ValueError('no citation of this change could be found')
    why = sibling('dsh_rule_actions').touches([p for p in named(action) if isinstance(p, str)]) or \
        sibling('dsh_roles').kit_problem(action)
    if why:
        raise ValueError(why)
    if action['action'] == 'skill' and 'intent' in action:
        skills = sibling('dsh_skill_actions')
        skills.shape(action)
        sibling('dsh_records').refuse_named(root, base, skills.paths(action))
        skills.exists(root, base, action)
        return {}
    return files(root, base, action)


def files(root, base, action):
    """{path: new text} of ACTION at BASE, checked; raises ValueError with the one reason it does not land."""
    change, roles = sibling('dsh_change'), sibling('dsh_roles')
    if action['action'] == 'rule':
        out = sibling('dsh_rule_actions').changes(root, base, action)
    elif action['action'] == 'skill':
        out = sibling('dsh_skill_actions').changes(root, base, action, roles)
    else:
        out = action.get('changes')
        if not isinstance(out, dict) or not out:
            raise ValueError('an agent change names its files')
        skill = sibling('dsh_skill_actions')
        out = {p: skill.written(root, base, m.group(1), t, roles) if isinstance(t, str) and (m := skill.PATH.fullmatch(p)) else t
               for p, t in out.items()}
    change.validate(out, change.policy(root, base)['paths'], change.allowed(action, out))
    sibling('dsh_records').refuse_named(root, base, sorted(out))
    for name in [m.group(1) for m in map(AGENT.fullmatch, out) if m]:
        if roles.reserved(root, base, name):
            raise ValueError('reserved agent name: ' + name)
    problems = sibling('dsh_agentcheck').check(root, base, out)
    if problems:
        first = problems[0]
        raise ValueError(f"agent file refused: {first['file']}: {first['code']}: {first['message']}")
    out = {p: t for p, t in out.items() if roles.blob(root, base, p, optional=True) != t}
    if not out:
        raise ValueError('it changes nothing')
    return out


if __name__ == '__main__':  # the Host's requests: {"action": "list", "base"} or {"action": "check", "base", "change", "asked"?}
    try:
        request, root = json.load(sys.stdin), Path.cwd()
        if request['action'] == 'list':
            print(json.dumps(listing(root, request['base'])))
        elif request['action'] == 'check':
            out, change = {'files': sorted(check(root, request['base'], request['change'], request.get('asked') is True))}, request['change']
            if change['action'] == 'rule' and (person := sibling('dsh_rule_actions').person(root, request['base'])):
                out['person'] = person  # shown to the judge: a job never drops the person's own wish unseen
            print(json.dumps(out))
        else:
            raise ValueError('unknown request')
    except (KeyError, TypeError, ValueError, AttributeError, OSError) as error:
        print(json.dumps({'refused': str(error)[:300]}))
