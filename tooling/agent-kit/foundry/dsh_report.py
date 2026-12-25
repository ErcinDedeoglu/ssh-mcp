"""DSH Foundry reports read from local records only (G563): history, a run report with per-step tokens, an
explanation of a landed commit and a diagnosis of a failed run.

Every answer is rebuilt from `agent-kit/dsh-jobs/` and `agent-kit/steps/` in the Git common directory. Nothing here
calls a model, changes a record or reads outside the clone. Tokens are a step's metered input (cache reads and writes
included) plus output, or `unknown` when any step of the job was not metered: an unknown never becomes zero. A record
from before 3.7 carries a USD `meter` instead; it is shown as `legacy USD`, never mixed into a token total.
"""
import importlib.util
import json
from pathlib import Path
import re

OID = re.compile(r'(?:[0-9a-f]{40}|[0-9a-f]{64})')


def sibling(name):
    spec = importlib.util.spec_from_file_location('foundry_' + name, Path(__file__).with_name(name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def steps(directory, job):
    """The job's step records, in start order."""
    rows = []
    for path in Path(directory).glob('s-*.json'):
        if path.is_symlink():
            continue
        try:
            row = json.loads(path.read_bytes())
        except (OSError, ValueError):
            continue
        if isinstance(row, dict) and row.get('job') == job:
            rows.append(row)
    return sorted(rows, key=lambda r: (r.get('t') or 0, r['id']))  # `t` is stamped when a step is issued


def find(folder, job):
    for row in sibling('dsh_archive').jobs(folder):
        if row['job'] == job:
            return row
    raise ValueError('no such job')


def _total(values, kind):
    if not values or any(type(v) not in kind for v in values):
        return None
    return sum(values) if kind == (int,) else round(sum(values), 6)


def spend(rows):
    """{'tokens': total or None when any step was not metered, 'legacy_usd': the USD total of pre-3.7 records only}."""
    return {'tokens': _total([r.get('tokens_meter') for r in rows], (int,)),
            'legacy_usd': _total([r.get('meter') for r in rows], (int, float)) if all('tokens_meter' not in r for r in rows) else None}


def roster(row, brief=False):
    """A full job's changes, each with its verdict, the gate's result and whether it landed; {} for other jobs. BRIEF:
    only each change's kind and agents."""
    comparison = row.get('comparison') or {}
    if comparison.get('mode') not in ('roster', 'full'):
        return {}
    landed = set(row.get('landedActions') or [])
    rows = [dict(a, landed=a['id'] in landed) for a in comparison.get('actions') or []]
    keys = ('id', 'action', 'agents', 'landed') if brief else ()
    return {'roster': {'actions': [{k: a.get(k) for k in keys} for a in rows] if brief else rows}}


def history(folder, limit=20):
    out = []
    for row in reversed(sibling('dsh_archive').jobs(folder)):
        out.append({'job': row['job'], 'command': row.get('command'), 'name': row.get('name'), 'status': row.get('status'),
                    'mode': (row.get('comparison') or {}).get('mode'), 'base': row.get('incumbent'),
                    'tip': (row.get('publication') or {}).get('tip'), **roster(row, True)})
        if len(out) >= limit:
            break
    return out


STAGE = re.compile(r'\[([a-z][a-z0-9 -]{0,60})\] ')


def stage_of(directory, rows):
    """{step id: stage}: a full job's step opens its brief with `[stage] ` (full.js); a child inherits its parent's."""
    out = {}
    for r in rows:
        try:
            body = (Path(directory) / f"{r['id']}.brief.md").read_text().split('\n\n', 1)[1]
        except (OSError, IndexError, ValueError):
            body = ''
        found = STAGE.match(body)
        out[r['id']] = found.group(1) if found else out.get(r.get('parent'))
    return out


def stages(row, rows, staged):
    """Each stage of a full job: its verdict (the recorded comparison) and its metered tokens; [] for other jobs."""
    listed = list((row.get('comparison') or {}).get('stages') or [])
    names = [s['stage'] for s in listed] + [n for n in dict.fromkeys(staged.values()) if n and n not in
                                            [s['stage'] for s in listed]]
    out = []
    for name in names:
        verdict = next((s['verdict'] for s in listed if s['stage'] == name), 'not settled')
        own = [r for r in rows if staged.get(r['id']) == name]
        out.append({'stage': name, 'verdict': verdict, **spend(own), 'steps': len(own)})
    return out


def git(comparison):
    """REPOEVID: the git evidence a full job read ({commits, branches, files}) and the commits its kept actions cite
    ([{commit, path?}]); hashes, paths and counts only, never diff, file or message text. None before 3.10.0."""
    read = (comparison.get('bindings') or {}).get('git_read')
    cited = [c for a in comparison.get('actions') or [] for c in a.get('cite') or [] if 'commit' in c]
    return dict(read, cited=cited) if read else None


def report(folder, directory, job):
    row = find(folder, job)
    rows = steps(directory, job)
    comparison = row.get('comparison') or {}
    staged = stage_of(directory, rows)
    return {'job': job, 'status': row['status'], 'mode': comparison.get('mode'), 'outcome': comparison.get('outcome'),
            'reasons': comparison.get('reasons', []), 'rows': comparison.get('rows', {}), 'tests': comparison.get('tests'),
            'paths': comparison.get('targets', []), **spend(rows), **roster(row),
            'stages': stages(row, rows, staged), 'why': row.get('why'), 'git': git(comparison),
            'request': row.get('request'), 'answer': row.get('answer'),
            'steps': [{'id': r['id'], 'role': r.get('agent_type'), 'status': r.get('status'), 'parent': r.get('parent'),
                       **spend([r]), 'why': r.get('why'), 'stage': staged.get(r['id'])} for r in rows]}


def explain(folder, commit):
    """The job that landed COMMIT, with its comparison summary, or a refusal when no Foundry job did."""
    if not OID.fullmatch(commit):
        raise ValueError('expected a full commit id')
    for row in sibling('dsh_archive').jobs(folder):
        tips = {e.get('tip') for e in row.get('landed') or []} | {(row.get('publication') or {}).get('tip')}
        if commit in tips:
            comparison = row.get('comparison') or {}
            return {'job': row['job'], 'name': row.get('name'), 'base': row.get('incumbent'), 'mode': comparison.get('mode'),
                    'paths': comparison.get('targets', []), 'reasons': comparison.get('reasons', []),
                    'request': row.get('request'), **roster(row)}
    raise ValueError('no Foundry job landed this commit')


def diagnose(folder, directory, job):
    """For a failed, stopped or interrupted job: the first step that did not finish, its role and recorded reason."""
    row = find(folder, job)
    rows = steps(directory, job)
    bad = [r for r in rows if r.get('status') != 'done']
    # The cause is the earliest unfinished step with no unfinished child: a supervisor fails because its child did.
    parents = {r.get('parent') for r in bad}
    leaves = [r for r in bad if r['id'] not in parents]
    first = leaves[0] if leaves else (bad[0] if bad else None)
    if row['status'] in ('keep', 'reject', 'inconclusive', 'landed', 'prepared'):
        hint = 'the job finished; read its report'
    elif row.get('why') and not first:  # the job stopped before or between steps; the Host recorded why (G647)
        hint = row['why'].rstrip('.')
    elif first:
        hint = f"step {first['id']} ({first.get('agent_type')}) ended {first.get('status')}: {first.get('why') or 'no reason recorded'}"
    else:
        hint = 'every step finished; the job record failed verification (a changed record, gate refusal or settlement error)'
    return {'job': job, 'status': row['status'], 'failed_step': first and first['id'],
            'role': first and first.get('agent_type'), 'why': first and first.get('why'), 'hint': hint,
            # Why the job's tokens are unknown: the failing step's note, else the first unfinished step's (its supervisor).
            'tokens_note': next((r['budget_note'] for r in [first or {}] + bad if r.get('budget_note')), None),
            'steps': len(rows), 'unfinished': len(bad)}


def query(folder, directory, event):
    kind = event['report']
    if kind == 'history':
        return {'jobs': history(folder)}
    if kind == 'explain':
        return explain(folder, event['commit'])
    job = event['job']
    if not re.fullmatch(r'[a-f0-9]{32}', job):
        raise ValueError('invalid job id')
    if kind == 'report':
        return report(folder, directory, job)
    if kind == 'diagnose':
        return diagnose(folder, directory, job)
    raise ValueError('unknown report')
