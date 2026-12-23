"""Read a repository agent at an immutable Git revision. No working-copy imports or hooks.

The agent is `.dsh/agents/<name>.md` (the dsh-useragents format: frontmatter plus a Markdown body that is its prompt);
Foundry's data sits beside it in `.dsh/agents/<name>/` (cases.json, heldout.json, MEMORY.md), skills stay in
`.agents/skills/<skill>/SKILL.md`. An agent has no model of its own: every agent and job runs on the session's
provider, model and effort. A file that pins `provider`, `model` or `reasoningEffort` is refused with a fixed reason
(never quoting the file), and `.agents/models.json` is not read. `cases.json` may carry an `about` note (a string)."""
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys

spec = importlib.util.spec_from_file_location('foundry_role_frontmatter', Path(__file__).with_name('agent_frontmatter.py'))
front = importlib.util.module_from_spec(spec)
spec.loader.exec_module(front)
NAME = re.compile(r'[a-z][a-z0-9-]{0,62}')
AGENT = re.compile(r'[a-z][a-z0-9-]{2,49}')  # the dsh-useragents name rule
RESERVED = ('foundry-', 'kit-')  # the skill's own agents; the 2.x upgraders are gone
# The kit agents (G785, G788; kit_manifest.PROTECTED is the installed twin of KIT_PROTECTED): Foundry may only `change`
# an evolvable one's file; any action on a protected one, and any other reserved-prefix name, is refused.
KIT_PROTECTED = ('kit-upgrader', 'kit-upgrade-worker', 'kit-upgrade-judge', 'kit-foundry-judge-reference')
KIT_EVOLVABLE = ('kit-foundry-supervisor', 'kit-foundry-optimizer', 'kit-foundry-judge', 'kit-foundry-evolver',
                 'kit-foundry-variant', 'kit-skill-builder')
GRADERS, REFERENCE = ('kit-foundry-judge', 'kit-foundry-variant'), 'kit-foundry-judge-reference'
PUBLICATION = '.agents/publication.json'
# The dsh-useragents frontmatter keys agent-kit accepts, plus Foundry's own `skills:` list. dsh-useragents itself
# also accepts provider, model and reasoningEffort; agent-kit refuses those by choice (PINNED below).
KEYS = {'name', 'description', 'context', 'maxTokens', 'tools',
        'disallowedTools', 'delegate', 'agentsMd', 'enabled', 'order', 'calls', 'maxChildren', 'skills'}
# Keys that choose a model: refused in every agent file, since every role runs on the session's model.
PINNED = ('provider', 'model', 'reasoningEffort')
PIN_REASON = "an agent may not pin a model: it runs on the session's model"
# What replay may compare: everything else in the frontmatter (tools, calls, ...) is authority, never judged.
REPLAYED = {'description', 'skills'}
CASE_KEYS = {'cases', 'k', 'about'}  # cases.json: the cases, runs per case and a note for people
OID = re.compile(r'(?:[0-9a-f]{40}|[0-9a-f]{64})')


def git(root, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_NO_REPLACE_OBJECTS='1', GIT_NO_LAZY_FETCH='1', GIT_TERMINAL_PROMPT='0')
    p = subprocess.run(['git', '-C', str(root), *args], capture_output=True, env=env, timeout=10)
    if p.returncode:
        raise ValueError('cannot resolve role revision')
    return p.stdout


def blob(root, revision, path, optional=False):
    entry = git(root, 'ls-tree', '-z', '-l', revision, '--', path)
    if not entry and optional:
        return None
    fields, _, actual = entry.partition(b'\t')
    if actual != path.encode() + b'\0' or not fields.startswith(b'100644 blob '):
        raise ValueError('expected a regular tracked file: ' + path)
    _, _, oid, size = fields.split()
    if int(size) > 262144:
        raise ValueError('role input too large')
    return git(root, 'cat-file', 'blob', oid.decode()).decode('utf-8')


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError('duplicate JSON key')
    return dict(pairs)


def agent_path(name):
    return f'.dsh/agents/{name}.md'



def kit_problem(action):
    """Why roster ACTION is refused for a kit agent it names (G788), else None: only a `change` of an evolvable kit
    agent's own file (or a skill action listing one); any action on a protected one, and any new reserved name."""
    paths = list(action.get('changes') or {}) if isinstance(action.get('changes'), dict) else []
    names = [p.split('/')[2].split('.')[0] for p in paths if isinstance(p, str) and p.startswith('.dsh/agents/')]
    if action.get('action') == 'skill' and isinstance(action.get('agents'), list):
        names += [a for a in action['agents'] if isinstance(a, str)]
    for name in [n for n in names if n.startswith(RESERVED)]:
        if name in KIT_PROTECTED:
            return 'protected kit agent refused: ' + name
        if name not in KIT_EVOLVABLE:
            return 'new kit agent name refused: ' + name
        if action.get('action') not in ('change', 'skill') or any(
                p.startswith(f'.dsh/agents/{name}') and p != f'.dsh/agents/{name}.md' for p in paths):
            return 'kit agent refused: only a change of an evolvable kit agent\'s file: ' + name
    return None



def reserved(root, base, name):
    """Whether NAME is a reserved agent name a roster change may not write: a reserved prefix, unless NAME is an
    evolvable kit agent committed at BASE (G788)."""
    return name.startswith(RESERVED) and not (name in KIT_EVOLVABLE and blob(root, base, agent_path(name), optional=True))


def graders(action):
    """The grading kit agents (GRADERS) whose file ACTION changes: such a change is judged by REFERENCE (G788). A skill
    action listing one changes no grader file, so it is judged and evaluated as any skill."""
    paths = action.get('changes') if isinstance(action, dict) and isinstance(action.get('changes'), dict) else {}
    return sorted(g for g in GRADERS if f'.dsh/agents/{g}.md' in paths)


def data_path(name, file):
    return f'.dsh/agents/{name}/{file}'


def resolve(root, revision, name, overlay=None):
    """The agent at REVISION. OVERLAY maps paths to proposed text read in place of the committed files (a candidate
    that has no commit yet). The agent has no route of its own: it runs on its caller's, the session's model."""
    if not AGENT.fullmatch(name) or (name.startswith(RESERVED) and name not in KIT_EVOLVABLE):
        raise ValueError('invalid or reserved agent name')
    if not OID.fullmatch(revision) or git(root, 'cat-file', '-t', revision).strip() != b'commit':
        raise ValueError('expected a full commit id')
    overlay = overlay or {}

    def read(path, optional=False):
        return overlay[path] if path in overlay else blob(root, revision, path, optional)

    fields, prompt, _ = front.frontmatter(read(agent_path(name)))
    if not isinstance(fields, dict):
        raise ValueError('agent must hold only dsh-useragents fields and skill references')
    if any(k in fields for k in PINNED):
        raise ValueError(PIN_REASON)
    if fields.get('name') != name or not prompt.strip() or set(fields) - KEYS:
        raise ValueError('agent must hold only dsh-useragents fields and skill references')
    for key in ('tools', 'disallowedTools', 'calls'):
        if key in fields and not (isinstance(fields[key], list) and all(isinstance(v, str) for v in fields[key])):
            raise ValueError(f'expected a list of names in {key}')
    names = fields.get('skills', [])
    if not isinstance(names, list) or len(names) > 32:
        raise ValueError('expected a list of skill names')
    skills = {}
    for skill in names:
        if not isinstance(skill, str) or not NAME.fullmatch(skill) or skill in skills:
            raise ValueError('invalid skill reference')
        meta, body, _ = front.frontmatter(read(f'.agents/skills/{skill}/SKILL.md'))
        if not isinstance(meta, dict) or meta.get('name') != skill or not body.strip():
            raise ValueError('invalid skill identity')
        skills[skill] = body.strip()
    memory = read(data_path(name, 'MEMORY.md'), optional=True)
    authority = {k: v for k, v in fields.items() if k not in REPLAYED}
    return dict(revision=revision, name=name, prompt=prompt.strip(), memory=memory, skills=skills,
                tools=fields.get('tools'), authority=authority)


def refusal(error):
    """The step engine's answer (dsh_steps.main) to an event refused with ERROR: its reason as `why` only for a ValueError
    in fixed wording, so no path, id or model text is quoted (G792)."""
    why = str(error) if type(error) is ValueError else ''
    return {'status': 'refused', **({'why': why} if re.fullmatch(r"[A-Za-z][A-Za-z ,;:'()-]{0,159}", why) else {})}


PUBLISHABLE = {'prompt', 'text', 'eval', 'tool', 'agent'}
ROSTER = 'roster'  # the top-level key for roster changes : "roster": ["agent"]


def require_publication_scope(root, base, name, kinds=('prompt',)):
    """Agent ownership is independent of evaluator approval. A pending reservation wins. The owner lists which kinds
    of change may land for the agent in `.agents/publication.json`: `prompt` (the body of `.dsh/agents/<name>.md`), `text` (its prompt, memory and listed skills),
    `eval` (its visible cases) and `tool` (other files), as one string or a list. Every kind in KINDS must be allowed.
    The top-level key `roster` with `agent` lets a roster job create, change, merge or retire repository agents;
    `agent` is valid only there, and the `roster` key holds nothing else. Without the file a roster job may land: turning
    Foundry on allows it, and a file without that grant, such as `{"roster": []}`, opts the repository out (G907)."""
    rel = PUBLICATION
    if not AGENT.fullmatch(name) or not OID.fullmatch(base) or name.startswith(RESERVED):
        raise ValueError('invalid publication scope')
    raw = blob(root, base, rel, optional=True)
    if raw is None and name == ROSTER and set(kinds) == {'agent'} and not os.path.lexists(root / rel):
        return
    policy = json.loads(raw, object_pairs_hook=unique) if raw else None
    allowed = policy.get(name) if isinstance(policy, dict) else None
    allowed = [allowed] if isinstance(allowed, str) else allowed
    if (not isinstance(allowed, list) or not allowed or not set(allowed) <= PUBLISHABLE
            or not set(kinds) <= set(allowed) | ({'prompt'} if 'text' in allowed else set())
            or (name == ROSTER) != ('agent' in allowed) or (name == ROSTER and set(allowed) != {'agent'})):
        raise ValueError('role reserved for its owner')
    path = root / rel
    if (path.resolve() != path or not path.is_file() or path.stat().st_size > 262144 or path.read_bytes() != raw.encode()
            or git(root, 'diff', '--cached', '--no-ext-diff', '--name-only', base, '--', rel)):
        raise ValueError('publication policy changed')


def pair(root, incumbent, candidate, name, overlay=None):
    baseline = resolve(root, incumbent, name)
    proposed = resolve(root, candidate, name, overlay)
    if proposed['authority'] != baseline['authority']:
        raise ValueError('replay judges only the body, description and skills; tools and calls stay as committed')
    return dict(incumbent=baseline, candidate=proposed)


def replay_case(root, revision, name, case_id):
    """Only the incumbent's committed case supplies the question and evaluator."""
    cases, _ = replay_cases(root, revision, name, case_id)
    return cases[0]


def replay_cases(root, revision, name, selection):
    """The incumbent's committed cases: one by id, or every case for `all`, and K runs per case (cases.json `k`,
    1 to 5, default 1). Only the incumbent's revision supplies questions and evaluators."""
    if not AGENT.fullmatch(name) or not OID.fullmatch(revision) or not NAME.fullmatch(selection):
        raise ValueError('invalid replay input')
    if git(root, 'cat-file', '-t', revision).strip() != b'commit':
        raise ValueError('expected a full commit id')
    raw = blob(root, revision, data_path(name, 'cases.json'), optional=True)
    if raw is None:
        raise ValueError('no committed cases')
    data = json.loads(raw, object_pairs_hook=unique)
    if (not isinstance(data, dict) or not isinstance(data.get('cases'), list) or set(data) - CASE_KEYS
            or not isinstance(data.get('about', ''), str)):
        raise ValueError('invalid evaluation set: expected {"cases": [...]} with only "k" and "about" beside it')
    k = data.get('k', 1)
    if type(k) is not int or not 1 <= k <= 5:
        raise ValueError('k must be an integer from 1 to 5')
    cases = [item for item in data['cases'] if isinstance(item, dict)]
    ids = [item.get('id') for item in cases]
    if len(cases) != len(data['cases']) or len(set(ids)) != len(ids) or not cases or 'all' in ids:
        raise ValueError('invalid evaluation set')
    matches = cases if selection == 'all' else [item for item in cases if item.get('id') == selection]
    if not matches:
        raise ValueError('missing or ambiguous evaluation case')
    return matches, k


if __name__ == '__main__':
    try:
        if len(sys.argv) == 1:
            request = json.load(sys.stdin)
            result = pair(Path.cwd(), request['incumbent'], request['candidate'], request['name'])
            if 'caseId' in request:
                result['cases'], result['k'] = replay_cases(Path.cwd(), request['incumbent'], request['name'], request['caseId'])
                held = importlib.util.spec_from_file_location('foundry_dsh_heldout', Path(__file__).with_name('dsh_heldout.py'))
                heldout = importlib.util.module_from_spec(held)
                held.loader.exec_module(heldout)
                # Only questions leave this process; hashes stay with the grader, which reloads them itself.
                result['hidden'] = [heldout.public(c) for c in heldout.load(Path.cwd(), request['incumbent'], request['name'])]
            print(json.dumps(result))
        else:
            sys.exit('usage: dsh_roles.py < request.json')
    except (ValueError, TypeError, KeyError, OSError, subprocess.SubprocessError) as error:
        sys.exit('Role inputs could not be verified.')
