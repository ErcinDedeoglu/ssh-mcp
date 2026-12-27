"""Host-only step events: dispatch facts and receipts come from the Host, never model input."""
import fcntl
from contextlib import contextmanager
import hashlib
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import secrets
import socket
import sys
import time
sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]
ns = kit.load('nested_steps')
record = kit.load('nested_record')

def foundry(name):
    """Foundry's module NAME, from an installed kit's foundry/ or the skills folder; None when it is in neither."""
    if (p := Path(__file__).resolve().parent / 'foundry' / f'{name}.py').is_file():
        mod = importlib.util.module_from_spec(spec := importlib.util.spec_from_file_location('foundry_' + name, p))
        spec.loader.exec_module(mod)
        return mod
    try:
        return kit.load(name)
    except ImportError as error:
        if error.name != name: raise  # it is there: an import inside it failed

def number(value):
    """A token count or budget: a whole number, at least 0 (never a bool, a float or a USD amount)."""
    if type(value) is not int or value < 0:
        raise ValueError('invalid token count or budget')
    return value

def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()

def anchor(row):
    return digest(json.dumps(row, sort_keys=True, separators=(',', ':'), allow_nan=False))

@contextmanager
def locked(root):
    d = ns.store(root)
    with (d / 'activations.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        yield d

def issue(root, *args, **kwargs):
    with locked(root):
        return _issue(root, *args, **kwargs)

def orphaned(d, row, live):
    """Whether the Host asking runs no such job any more, though ROW says so: a Foundry job of this very Host that is not
    among LIVE, the jobs it says it runs, started over a minute ago (a start that just won may not be on the list this
    one was sent with), and has no step still inside its time (G898)."""
    return (row['status'] == 'running' and row['command'] != 'kit-upgrade' and isinstance(live, list) and row['job'] not in live
            and time.time() - row['started'] > 60
            and (row.get('host_pid'), row.get('host_node')) == (os.getppid(), socket.gethostname())
            and not any(s.get('job') == row['job'] and s['deadline'] > time.time() for s in ns.open_steps(d)))

def left(root, current, row):
    """Close ROW, a job nobody runs any more, with what it landed; its outcome."""
    outcome, f = 'interrupted', foundry('dsh_fleet_events')
    if row.get('landed') or row.get('landing'):  # a full job's changes land one by one (dsh_land)
        land = foundry('dsh_land')
        land.caught_up(kit, root, row)
        outcome = land.finish(row, {'actions': []}) or outcome
    if row['status'] == 'publishing':
        outcome = kit.load('worktree_landing').reconcile(root, row['publication'])
    row.update(status=outcome, ended=time.time(), **({'read_until': None} if row['status'] == 'running' else {}))
    ns._write(current, row)
    if f:
        f.after_recover(root, row, True)
    return outcome

def job_event(root, event):
    """A clone-wide checkpoint. Archive terminal rows before admitting another job."""
    with locked(root) as d:
        folder = d.parent / 'dsh-jobs'
        if folder.is_symlink():
            raise ValueError('invalid job directory')
        folder.mkdir(mode=0o700, exist_ok=True)
        current = folder / 'current.json'
        if current.is_symlink():
            raise ValueError('indirect job record')
        row = json.loads(current.read_text()) if current.exists() else None
        action, job = event['action'], event.get('job')
        if job is not None and not re.fullmatch(r'[a-f0-9]{32}', job):
            raise ValueError('invalid job id')
        if row and not re.fullmatch(r'[a-f0-9]{32}', row['job']):
            raise ValueError('corrupt job id')
        if action == 'job-report':
            return kit.load('dsh_report').query(folder, d, event)
        if action == 'job-status':
            if job and (not row or row['job'] != job):
                row = json.loads((folder / f'{job}.json').read_text())
            return {k: v for k, v in (row or {'status': 'idle'}).items() if k != 'receipt_hash'}
        if action == 'job-recover':
            f = foundry('dsh_fleet_events')
            if not row or row['status'] not in ('running', 'publishing') or not ns.dead_local(row):
                if f:
                    f.after_recover(root, None, False)
                return {'recovered': False, 'tree': kit.load('landed').retained_tree(root, row or {})}
            outcome = left(root, current, row)
            return {'recovered': True, 'outcome': outcome, 'tree': kit.load('landed').retained_tree(root, row)}
        if not job:
            raise ValueError('missing job identity')
        if action == 'job-start':
            if (asked := event.get('request')) is not None and (why := foundry('dsh_request').problem(kit, asked)):
                return {'status': 'refused', 'why': why}
            if row and orphaned(d, row, event.get('live')):
                left(root, current, row)
            if row and row['status'] in ('running', 'publishing'):
                return {'status': 'busy'}
            if (folder / f'{job}.json').exists() or (row and row['job'] == job):
                raise ValueError('reused job identity')
            if event['command'] not in ('foundry-replay', 'foundry-optimize', 'kit-upgrade'):
                raise ValueError('unknown job')
            if row:
                ns._write(folder / (row['job'] + '.json'), row)
            receipt = secrets.token_hex(32)
            plan = {k: event[k] for k in ('command', 'session', 'name', 'incumbent', 'candidate', 'caseId', 'route') if k in event}
            if asked is not None:  # `/kit optimize <what the person wants>`
                plan['request'] = foundry('dsh_request').kept(asked)
            new = dict(plan, job=job, trigger='auto' if event.get('auto') is True else 'person', status='running',
                       started=time.time(), host_pid=os.getppid(), host_node=socket.gethostname(), receipt_hash=digest(receipt))
            f = foundry('dsh_fleet_events')
            if f:
                f.after_start(root, new, event)
            ns._write(current, new)
            return {'status': 'running', 'job': job, 'receipt': receipt, **foundry('dsh_archive').marks(folder, event['command'])}
        if action == 'job-end' and row and row['command'] == 'foundry-optimize':
            return foundry('dsh_land').close(kit, root, d, current, row, event)
        if (action != 'job-end' or not row or row['job'] != job or row['status'] != 'running'
                or not secrets.compare_digest(row['receipt_hash'], digest(event['receipt']))
                or event['outcome'] not in (('reviewed', 'prepared', 'failed', 'stopped') if row['command'] == 'kit-upgrade'
                                             else ('keep', 'reject', 'inconclusive', 'no gain', 'failed', 'stopped'))):
            raise ValueError('invalid job settlement')
        if any(s.get('job') == job for s in ns.open_steps(d)):
            raise ValueError('job has active steps')
        if event['outcome'] == 'prepared':
            row.update(prepared=event['prepared'], incumbent=event['prepared']['base'])
        elif event['outcome'] in ('failed', 'stopped') and isinstance(event.get('why'), str):  # what refused or ended it
            row['why'] = event['why'][:1500]
        row.update(status=event['outcome'], ended=time.time(), supervisor=event.get('supervisor'), optimizer=event.get('optimizer'))
        ns._write(current, row)
        f = foundry('dsh_fleet_events')
        if f:
            f.after_job_end(root, row, event)
        return {'status': row['status'], 'anchor': anchor(row) if row['status'] == 'prepared' else None}

def recover(root):
    """Close abandoned local DSH steps only. A live or ambiguous PID is never proof of loss."""
    return ns.recover(root)

def _issue(root, owner, job, agent_type, brief, route, parent_id, *, tree, job_receipt='', recovery=None, **options):
    if not isinstance(parent_id, str) or not parent_id.strip():
        raise ValueError('missing supervisor identity')
    if not isinstance(route, dict) or not all(isinstance(route.get(k), str) and route[k].strip()
                                              for k in ('provider', 'model', 'reasoningEffort')):
        raise ValueError('missing provider, model or reasoning effort')
    tree = Path(tree).resolve(strict=True)
    if not tree.is_dir() or ns.common(tree) != ns.common(root):
        raise ValueError('worktree does not belong to this clone')
    if not math.isfinite(options.get('minutes', 60)):
        raise ValueError('non-finite deadline')
    if options.get('budget') is not None and number(options['budget']) == 0:
        raise ValueError('a token budget is positive')
    if not record.rule_ok(options.get('rule', 'reply')):
        raise ValueError('unknown result rule')
    if options.get('result_file'):
        path = Path(options['result_file'])
        if not path.is_absolute() or not path.is_relative_to(tree) or path.resolve() != path:
            raise ValueError('result must be a canonical file inside the step tree')
    parent_hash = digest(options.pop('parent_receipt', ''))
    if not options.get('parent') and agent_type in ('kit-foundry-supervisor', 'kit-upgrader'):
        record.authorize_supervisor(ns.store(root), owner, agent_type, job, parent_id, route, digest(job_receipt), options)
    else:
        kit.load('start_guard').dsh_child(ns.store(root), parent_id, owner, job, agent_type, route, tree, options, parent_hash)
    prompts = kit.load('prompt_catalogue').issued(kit, owner, agent_type, recovery) if kit.SKILL else {}
    receipt = secrets.token_hex(32)
    step = ns.issue(root, owner, job, agent_type, brief, runtime='dsh', tree=tree, **options)
    ns.update(ns.store(root), step['id'], route=route, starter_agent=parent_id, receipt_hash=digest(receipt),
              host_node=socket.gethostname(), host_pid=os.getppid())
    return {'id': step['id'], 'receipt': receipt, 'deadline': step['deadline'], 'brief': step['brief'],
            **prompts,
            'contract': record.contract(step['id'], options.get('rule', 'reply'))}

def verify_artifact(step, proof):
    path = Path(step['result_file'])
    if (not isinstance(proof, dict) or proof.get('child') != step['agent_id'] or proof.get('path') != str(path)
            or path.resolve() != path or not path.is_file() or path.stat().st_nlink != 1
            or hashlib.sha256(path.read_bytes()).hexdigest() != proof.get('digest')):
        raise ValueError('result differs from the bound child write')

def handle(root, event):
    """Serialize claims, usage and terminal events across all worktrees of this clone."""
    with locked(root) as d:
        return apply_event(d, event)

def apply_event(d, event):
    sid, child = event['step'], event['child']
    if not re.fullmatch(r's-[0-9a-f]{8}', sid) or not isinstance(child, str) or not child.strip():
        raise ValueError('invalid identity')
    s = ns.load(d, sid)
    if not s or s.get('runtime') != 'dsh' or s.get('id') != sid or not secrets.compare_digest(
            s.get('receipt_hash', ''), digest(event.get('receipt', ''))):
        raise ValueError('invalid step receipt')
    if (s['starter_agent'], s['agent_type'], s['route'], s['tree']) != (
            event['parent'], event['role'], event['route'], event['tree']):
        raise ValueError('activation does not match issued step')
    action = event['action']
    if action == 'abandon':
        if s['status'] == 'issued' or (s['status'] in ('running', 'stopping') and s['agent_id'] == child):
            record.abandon(d, s, event, kit.load('dsh_readers').cause(event, s, ns.children(d, sid)), number)
        return {'status': s['status']}
    if action == 'bind':
        if s['status'] != 'issued' or s['deadline'] <= time.time() or child == event['parent']:
            raise ValueError('step unavailable')
        if s['parent']:
            p = ns.load(d, s['parent'])
            if not p or p['status'] != 'running' or p['agent_id'] != event['parent']:
                raise ValueError('parent no longer active')
        if any(row.get('agent_id') == child for row in ns.open_steps(d)):
            raise ValueError('child already bound')
        cwd = event.get('activationCwd', s['tree'])
        if not s.get('read_only') and cwd != s['tree']:
            raise ValueError('unexpected writable activation directory')
        ns.update(d, sid, status='running', agent_id=child, t_running=time.time(), activation_cwd=cwd,
                  ran_model=s['route']['model'], effort=s['route']['reasoningEffort'])
        return {'status': 'running'}
    if s['status'] not in ('running', 'stopping') or s['agent_id'] != child:
        raise ValueError('inactive or mismatched child')
    if action == 'stop':
        ns.update(d, sid, status='stopping', why=s.get('why') or 'supervisor stopped')
        return {'status': 'stopping'}
    if action not in ('finish', 'usage'):
        raise ValueError('unknown activation event')
    if 'tokens' in event:  # the Host's cumulative token reading of this step's agent (None: unknown)
        used = 0 if event['tokens'] is None and event.get('replies') == 0 else event['tokens']  # as `abandon` counts it (G983)
        if used is not None:
            number(used)
        if s.get('tokens_meter') is not None and (used is None or used < s['tokens_meter']):
            raise ValueError('cumulative tokens decreased')
        s = ns.update(d, sid, tokens_meter=used)
    spent, _ = record.spent(d, s)
    limited = s['budget'] is not None and (spent is None or spent > s['budget'])
    if action == 'usage':
        if s['status'] == 'running' and (limited or time.time() >= s['deadline']):
            s = ns.update(d, sid, status='stopping', why='token budget unavailable or exceeded' if limited else 'time limit reached')
        return {'status': s['status']}
    outcome = event['outcome']
    if outcome == 'completed' and any(c['status'] in ns.OPEN for c in ns.children(d, sid)):
        raise ValueError('child steps remain open')
    if limited and s['status'] == 'running' and outcome == 'completed':
        record.finish(d, s, 'failed', why='token budget unavailable or exceeded')
        return {'status': 'failed'}
    if s['result_file'] and outcome == 'completed' and s['status'] == 'running':
        verify_artifact(s, event.get('artifact'))
    if outcome == 'error' and event.get('code'):
        outcome = kit.load('dsh_readers').ended(event['code'])
    return record.final(d, sid, child, outcome, event)

def main():
    event = None
    try:
        event = json.load(sys.stdin)
        if event.pop('version') != 1:
            raise ValueError('unsupported protocol')
        if event.get('action') == 'issue':
            answer = issue(Path.cwd(), **event['request'])
        elif event.get('action') == 'recover':
            answer = {'closed': recover(Path.cwd()), **job_event(Path.cwd(), {'action': 'job-recover'})}
        elif event.get('action') == 'job-land':  # takes the clone lock only for each short write, never while git runs
            answer = foundry('dsh_land').land(kit, Path.cwd(), event)
        elif event['action'].startswith('job-'):
            answer = job_event(Path.cwd(), event)
        else:
            answer = handle(Path.cwd(), event)
        print(json.dumps(answer))
        return 0
    except (KeyError, TypeError, ValueError, OSError, RuntimeError, AttributeError, OverflowError) as error:
        roles = foundry('dsh_roles')  # G792: it picks the reasons to name; without it, none
        print(json.dumps(roles.refusal(error) if roles else {'status': 'refused'}))
        return 1
if __name__ == '__main__':
    sys.exit(main())
