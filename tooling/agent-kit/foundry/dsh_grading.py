"""Strict input boundary around the grade and verdict functions of `/kit replay` (a person comparing two commits of one
agent on its cases); a full job neither replays nor grades (G905)."""
import importlib.util
import json
import re
from pathlib import Path
import sys


def sibling(name):
    spec = importlib.util.spec_from_file_location('foundry_' + name, Path(__file__).with_name(name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


grade = sibling('grade')
verdict = sibling('verdict')


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError('duplicate key')
    return dict(pairs)


FENCE = re.compile(r'\A```(?:json)?[ \t]*\n')


def reply_object(message):
    """The reply's leading JSON object, bare or opening a single code fence. Trailing commentary is ignored and
    never parsed; leading prose or a second fenced block is refused. Mirrors replyObject in the DSH Host."""
    text = message.strip()
    fence = FENCE.match(text)
    body = text[fence.end():] if fence else text
    value, end = json.JSONDecoder(object_pairs_hook=unique).raw_decode(body)
    rest = body[end:].lstrip()
    if fence:
        if not rest.startswith('```'):
            raise ValueError('unterminated fenced block')
        rest = rest[3:]
    if '```' in rest:
        raise ValueError('more than one fenced block')
    if not isinstance(value, dict):
        raise ValueError('expected an object')
    return value


def validate(case):
    for key in ('id', 'question'):
        if not isinstance(case.get(key), str) or not case[key].strip():
            raise ValueError('missing case identity or question')
    for key in ('must_contain', 'forbidden'):
        items = case.get(key, [])
        if not isinstance(items, list) or not all(isinstance(item, str) and item.strip() for item in items):
            raise ValueError('invalid grading criteria')
    if not case.get('must_contain') or set(case) - {'id', 'question', 'must_contain', 'forbidden'}:
        raise ValueError('expected a visible case with scorable facts')


class Ungradable(ValueError):
    """A judge reply that is not one complete verdict on its case."""


def score(case, run):
    try:
        decision = decided(case, run['judgment'])
    except ValueError as error:
        raise Ungradable(str(error)) from None
    if not isinstance(run['answer'], str) or not run['answer'].strip():
        raise ValueError('missing answer')
    result = grade.grade(case, run['answer'], lambda _: json.dumps(decision))
    return {k: result[k] for k in ('points', 'of', 'forbidden', 'pass')}


def trial(case, run):
    """RUN's score; a judge reply `score` refuses is an ungradable trial (G853): never a pass, and `graded` lets no
    change win against an incumbent whose trial is ungradable."""
    try:
        return score(case, run)
    except Ungradable:
        return {'points': 0, 'of': len(case['must_contain']), 'forbidden': 0, 'pass': False, 'ungradable': True}


def graded(result, incumbent):
    """RESULT, but no `keep` when one of the INCUMBENT trials is ungradable: an unread grade is no failure to beat."""
    if result['outcome'] == 'keep' and any(t.get('ungradable') for t in incumbent):
        return dict(result, outcome='no gain', reasons=['an incumbent trial is ungradable: no gain can be shown'])
    return result


def decided(case, judgment):
    """The complete verdict JUDGMENT (a judge's reply; None: refused at hand-back) gives on CASE, else ValueError."""
    if not isinstance(judgment, str):
        raise ValueError('no judge verdict')
    decision = reply_object(judgment)
    if set(decision) != {'facts', 'forbidden'}:
        raise ValueError('expected a complete grading object')
    # The shared prompt shows a forbidden-claim example even when a case lists none. A grader that echoes it
    # as unclaimed asserts nothing; any claimed entry, or an entry for a case with claims, stays a refusal.
    if not case.get('forbidden') and isinstance(decision['forbidden'], list) and all(
            isinstance(row, dict) and row.get('claimed') is False for row in decision['forbidden']):
        decision = dict(decision, forbidden=[])
    for key, flag, source in [('facts', 'present', 'must_contain'), ('forbidden', 'claimed', 'forbidden')]:
        entries = decision[key]
        if not isinstance(entries, list) or len(entries) != len(case.get(source, [])):
            raise ValueError('incomplete grading')
        for index, row in enumerate(entries, 1):
            if (not isinstance(row, dict) or set(row) != {'i', flag} or type(row['i']) is not int
                    or row['i'] != index or type(row[flag]) is not bool):
                raise ValueError('invalid fact position or grade')
    return decision


def evaluate(cases, sides, hidden=None):
    """One verdict over several visible cases with k runs each, plus hidden cases.

    SIDES maps incumbent, candidate and optionally confirm to {case_id: [run, ...]}. Every case gets the same number
    of runs on the incumbent and candidate; a case row passes only when all its runs pass (verdict rows
    (verdict, passes, runs), as the shared replay gate counts them). Confirm may cover a subset of cases.
    HIDDEN maps a hidden case id to {'case': <hashed case>, 'runs': {side: [answer, ...]}}."""
    for case in cases:
        validate(case)
    ids = [case['id'] for case in cases]
    if not ids or len(set(ids)) != len(ids):
        raise ValueError('expected distinct cases')
    if not {'incumbent', 'candidate'} <= set(sides) or set(sides) - {'incumbent', 'candidate', 'confirm'}:
        raise ValueError('incomplete pair')
    held = sibling('dsh_heldout') if hidden else None
    if hidden and set(hidden) & set(ids):
        raise ValueError('hidden case id reused')
    k = None
    grades, rows = {}, {}
    # A confirmation may cover only hidden cases, so visit every side either kind of run names.
    named = set(sides) | {s for item in (hidden or {}).values() for s in item['runs']}
    if named - {'incumbent', 'candidate', 'confirm'}:
        raise ValueError('unknown side')
    for side in ('incumbent', 'candidate', 'confirm'):
        if side not in named:
            continue
        by_case = sides.get(side, {})
        expected = set(ids) if side != 'confirm' else set(by_case) & set(ids)
        if set(by_case) != expected or (side == 'confirm' and set(by_case) - set(ids)):
            raise ValueError('runs do not match the cases')
        grades[side], rows[side] = {}, {}
        for case in cases:
            if case['id'] not in by_case:
                continue
            runs = by_case[case['id']]
            if not isinstance(runs, list) or not runs:
                raise ValueError('missing runs')
            if side != 'confirm':
                if k is None:
                    k = len(runs)
                if len(runs) != k:
                    raise ValueError('every case needs the same number of runs')
            scored = [trial(case, item) for item in runs]
            passes = sum(1 for item in scored if item['pass'])
            grades[side][case['id']] = scored
            rows[side][case['id']] = ['pass' if passes == len(runs) else 'fail', passes, len(runs)]
        for hid, item in (hidden or {}).items():
            answers = item['runs'].get(side)
            if answers is None:
                if side != 'confirm':
                    raise ValueError('hidden case not sampled on every side')
                continue
            scored = [held.grade_answer(item['case'], answer) for answer in answers]
            passes = sum(1 for one in scored if one['pass'])
            grades[side][hid] = scored
            rows[side][hid] = ['pass' if passes == len(answers) else 'fail', passes, len(answers)]
    as_tuples = {s: {c: tuple(r) for c, r in table.items()} for s, table in rows.items()}
    result = verdict.decide(as_tuples['incumbent'], as_tuples['candidate'], as_tuples.get('confirm', {}),
                            held=set(hidden or {}))
    return dict(graded(result, [t for scored in grades['incumbent'].values() for t in scored]), rows=rows, grades=grades, k=k)


if __name__ == '__main__':
    try:
        request = json.load(sys.stdin, object_pairs_hook=unique)
        if request['action'] == 'evaluate':
            hidden = None
            if request.get('hiddenRuns'):
                known = {c['id']: c for c in sibling('dsh_heldout').load(Path.cwd(), request['revision'], request['name'])}
                hidden = {hid: {'case': known[hid], 'runs': answers} for hid, answers in request['hiddenRuns'].items()}
            print(json.dumps(evaluate(request['cases'], request['runs'], hidden)))
            sys.exit(0)
        case = request['case']
        validate(case)
        if request['action'] == 'prompt':
            print(json.dumps({'prompt': grade.judge_prompt(case, request['answer'])}))
        else:
            raise ValueError('unknown action')
    except (AttributeError, KeyError, TypeError, ValueError, grade.ControlFailed):
        sys.exit('Foundry could not verify the grading inputs.')
