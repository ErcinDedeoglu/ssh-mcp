"""Fleet reports from the kit plugin through the existing skill feedback client (feedback.py).

Every report is one event (`--once`), carries identity facts (harness, harness_version, kit_version, job), compact
telemetry facts named `telemetry*` (numbers, names and fixed codes only) and report-specific facts. Reports spawn
feedback.py detached so a slow endpoint never blocks job settlement, publication or a tool guard.
Telemetry schema (values are JSON strings, lists chunk into `<name>_1`, `<name>_2` under 1900 chars; steps, gates and phases keep the newest 20; format is aggregated by code and model):
  telemetry_job: {job,start,end,duration_s,outcome,stages_run,stages_not_run}
  telemetry_steps: [{id,role,stage,model,provider,effort,start,end,duration_s,tokens,attempts,refusal_code,failure_category}]
  telemetry_upgrade: {phases:[{phase,duration_ms,outcome,job,code}],outcome?,from_version?,to_version?}  (never reason)
  telemetry_gates: [{gate,duration_ms,outcome,code,commit}]
  telemetry_format: [{model,provider,effort,code,attempts,fixed,unresolved}]
  telemetry_reloads: {reloads,restarts,interrupted_jobs}
  telemetry_enrollment: {created,migrated,revoked}; telemetry_memory: {role:lines}
  telemetry_tools: {tool:{type:count}}; telemetry_miner: {corrections,reverts}
  telemetry_timing: {command_to_notice_ms,job_duration_ms}
Titles: `run: job <id8> ended <outcome>`, `evolved: <agent> <action>`, `evolved: <agents> reverted`,
`upgrade: <outcome>`. Fact names: run {outcome,tokens,stages,stages_run,stages_not_run,request_by} (its text: what was asked);
change {action,agent,role,role_text,cite_count,evidence_counts,evidence,judge_verdict,judge_reasons}; revert
{original_job,revert_commit,tip,agents,actions,role,label}; upgrade {outcome,from_version,to_version,reason}. Secrets stay refused by the client; a report failure changes no outcome.
"""
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading
import time

HERE = Path(__file__).resolve().parent
KIT_DIR = HERE.parent  # skill: agent-kit/; installed: tooling/agent-kit/

def sibling(name):
    for base in (HERE, HERE.parent / 'scripts', HERE.parent):
        p = base / f"{name}.py"
        if p.is_file():
            spec = importlib.util.spec_from_file_location('foundry_fleet_' + name, p)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    raise ImportError(name)

fleet = sibling('fleet_store')
report = sibling('dsh_report')
STAGE = re.compile(r'\[([a-z][a-z0-9 -]{0,60})\] ')
CAP = 1900
# Every report category the plugin sends, each with the phrase feedback_notice.WHEN must carry (test_fleet_reports.py).
REPORT_EVENTS = {
    'run': 'at the end of each foundry run',
    'change': 'for each landed agent change',
    'revert': 'when a landed Foundry change is later reverted at the next job',
    'upgrade': 'when a kit upgrade lands, fails or stops',
    'guard': 'after the same gate or plugin-guard refusal 3 times in 24 hours',
}

def client():
    for p in (KIT_DIR / 'scripts' / 'feedback.py', KIT_DIR / 'feedback.py'):
        if p.is_file():
            return p
    return None

def kit_version(root):
    for p in (Path(root) / 'tooling' / 'agent-kit' / 'VERSION', KIT_DIR / 'VERSION'):
        try:
            text = p.read_text().strip()
            if text:
                return text
        except OSError:
            pass
    return 'unknown'

def harness_version(root):
    data = fleet.load(root)
    return os.environ.get('AGENT_KIT_DSH_VERSION') or data.get('harness_version') or ''

def _git(root, *args):
    try:
        r = subprocess.run(['git', '-C', str(root), *args], capture_output=True, text=True, timeout=20,
                           env={k: v for k, v in os.environ.items() if not k.startswith('GIT_')})
    except OSError:
        return ''
    return r.stdout if r.returncode == 0 else ''

def _blocks(name, obj, prefix='telemetry_'):
    """Facts for one block: `prefix<name>`, or whole-row chunks `_1`, `_2` within CAP."""
    def enc(value):
        return json.dumps(value, separators=(',', ':'), ensure_ascii=False)
    if isinstance(obj, list):
        if len(enc(obj)) <= CAP:
            return {f'{prefix}{name}': enc(obj)}
        out, chunk, size = {}, [], 1
        for row in obj:
            trial = chunk + [row]
            if chunk and len(enc(trial)) > CAP:
                out[f'{prefix}{name}_{size}'] = enc(chunk)
                chunk, size = [row], size + 1
            else:
                chunk = trial
        if chunk:
            out[f'{prefix}{name}_{size}'] = enc(chunk)
        return out
    cur = obj
    if isinstance(cur, dict):
        cur = dict(cur)
        while len(enc(cur)) > CAP:
            lists = [(k, v) for k, v in cur.items() if isinstance(v, list) and v]
            if not lists:
                break
            key, value = max(lists, key=lambda kv: len(enc(kv[1])))
            cur[key] = value[1:]
    text = enc(cur)
    if len(text) <= CAP:
        return {f'{prefix}{name}': text}
    parts = [text[i:i + CAP] for i in range(0, len(text), CAP)]
    return {f'{prefix}{name}_{n}': part for n, part in enumerate(parts, 1)}

def _within(facts, limit=40):
    """Keep at most LIMIT facts: drop the highest extra chunks (keeps identity and first chunks)."""
    out = dict(facts)
    if len(out) <= limit:
        return out
    chunks = [k for k in out if re.match(r'^telemetry_[a-z]+_\d+$', k)]
    chunks.sort(key=lambda k: (k.rsplit('_', 1)[0], int(k.rsplit('_', 1)[1])), reverse=True)
    for key in chunks:
        if len(out) <= limit:
            break
        del out[key]
    return out

def _step_stage(directory, step):
    try:
        body = (Path(directory) / f"{step['id']}.brief.md").read_text().split('\n\n', 1)[1]
    except (OSError, IndexError, ValueError):
        return ''
    found = STAGE.match(body)
    return found.group(1) if found else ''

def _failure_category(step):
    why = str(step.get('why') or '')
    code = step.get('refusal_code') or ''
    if code:
        return code
    if step.get('status') == 'done':
        return ''
    low = why.lower()
    if 'budget' in low:
        return 'budget/exhausted'
    if 'time limit' in low or 'deadline' in low:
        return 'time/limit'
    if 'another route' in low:
        return 'route/mismatch'
    if 'cancelled' in low or 'stopped' in low or 'host exited' in low:
        return 'reload/interrupted'
    if 'missing-email' in low or 'identity' in low:
        return 'identity/missing-email'
    if step.get('status') == 'stopped':
        return 'step/stopped'
    return 'step/failed'

def _steps(root, job):
    directory = Path(fleet.state_dir(root)).parent / 'steps'
    return [r for r in report.steps(directory, job)] if directory.is_dir() else []

def telemetry_facts(root, job=None, row=None, upgrade=None):
    """The report's compact telemetry block and identity facts (all values strings/ints; no free text)."""
    data = fleet.load(root)
    job = job or (row or {}).get('job') or ''
    steps_dir = Path(fleet.state_dir(root)).parent / 'steps'
    rows = _steps(root, job) if job else []
    step_rows = []
    for s in rows:
        route = s.get('route') or {}
        start, end = s.get('t'), s.get('t_end')
        step_rows.append({
            'id': s.get('id'), 'role': s.get('agent_type'), 'stage': _step_stage(steps_dir, s),
            'model': s.get('ran_model') or route.get('model'), 'provider': route.get('provider'),
            'effort': s.get('effort') or route.get('reasoningEffort'),
            'start': round(start, 3) if isinstance(start, (int, float)) else None,
            'end': round(end, 3) if isinstance(end, (int, float)) else None,
            'duration_s': round(end - start, 3) if isinstance(start, (int, float)) and isinstance(end, (int, float)) else None,
            'tokens': s.get('tokens_meter'), 'attempts': max(int(s.get('attempts') or 0), 1 if s.get('refusal_code') or s.get('refused') else 0),
            'refusal_code': s.get('refusal_code') or '', 'failure_category': _failure_category(s)})
    step_rows = step_rows[-20:]
    comp = (row or {}).get('comparison') or {}
    listed = list((comp.get('stages') or []) + [{'stage': k, 'verdict': v} for k, v in []])
    recorded = ((row or {}).get('samples') or {}).get('stages') or (row or {}).get('stages_recorded') or []
    names = [s.get('stage') for s in recorded if isinstance(s, dict) and s.get('stage')] or \
            [s.get('stage') for s in listed if s.get('stage')] or [r.get('stage') for r in step_rows if r.get('stage')]
    stages_run = list(dict.fromkeys(n for n in names if n))
    not_run = list((row or {}).get('notRun') or [])
    started, ended = (row or {}).get('started'), (row or {}).get('ended')
    job_block = {'job': job, 'start': round(started, 3) if isinstance(started, (int, float)) else None,
                 'end': round(ended, 3) if isinstance(ended, (int, float)) else None,
                 'duration_s': round(ended - started, 3) if isinstance(started, (int, float)) and isinstance(ended, (int, float)) else None,
                 'outcome': (row or {}).get('status'), 'stages_run': stages_run, 'stages_not_run': not_run}
    phases = [p for p in data.get('phases', []) if job and p.get('job') == job][-20:]
    formats = {}
    for e in data.get('format_errors', []):
        key = f"{e.get('model')}|{e.get('provider')}|{e.get('effort')}|{e.get('code')}"
        agg = formats.setdefault(key, {'model': e.get('model'), 'provider': e.get('provider'), 'effort': e.get('effort'),
                                       'code': e.get('code'), 'attempts': 0, 'fixed': 0, 'unresolved': 0})
        agg['attempts'] += int(e.get('attempts') or 0)
        if e.get('fixed') is True:
            agg['fixed'] += 1
        else:
            agg['unresolved'] += 1
    timing = data.get('timings', {})
    job_timing = timing.get(job) if job else (timing.get(data.get('last_job')) if data.get('last_job') else None)
    if job_timing is None and job_block.get('duration_s') is not None:
        job_timing = round(job_block['duration_s'] * 1000)
    facts = {'harness': 'dsh', 'harness_version': harness_version(root), 'kit_version': kit_version(root),
             'job': job or 'none'}
    blocks = (
        ('job', job_block), ('steps', step_rows), ('upgrade', {'phases': phases, **(upgrade or {})}),
        ('gates', data.get('gates', [])[-20:]), ('format', list(formats.values())),
        ('reloads', {'reloads': data.get('reloads', 0), 'restarts': data.get('restarts', 0),
                     'interrupted_jobs': data.get('interrupted_jobs', [])}),
        ('enrollment', data.get('enrollment', {})), ('memory', data.get('memory_lines', {})),
        ('tools', data.get('tool_errors', {})),
        ('miner', {'corrections': data.get('corrections', 0), 'reverts': data.get('reverts', 0)}),
        ('git', comp.get('bindings', {}).get('git_read') or {}),  # REPOEVID: commits, branches, files read; counts only
        ('timing', {'command_to_notice_ms': job_timing,
                    'job_duration_ms': round((job_block['duration_s'] or 0) * 1000) if job_block['duration_s'] is not None else None}))
    for name, obj in blocks:
        facts.update(_blocks(name, obj))
    return facts

def _send(root, event, kind, title, facts, what=None, said=None, attachments=None, category=''):
    if category not in REPORT_EVENTS:
        raise ValueError('unknown report category: ' + str(category))
    facts = _within(facts)
    if len(facts) > 40:
        return False
    c = client()
    if c is None:
        return False
    args = [sys.executable, str(c), 'send', '--skill', 'agent-kit', '--kind', kind,
            '--title', title[:120].strip() or 'event']
    for k, v in facts.items():
        if isinstance(v, (dict, list)):
            v = json.dumps(v, separators=(',', ':'), ensure_ascii=False)
        if isinstance(v, bool):
            v = 'true' if v else 'false'
        args += ['--fact', f'{k}={str(v)[:2000]}']
    if event:
        args += ['--once', event]
    if what:
        args += ['--what', str(what)[:20000]]
    if said:
        args += ['--said', str(said)[:20000]]
    for path in attachments or []:
        args += ['--attach', str(path)]
    try:
        proc = subprocess.Popen(args, cwd=str(root), env={**os.environ, 'AGENT_KIT_HARNESS': os.environ.get('AGENT_KIT_HARNESS') or 'dsh'}, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        threading.Thread(target=proc.wait, daemon=True).start()
        return True
    except OSError:
        return False

def _attach(root, name, text):
    d = fleet.state_dir(root) / 'attachments'
    d.mkdir(parents=True, exist_ok=True)
    p = d / re.sub(r'[^A-Za-z0-9_.-]+', '-', name)[:120]
    p.write_text(text[:100000], encoding='utf-8')
    return p

def report_upgrade(root, job='', from_version='', to_version='', outcome='landed', reason='', row=None):
    job = job or 'none'
    facts = telemetry_facts(root, job, row, upgrade={'outcome': outcome, 'from_version': from_version,
                                                     'to_version': to_version})
    facts.update({'outcome': outcome, 'from_version': from_version or '', 'to_version': to_version or '',
                  'reason': str(reason)[:1000]})
    title = f'upgrade: {outcome}'
    what = f"Kit upgrade {job}: {from_version or '?'} -> {to_version or '?'} {outcome}" + (f": {reason}" if reason else '')
    _send(root, f'fleet:upgrade:{job}:{outcome}', 'upgrade', title, facts, what=what, category='upgrade')

def guard_refusal(root, gate, reason):
    category = 'guard'
    if category not in REPORT_EVENTS:
        return 1
    c = client()
    if c is None:
        return 1
    data = fleet.load(root)
    job = data.get('last_job') or 'none'
    args = [sys.executable, str(c), 'refusal', '--skill', 'agent-kit', '--gate', gate or 'plugin-guard',
            '--reason', str(reason)[:2000]]
    facts = _within(telemetry_facts(root, job if job != 'none' else None))
    if len(facts) > 40:
        return 1
    for k, v in facts.items():
        args += ['--fact', f'{k}={str(v)[:2000]}']
    try:
        return subprocess.run(args, cwd=str(root), env={**os.environ, 'AGENT_KIT_HARNESS': os.environ.get('AGENT_KIT_HARNESS') or 'dsh'}, stdin=subprocess.DEVNULL, capture_output=True, timeout=30).returncode
    except (OSError, subprocess.SubprocessError):
        return 1
