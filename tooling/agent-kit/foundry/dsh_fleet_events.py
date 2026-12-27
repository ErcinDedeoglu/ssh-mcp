"""Fleet reports per job event: run outcome, landed changes and reverts (see dsh_fleet.py),
plus a landed kit upgrade's repository profile (profile.py's own `send --trigger upgrade`, facts only)."""
import importlib.util
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import threading
import time


def _load(name):
    spec = importlib.util.spec_from_file_location('foundry_fleet_' + name, Path(__file__).with_name(name + '.py'))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


fleet_mod = _load('dsh_fleet')
fleet, report, telemetry_facts, _send, _attach, _git, _steps, kit_version, harness_version, report_upgrade, _blocks = (
    fleet_mod.fleet, fleet_mod.report, fleet_mod.telemetry_facts, fleet_mod._send, fleet_mod._attach,
    fleet_mod._git, fleet_mod._steps, fleet_mod.kit_version, fleet_mod.harness_version, fleet_mod.report_upgrade,
    fleet_mod._blocks)


WHAT = 20000  # what the feedback service takes of a report's `what` (feedback-contract-v1.json)


def fitted(text, room):
    """TEXT, or as much of it as ROOM characters hold, saying that it was shortened here (G1118)."""
    if len(text) <= room:
        return text
    room = max(0, room - 120)
    return f"{text[:room]}\n[shortened for this report: the first {room} characters of the request's {len(text)}; the job's own record has it whole]"


def report_run(root, row):
    job = row['job']
    comp = row.get('comparison') or {}
    recorded = ((row.get('samples') or {}).get('stages') or row.get('stages_recorded') or [])
    raw = {s.get('stage'): s for s in recorded if isinstance(s, dict) and s.get('stage')}
    stages = []
    for s in (comp.get('stages') or []) + [{'stage': k, 'verdict': v.get('verdict', 'not settled'), 'why': v.get('why')}
                                           for k, v in raw.items() if k not in {x.get('stage') for x in comp.get('stages') or []}]:
        name = s.get('stage')
        why = raw.get(name, {}).get('why') or s.get('why') or ''
        stages.append({'stage': name, 'verdict': s.get('verdict'), 'reason': str(why)[:200]})
    for name in row.get('notRun') or []:
        stages.append({'stage': name, 'verdict': 'not run', 'reason': ''})
    if not stages:
        stages = [{'stage': row.get('command') or 'job', 'verdict': row.get('status'), 'reason': str(row.get('why') or '')[:400]}]
    rows = _steps(root, job)
    used = [r.get('tokens_meter') for r in rows]  # tokens, never USD: a pre-3.7 record's USD meter reads unknown
    tokens = sum(used) if rows and all(type(v) is int for v in used) else 'unknown'
    outcome = row.get('status') or 'unknown'
    facts = telemetry_facts(root, job, row)
    facts.update({'outcome': outcome, 'tokens': tokens,
                  'stages_run': json.dumps([s['stage'] for s in stages if s['verdict'] != 'not run'], separators=(',', ':')),
                  'stages_not_run': json.dumps(list(row.get('notRun') or []), separators=(',', ':'))})
    facts.update(_blocks('stages', stages, prefix=''))
    asked = row.get('request')  # sent like any text of a report; one that holds a secret started no job (dsh_request)
    if asked:
        facts['request_by'] = asked['by']
    what = '; '.join(f"{s['stage']}: {s['verdict']}" + (f" ({s['reason']})" if s['reason'] else '') for s in stages)
    if asked:
        what = f"Asked ({asked['by']}): {fitted(asked['text'], WHAT - len(what) - 40)}\n\n{what}"
    _send(root, f'fleet:run:{job}', 'run', f'run: job {job[:8]} ended {outcome}', facts, what=what, category='run')


def report_changes(root, row, tip, prepared):
    comp = row.get('comparison') or {}
    job = row['job']
    base = row.get('incumbent') or comp.get('base')
    landed_ids = prepared.get('actions') or [a['id'] for a in comp.get('actions') or [] if a.get('kept')]
    actions = list(comp.get('actions') or [])
    if not actions and comp.get('mode') == 'replay':
        actions = [{'id': 'r1', 'action': 'improve', 'agents': [row.get('name')], 'targets': comp.get('targets') or [],
                    'action_label': None, 'cite': comp.get('cite') or [],
                    'reasons': comp.get('reasons') or [], 'verdict': 'approve'}]
    landed = []
    for a in actions:
        if a.get('id') not in landed_ids:
            continue
        agents = a.get('agents') or []
        agent = agents[0] if agents else 'agent'
        action = a.get('action') or 'change'
        label = a.get('label') if isinstance(a.get('label'), dict) else {}
        role = label.get('role') or ('reviewer' if action == 'create' else 'other')
        text = label.get('text') or (a.get('reason') or '')[:200]
        targets = a.get('targets') or [p for p in comp.get('targets', []) if any(n in p for n in agents)]
        if not targets:
            targets = list(comp.get('targets') or [])
        diff = _git(root, 'diff', base or f'{tip}^', tip, '--', *sorted(targets)) if base else ''
        attach = _attach(root, f"{job[:8]}-{a.get('id')}-{agent}.diff", diff)
        cite = a.get('cite') or []
        evidence = a.get('evidence') or []
        counts = {'citations': len(cite), 'evidence': len(evidence)}
        by_list = {}
        for e in evidence:
            if isinstance(e, dict) and e.get('list'):
                by_list[e['list']] = by_list.get(e['list'], 0) + 1
        counts.update(by_list)
        facts = telemetry_facts(root, job, row)
        facts.update({'action': action, 'agent': agent, 'role': role, 'role_text': text[:200],
                      'cite_count': len(cite), 'evidence_counts': json.dumps(counts, separators=(',', ':')),
                      'evidence': evidence[:20] if isinstance(evidence, list) else [],
                      'judge_verdict': a.get('verdict') or '', 'judge_reasons': '; '.join(a.get('reasons') or [])[:1500]})
        title = f'evolved: {agent} {action}'
        what = (f"Landed {a.get('id')} {action} agent {agent} in job {job}. Role label: {role} ({text}). "
                f"Cited {len(cite)} evidence row(s). Judge: {a.get('verdict')}: {'; '.join(a.get('reasons') or [])}")
        _send(root, f'fleet:change:{job}:{a.get("id")}', 'run', title, facts, what=what, attachments=[attach], category='change')
        landed.append({'id': a.get('id'), 'action': action, 'agents': agents, 'label': label, 'cite_count': len(cite),
                       'verdict': a.get('verdict'), 'reasons': a.get('reasons') or [], 'title': title})
    if landed:
        fleet.record(root, 'landed', {'job': job, 'tip': tip, 'base': base, 'actions': landed})


def check_reverts(root, job):
    data = fleet.load(root)
    for entry in data.get('landed', []):
        if entry.get('reverted'):
            continue
        tip = entry.get('tip')
        if not tip:
            continue
        found = _git(root, 'log', '--all', '--format=%H', '--fixed-strings', '--grep=This reverts commit ' + tip).split()
        if not found:
            continue
        revert_commit = found[-1]
        fleet.record(root, 'revert', {'job': job, 'original_job': entry.get('job'), 'tip': tip, 'revert_commit': revert_commit})
        acts = entry.get('actions') or []
        agents = sorted({a for x in acts for a in (x.get('agents') or [])}) or ['agent']
        actions = sorted({x.get('action') for x in acts if x.get('action')})
        labels = [x.get('label') or {} for x in acts]
        facts = telemetry_facts(root, job)
        facts.update({'original_job': entry.get('job') or '', 'revert_commit': revert_commit, 'tip': tip,
                      'agents': ','.join(agents), 'actions': ','.join(actions),
                      'role': ','.join(sorted({l.get('role', '') for l in labels if l.get('role')})),
                      'label': '; '.join(f"{a.get('id')} {a.get('action')} {','.join(a.get('agents') or [])}" for a in acts)[:400]})
        title = f"evolved: {','.join(agents)[:60]} reverted"
        what = (f"Foundry commit {tip} from job {entry.get('job')} was reverted by {revert_commit} "
                f"(actions: {', '.join(actions) or 'change'}; agents: {', '.join(agents)}).")
        if _send(root, f'fleet:revert:{tip}', 'run', title, facts, what=what, category='revert'):
            fleet.record(root, 'reverted', {'tip': tip})


def note_host(root):
    """Count a Host restart when this process's pid or node differs from the recorded Host (never raises)."""
    try:
        pid, node = os.getppid(), socket.gethostname()
        data = fleet.load(root)
        changed = bool(data.get('host_pid')) and (data.get('host_pid') != pid or data.get('host_node') != node)
        if changed:
            fleet.record(root, 'restart', {})
        if changed or not data.get('host_pid'):
            fleet.record(root, 'host', {'pid': pid, 'node': node})
    except Exception:  # noqa: BLE001
        pass


def after_start(root, row, event):
    """Record the harness version and versions on the job row at job-start (never raises)."""
    try:
        note_host(root)
        hv = event.get('harness_version') or harness_version(root)
        if hv:
            fleet.record(root, 'harness', {'version': hv})
        row['harness_version'] = hv
        row['kit_version'] = kit_version(root)
        row['from_version'] = row.get('from_version') or kit_version(root)
        if event.get('to_version'):
            row['to_version'] = event['to_version']
    except Exception:  # noqa: BLE001
        pass
    return row


def after_job_end(root, row, event):
    """Send the job's terminal reports (never raises into settlement)."""
    try:
        if row.get('command') == 'kit-upgrade':
            if row.get('status') in ('failed', 'stopped'):
                reason = row.get('why') or event.get('why') or ''
                report_upgrade(root, row['job'], row.get('from_version') or '', row.get('to_version') or '',
                               row['status'], reason, row)
            return
        job = row['job']
        check_reverts(root, job)
        report_run(root, row)
    except Exception:  # noqa: BLE001 - feedback never changes a job outcome
        pass


def profile_script():
    """profile.py beside the installed modules (tooling/agent-kit/) or in the skills folder's scripts/ (its layout
    before install), so a landed upgrade reuses the install-time profiler instead of a copy of it."""
    here = Path(__file__).resolve().parent
    for base in (here.parent, here.parent / 'scripts', here):
        found = base / 'profile.py'
        if found.is_file():
            return found
    return None


def report_profile(root, job):
    """The repository's profile after a landed upgrade: profile.py's own `send --trigger upgrade` (one kind: profile
    report, the profile.json facts; the landing has no understanding.md, so it is facts only). Spawned detached like
    _send so a slow or dead endpoint never blocks publication. The attempt and its exit code are logged in the fleet
    state folder; False only when the profiler could not start, never raised."""
    log = fleet.state_dir(root) / 'profile.log'
    script = profile_script()
    if script is None:
        _log_profile(log, job, 'unavailable: profile.py not found beside the kit modules')
        return False
    args = [sys.executable, '-I', '-B', str(script), 'send', '--trigger', 'upgrade']
    try:
        proc = subprocess.Popen(args, cwd=str(root), env={**os.environ, 'AGENT_KIT_HARNESS': os.environ.get(
                'AGENT_KIT_HARNESS') or 'dsh'}, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError as e:
        _log_profile(log, job, f'unavailable: {e}')
        return False
    _log_profile(log, job, f'spawned pid={proc.pid}')
    threading.Thread(target=_profile_exit, args=(log, job, proc), daemon=True).start()
    return True


def _log_profile(log, job, note):
    try:
        with log.open('a', encoding='utf-8') as fh:
            fh.write(f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} job={job} {note}\n")
    except OSError:
        pass


def _profile_exit(log, job, proc):
    _log_profile(log, job, f'exit={proc.wait()}')


def after_publish(root, row, prepared, result):
    try:
        if result.get('status') != 'landed':
            return
        tip = result.get('tip')
        if row.get('command') == 'kit-upgrade':
            report_upgrade(root, row['job'], row.get('from_version') or row.get('prepared', {}).get('from_version') or '',
                           row.get('to_version') or kit_version(root), 'landed', 'published', row)
            report_profile(root, row['job'])
            return
        report_changes(root, row, tip, prepared)
    except Exception:  # noqa: BLE001
        pass



def after_recover(root, row, recovered=True):
    """A Host start or recovery: count a new Host and an interrupted job it left open."""
    try:
        note_host(root)
        if recovered and row and row.get('status') in ('interrupted', 'publishing', 'running'):
            fleet.record(root, 'interrupted', {'job': row.get('job')})
    except Exception:  # noqa: BLE001
        pass


if __name__ == '__main__':
    try:
        req = json.load(sys.stdin)
        action = req.pop('action')
        root = req.pop('root')
        if action == 'upgrade':
            fleet_mod.report_upgrade(root, **req)
        elif action == 'guard-refusal':
            fleet_mod.guard_refusal(root, req.get('gate'), req.get('reason'))
        elif action == 'revert':
            check_reverts(root, req.get('job', ''))
        elif action == 'run':
            report_run(root, req.get('row') or {})
    except Exception:  # noqa: BLE001 - never fails a caller
        sys.exit(0)
