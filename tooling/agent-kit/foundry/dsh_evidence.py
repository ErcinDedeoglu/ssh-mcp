"""Summarize scoped DSH facts on stdin. No transcript discovery, persistence or network."""
from collections import Counter
import json
import sys


def tokens(replies, field):
    if not replies:
        return None
    total = 0
    for row in replies:
        usage = row.get('usage')
        if not isinstance(usage, dict) or field not in usage:
            return None
        keys = [field]
        if field == 'inputTokens':
            keys.extend(['cacheReadTokens', 'cacheWriteTokens'])
        for key in keys:
            value = usage.get(key, 0)
            if type(value) is not int or value < 0:
                return None
            total += value
    return total


def total(replies):
    """Every reply's input (cache reads and writes included) plus output tokens; None when any count is missing."""
    used = [tokens(replies, 'inputTokens'), tokens(replies, 'outputTokens')]
    return None if None in used else sum(used)


def summarize(repository, rows, since=0):
    if not isinstance(repository, str) or not repository or type(since) is not int or since < 0:
        raise ValueError('invalid evidence scope')
    unique = {}
    for row in rows:
        if (row['harness'] != 'dsh' or row['repository'] != repository or row.get('source') != 'work'
                or row['time'] < since):
            continue
        key = row['session'], row['seq']
        if not key[0] or type(key[1]) is not int or key[1] < 0 or unique.setdefault(key, row) != row:
            raise ValueError('invalid or conflicting source event')
    events = sorted(unique.values(), key=lambda r: (r['time'], r['session'], r['seq']))
    replies = [r for r in events if r['kind'] == 'reply']
    calls = [r for r in events if r['kind'] == 'tool']
    failures = [{key: r[key] for key in ('session', 'seq', 'tool')} for r in calls if r['outcome'] == 'failure']
    counts = {'sessions': len({r['session'] for r in events}), 'turns': len(replies), 'tool-calls': len(calls),
              'errors': len(failures), 'user-messages': sum(r['kind'] == 'prompt' for r in events)}
    return {'harness': 'dsh', 'repository': repository, 'since': since, 'counts': counts,
            'tools': dict(Counter(r['tool'] for r in calls)), 'failures': failures,
            'skills': dict(Counter(r['skill'] for r in calls if r.get('skill') and r['outcome'] == 'success')),
            'inputTokens': tokens(replies, 'inputTokens'), 'outputTokens': tokens(replies, 'outputTokens'),
            'tokens': total(replies)}


def report(repository, rows, since):
    """Only aggregate metrics cross the reporting boundary; citations remain local to analysis."""
    summary = summarize(repository, rows, since)
    return {key: summary[key] for key in ('counts', 'inputTokens', 'outputTokens', 'tokens')}


def main():
    try:
        data = json.load(sys.stdin)
        if data['version'] != 1:
            raise ValueError('unsupported evidence version')
        print(json.dumps(report(data['repository'], data['rows'], data['since'])))
        return 0
    except (AttributeError, KeyError, TypeError, ValueError):
        print('Cannot validate DSH evidence.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
