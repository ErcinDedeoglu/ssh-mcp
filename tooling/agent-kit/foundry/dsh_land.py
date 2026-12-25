"""Land one judged change at once, and close a job's record (G897-G900).

A full job (`/kit optimize`) lands each change as soon as its own judge step approves it: one reviewed commit on the
trunk, its own undo. `land` takes the judge step's id only. The change is read back from the brief that judge ruled on,
so what lands is exactly what was judged. It is refused, alone, when the judge did not approve it, when it does not
parse, install or pass the repository's commit gates, or when it touches the hard core (dsh_change, dsh_rule_actions).
Where the trunk changed a text it rewrites, `moved` hands it back once for a new ruling (dsh_moved). A stop, a token ceiling or
a later failure cannot undo a landed change.

The commit is made in a detached worktree on the trunk's newest commit and pushed without force; a trunk that moved
meanwhile is read again (TRIES). The row keeps the push it is about to make (`landing`), so one cut short is found again
(`caught_up`). `close` ends the job from what landed; it re-reads no evidence and can be called twice.
"""
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import time

JUDGES = ('kit-foundry-judge', 'kit-foundry-judge-reference')
OWNER = 'agent-kit:foundry'
TRIES, PUSH_S = 3, 300
FENCE = re.compile(r'```(?:json)?[ \t]*\n')
SHOWN = ('id', 'action', 'agents', 'reason', 'label', 'verdict', 'reasons', 'notes', 'refused', 'rule', 'skill')


def sibling(name):
    spec = importlib.util.spec_from_file_location('foundry_' + name, Path(__file__).with_name(name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


landing, moved = sibling('dsh_landing'), sibling('dsh_moved')
Refused = landing.Refused


def ruling(steps, job, sid):
    """(action, reply, onto) of the recorded judge step SID of JOB: the change its brief held, the verdict it gave, and the
    commit the change was put onto when the trunk had moved (else None: it was written on the job's base)."""
    if not isinstance(sid, str) or not re.fullmatch(r's-[a-f0-9]{8}', sid):
        raise ValueError('invalid judge step')
    path, brief = steps / f'{sid}.json', steps / f'{sid}.brief.md'
    if path.is_symlink() or brief.is_symlink():
        raise ValueError('indirect judge step')
    step = json.loads(path.read_bytes())
    if (step.get('id'), step.get('job'), step.get('owner'), step.get('runtime'), step.get('status')) != (
            sid, job, OWNER, 'dsh', 'done') or step.get('agent_type') not in JUDGES or not step.get('agent_id'):
        raise ValueError('not a finished judge step of this job')
    text = step['message'].strip()
    fence = FENCE.match(text)
    reply, _ = json.JSONDecoder().raw_decode(text[fence.end():] if fence else text)
    data = json.loads(brief.read_text().split('\n\n', 1)[1].split('\n', 1)[1].split('\n\n', 1)[0])
    if not isinstance(reply, dict) or not isinstance(data.get('action'), dict):
        raise ValueError('the judge step holds no change')
    if sibling('dsh_roles').graders(data['action']) and step['agent_type'] != JUDGES[1]:
        raise Refused('a change to a judge is ruled by ' + JUDGES[1])
    return data['action'], reply, data.get('onto')


def files_of(root, incumbent, base, action, onto=None, asked=False):
    """{path: text} of ACTION at BASE after the gate, or Refused with its reason; dsh_moved.Moved when the trunk moved."""
    try:
        moved.check(root, onto or incumbent, base, action, again=bool(onto), asked=asked)
        return sibling('dsh_gate').check(root, base, action, asked)
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        raise Refused(str(error)[:300]) from None


def entry(rid, action, reply, files):
    """One row of the job's action table: citations without quotes, never evidence text."""
    names = action.get('agents') if action['action'] == 'skill' else sorted(
        {p.split('/')[2][:-3] for p in files if re.fullmatch(r'\.dsh/agents/[^/]+\.md', p)})
    cite = [{k: c[k] for k in ('commit', 'path', 'session', 'seq', 'request') if k in c} for c in action.get('cite') or [] if isinstance(c, dict)]
    row = {'id': rid, 'action': action['action'], 'agents': names or [], 'reason': action.get('reason'),
           'label': action.get('label'), 'cite': cite, 'evidence': [], 'targets': sorted(files), 'verdict': 'approve',
           'reasons': reply.get('reasons') or [], 'notes': reply.get('notes') or [], 'checker': 'pass', 'refused': None,
           'kept': True}
    if action['action'] == 'rule':
        row['rule'] = {k: action.get(k) for k in ('target', 'op', 'id')}
    if action['action'] == 'skill':
        row['skill'] = {k: action.get(k) for k in ('name', 'scope', 'op')}
    return row


def trunk_tip(kit, root, row):
    """(commit to build on, branch or None): origin's newest trunk commit, so a person's unpushed commits are never
    published; without an origin the last change of this job, else HEAD."""
    wl = kit.load('worktree_landing')
    if not wl.out(root, 'remote', 'get-url', 'origin'):
        return ((row.get('landed') or [{}])[-1].get('tip') or wl.out(root, 'rev-parse', 'HEAD')), None
    branch = kit.load('landed').trunk(root)
    if not fetched(wl, root, branch):
        raise Refused('origin could not be read')
    return wl.out(root, 'rev-parse', f'refs/remotes/origin/{branch}'), branch


def fetched(wl, root, branch):
    return not wl.git(root, 'fetch', '-q', '--no-tags', 'origin', f'+refs/heads/{branch}:refs/remotes/origin/{branch}').returncode


def land(kit, root, event):
    """{status: landed|prepared|moved|refused, ...} of the change the judge step EVENT['judge'] approved, as EVENT['id']."""
    bridge, wl = kit.load('dsh_steps'), kit.load('worktree_landing')
    job, rid = event['job'], event['id']
    if not re.fullmatch(r'[a-f0-9]{32}', job) or not re.fullmatch(r'a[1-9][0-9]{0,3}', rid):
        raise ValueError('invalid job or change id')
    current = bridge.ns.store(root).parent / 'dsh-jobs/current.json'

    def update(change=None):
        """The live row, after CHANGE(row) is saved; never held while git runs, so other steps are not blocked."""
        with bridge.locked(root):
            row = json.loads(current.read_bytes())
            if (row['job'] != job or row['status'] != 'running' or row['host_pid'] != os.getppid() or not
                    secrets.compare_digest(row['receipt_hash'], hashlib.sha256(event['receipt'].encode()).hexdigest())):
                raise ValueError('not the running job')
            if change:
                change(row)
                bridge.ns._write(current, row)
            return row

    with (current.parent / 'landing.lock').open('a') as lock, landing.supervised():
        fcntl.flock(lock, fcntl.LOCK_EX)
        row = update(lambda r: caught_up(kit, root, r)) if update().get('landing') else update()
        done = next((e for e in row.get('landed') or [] if e['id'] == rid), None)
        if done:
            return dict(status='landed' if done.get('ref') else 'prepared', tip=done['tip'])
        try:
            action, reply, onto = ruling(bridge.ns.store(root), job, event['judge'])
            if reply.get('verdict') != 'approve':
                raise Refused('the judge did not approve it')
            policy = [sibling('dsh_roles').blob(root, c, '.agents/publication.json', optional=True)
                      for c in (row['incumbent'], trunk_tip(kit, root, row)[0])]
            sibling('dsh_roles').require_publication_scope(Path(root), row['incumbent'], 'roster', ['agent'])
            if policy[0] != policy[1]:
                raise Refused('publication policy changed')
            for left in reversed(range(TRIES)):
                base, branch = trunk_tip(kit, root, row)
                files = files_of(root, row['incumbent'], base, action, onto, sibling('dsh_request').persons(row))
                item = entry(rid, action, reply, files)
                tree, tip, written = landing.commit(kit, root, row, base, item, files)
                keep = dict(id=rid, tip=tip, base=base, action=item)
                if branch is None:
                    update(lambda r: r.setdefault('landed', []).append(keep))
                    return dict(status='prepared', tip=tip, tree=str(tree), targets=item['targets'], notes=item['notes'])
                try:
                    wl.push_reviewed(tree, branch, base, tip, written, dispatch=lambda path, *args: wl.git(path, *args, timeout=PUSH_S),
                                     pending=lambda intent: update(lambda r: r.update(landing=dict(keep, **intent))))
                    break
                except ValueError as error:
                    behind = str(error) == 'remote moved; repeat evaluation'
                    if not behind and caught_up(kit, root, update()):
                        break  # the push arrived although it did not end cleanly
                    if not left:
                        raise Refused(f'not published (kept in {tree}): {error}') from None
                    wl.git(root, 'worktree', 'remove', str(tree))
        except moved.Moved as found:
            update(lambda r: r.pop('landing', None))
            return dict(found.answer, status='moved')
        except (Refused, OSError) as error:
            update(lambda r: r.pop('landing', None))
            return dict(status='refused', why=str(error)[:600])
        except ValueError as error:  # a fixed reason of a check (the publication policy, the tree, the commit)
            update(lambda r: r.pop('landing', None))
            return dict(status='refused', why=str(error)[:300])
        row = update(lambda r: (r.pop('landing', None), r.setdefault('landed', []).append(dict(keep, ref='refs/heads/' + branch))))
        wl.git(root, 'worktree', 'remove', str(tree))
        behind = wl.fast_forward_clone(Path(root), branch)
    events = bridge.foundry('dsh_fleet_events')
    if events:
        events.after_publish(root, dict(row, incumbent=base, comparison={'mode': 'full', 'actions': [item]}),
                             {'actions': [rid]}, {'status': 'landed', 'tip': tip})
    return dict(status='landed', tip=tip, branch=branch, targets=item['targets'], notes=item['notes'], behind=behind)


def caught_up(kit, root, row):
    """Whether the push ROW was about to make (`landing`) is on origin's trunk; it is then one of its landed changes."""
    pending = row.pop('landing', None)
    if not pending:
        return False
    wl = kit.load('worktree_landing')
    branch = pending['ref'].removeprefix('refs/heads/')
    fetched(wl, root, branch)
    if wl.git(root, 'merge-base', '--is-ancestor', pending['tip'], f'refs/remotes/origin/{branch}').returncode:
        return False
    if not any(e['tip'] == pending['tip'] for e in row.get('landed') or []):
        row.setdefault('landed', []).append({k: pending[k] for k in ('id', 'tip', 'base', 'action', 'ref')})
    return True


def finish(row, event):
    """ROW's result from what landed: its action table, its stages, and `landed` whenever anything did."""
    landed = {e['id']: e for e in row.get('landed') or []}
    told = [a for a in event.get('actions') or [] if isinstance(a, dict) and isinstance(a.get('id'), str)]
    table = [landed.pop(a['id'])['action'] if a['id'] in landed else dict(
        {k: a.get(k) for k in SHOWN if k in a}, agents=a.get('agents') or [], reasons=a.get('reasons') or [], cite=[], evidence=[],
        targets=[], checker='refused' if a.get('refused') else 'not run', kept=False) for a in told]
    table += [e['action'] for e in landed.values()]
    kept = [a for a in table if a['kept']]
    row['comparison'] = dict(mode='full', outcome='keep' if kept else 'reject', actions=table, base=row.get('incumbent'),
                             stages=(event.get('samples') or {}).get('stages') or [], rows={}, tests=None, methods={},
                             targets=sorted({p for a in kept for p in a['targets']}), declined=[],
                             reasons=[f"{a['id']}: {r}" for a in kept for r in a['reasons']],
                             bindings={'git_read': event.get('git_read')})
    pushed = [e for e in row.get('landed') or [] if e.get('ref')]
    if pushed:
        row.update(publication={k: pushed[-1][k] for k in ('ref', 'tip', 'base')}, landedActions=[e['id'] for e in pushed])
    return 'landed' if pushed else 'keep' if kept else None


def close(kit, root, d, current, row, event):
    """job-end of a full job. What landed stays landed whatever ended the job; a repeated call answers the same."""
    if (row['job'] != event['job'] or event['outcome'] not in ('keep', 'reject', 'failed', 'stopped')
            or not secrets.compare_digest(row['receipt_hash'], hashlib.sha256(event['receipt'].encode()).hexdigest())):
        raise ValueError('invalid job settlement')
    answer = lambda: {'status': row['status'], 'landed': [{'id': e['id'], 'tip': e['tip']} for e in row.get('landed') or []]}
    if row['status'] != 'running':
        if not row.get('closed'):
            raise ValueError('invalid job settlement')
        return answer()
    ns, record = kit.load('nested_steps'), kit.load('nested_record')
    for step in [s for s in ns.open_steps(d) if s.get('job') == row['job']]:
        record.finish(d, step, 'stopped', why='the job ended')
    caught_up(kit, root, row)
    outcome = finish(row, event) or ('reject' if event['outcome'] == 'keep' else event['outcome'])
    if isinstance(event.get('why'), str) and event['outcome'] in ('failed', 'stopped'):
        row['why'] = event['why'][:1500]
    row.update(status=outcome, ended=time.time(), closed=True, supervisor=event.get('supervisor'), optimizer=event.get('optimizer'),
               stages_recorded=row['comparison']['stages'])
    if 'read_until' in event:
        row['read_until'] = event['read_until'] if type(event['read_until']) is int else None
    if 'git_tips' in event:
        row['git_tips'] = sibling('dsh_archive').tips_of(event['git_tips'])
    if row.get('request'):  # it read for the request only: the next plain job still starts where the last plain one stopped
        row.update(read_until=None, git_tips=None)
        if isinstance(event.get('answer'), str):
            row['answer'] = event['answer'][:1000]
    if event.get('notRun') is not None:
        row['notRun'] = event['notRun']
    ns._write(current, row)
    events = kit.load('dsh_steps').foundry('dsh_fleet_events')
    if events:
        events.after_job_end(root, row, event)
    return answer()
