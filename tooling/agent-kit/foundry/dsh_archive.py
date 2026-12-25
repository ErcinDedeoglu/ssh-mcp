"""The settled jobs of a clone (`agent-kit/dsh-jobs/<job>.json` in the Git common directory) and where the next one starts:
the evidence window and the branch tips the last full job read (G699, G798)."""
import json
import math
from pathlib import Path
import re

JOB = re.compile(r'[a-f0-9]{32}')


def jobs(folder):
    """Every archived and current job row, oldest first. Unreadable, indirect or misnamed records are skipped."""
    rows = {}
    for path in sorted(Path(folder).glob('*.json')):
        if path.is_symlink() or not (path.name == 'current.json' or JOB.fullmatch(path.stem)):
            continue
        try:
            row = json.loads(path.read_bytes())
        except (OSError, ValueError):
            continue
        if isinstance(row, dict) and isinstance(row.get('job'), str) and JOB.fullmatch(row['job']):
            rows[row['job']] = row
    when = lambda r: next((r[k] for k in ('ended', 'started')
                           if type(r.get(k)) in (int, float) and math.isfinite(r[k])), 0)
    return sorted(rows.values(), key=lambda r: (when(r), r['job']))


def checkpoint(folder):
    """The roster review window start (integer ms): where the latest full or roster optimize job stopped reading its
    evidence (`read_until`, G699), so each session event falls in exactly one window; None when no job read any. A job
    stopped, failed or recovered before mining records `read_until: null` and leaves the window where it was, and so does one that ran for a request (G1043). A record
    from before G699 (no `read_until` key) counts at its `ended` time, as it did. Single-agent optimize records
    (another name or any caseId) and other commands do not count."""
    marks = []
    for row in jobs(folder):
        if row.get('command') != 'foundry-optimize' or row.get('name') not in ('all', 'roster') or row.get('caseId'):
            continue
        if 'read_until' in row:
            if type(row['read_until']) is int and row['read_until'] > 0:
                marks.append(row['read_until'])
        elif type(row.get('ended')) in (int, float) and math.isfinite(row['ended']):
            marks.append(int(row['ended'] * 1000))
    return max(marks) if marks else None


def git_tips(folder):
    """The branch tips ({ref: commit}) the latest full or roster optimize job recorded (`git_tips`, REPOEVID), where
    the next plain job's commit window starts; None when none recorded any (a job from before 3.10.0: the window starts
    by committer date at the conversation window's start)."""
    found = None
    for row in jobs(folder):
        if (row.get('command') == 'foundry-optimize' and row.get('name') in ('all', 'roster') and not row.get('caseId')
                and isinstance(row.get('git_tips'), dict) and row['git_tips']):
            found = row['git_tips']
    return found


def marks(folder, command):
    """job-start's answer: {checkpoint, git_tips} for an optimize job (REPOEVID), else {checkpoint: None}."""
    if command != 'foundry-optimize':
        return {'checkpoint': None}
    return {'checkpoint': checkpoint(folder), 'git_tips': git_tips(folder)}


def tips_of(tips):
    """The `git_tips` a job-end row keeps: {ref: commit hash} when every entry is one, else None."""
    good = isinstance(tips, dict) and all(isinstance(k, str) and k.startswith('refs/') and isinstance(v, str)
                                          and re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', v) for k, v in tips.items())
    return tips if good and tips else None
