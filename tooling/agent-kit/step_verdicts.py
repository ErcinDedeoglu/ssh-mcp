"""How a managed step's final message is read for its verdict (`nested_record` records it).

A `ready` step that LEADS with READY or BLOCKED keeps that verdict, refused only for a narrow, unambiguous reason
(`leading`): a second verdict in capitals, a negation right before it, a `?` right after it (or after its `for step
<id>`), text after the closing tag that follows it, a bare retraction as the whole rest (`READY. Not.`), or the phrase
`not ready`, `not really` or `actually not` anywhere. An honest review that says "ready",
"blocked" or "not a downgrade" in its prose stays a result: a refused final message fails the step at once.
A verdict found LATER in the text (`bound`) is strict: at a line start, right after this step's marker or as
`READY for step <id>` at a line start; never quoted, asked, negated, taken back or beside any other verdict word.
A `judge` step's message holds exactly one JSON object, with one "verdict" key, and no approve or reject wording
outside it (`judged`): polite prose around it stays a result, a second verdict in any form does not.
"""

import json
import re

# A marker: `STEP <id>` at a line start or opening a `<parameter>` (a tool call written as text); `step <id>` in a
# sentence is a mention, never a claim. A claim: the marker, or `READY for step <id>` at a line start. A verdict:
# READY or BLOCKED in capitals. `_`: any whitespace but a line break.
_ = r"[^\S\n]"
MARK_ANY = re.compile(rf"(?:^|(?<=>)){_}*\**(?i:step){_}+(s-[0-9a-f]{{8}})\b\**[:.]?\s*\**", re.M)
CLAIM = re.compile(rf"^{_}*[*#]*{_}*(READY|BLOCKED)\**{_}+(?i:for|on){_}+(?i:step){_}+(s-[0-9a-f]{{8}})\b", re.M)
TOKEN = re.compile(r"(?<![\w-])(READY|BLOCKED)(?![\w?？-])")
AT_LINE = re.compile(rf"^{_}*\**(READY|BLOCKED)(?![\w?？-])", re.M)
LEAD = re.compile(r"\s*[*_]*(READY|BLOCKED)[*_]*(?![\w-])")  # `**READY**`, `__BLOCKED__` too
# A leading `STEP <id>` in its other forms: backticked, then a dash, colon or list bullet before the verdict.
MARKED = re.compile(rf"^\s*`?(?i:step){_}+(s-[0-9a-f]{{8}})\b`?{_}*(?:[—–:-]{_}*)?\n?{_}*(?:[-*•]{_}+)?")
FENCE = re.compile(rf"\n?{_}*```{_}*$")
VERDICT_KEY = re.compile(r'(?<!\\)"verdict"\s*:')
# A READY taken back: `not`/`never`/`hardly` right after it, or alone on the next line (`READY.\nActually not.`).
_SOFT = r"(?:(?:actually|really|well|but|or|maybe|perhaps|probably|still)[^\w\n]+)?"
_NO = rf"{_SOFT}(?:not|never|hardly)"
RETRACT = re.compile(rf"[^\w\n]*{_NO}\b|\W*\n[^\w\n]*{_NO}[^\w\n]*(?:\n|$)", re.I)
BARE_RETRACT = re.compile(r"[^\w\n]*(?:not|never|hardly)[^\w]*", re.I)  # the whole rest: `. Not.`, `: NOT`, ` (not)`
LOOSE = re.compile(r"(?<![\w-])(?:ready|blocked)(?![\w-])", re.I)
TAKEN_BACK = re.compile(r"\b(?:not\s+ready|not\s+really|actually\s+not)\b", re.I)  # first sentence or own line
# A judge's wording against its verdict, by stem: disapproval or "do not land" against approve, approval against reject.
AGAINST = {'approve': re.compile(r"\b(?:reject\w*|disapprov\w*|not\s+approv\w*|(?:do|should)\s+not\s+land|"
                                 r"verdict\s+reversed)\b", re.I),
           'reject': re.compile(r"\b(?<!dis)approv\w*|\bverdict\s+reversed\b", re.I)}
# An honest negated use is not against an approve: "nothing is rejected", "no check to reject", or the brief's rule
# quoted with its condition unmet ("says to reject a change that drops a check; it drops none").
HONEST = re.compile(r"\bno(?:thing)?\s+(?:\w+\s+){0,2}reject\w*|\bsays\s+to\s+reject\b[^.\n]*\bnone\b", re.I)
FENCED = re.compile(r"^```.*?^```", re.S | re.M)
TAG_END = re.compile(r"</[^>\n]*>")
NEGATED = re.compile(r"(?:\bnot|n't|\bnever|\bno longer)[\s*_]*$", re.I)


def quoted(text, at):
    """Whether position AT stands inside quotes on its line (a verdict someone else wrote, never this step's)."""
    line = text[text.rfind('\n', 0, at) + 1:at]
    return bool(line.count('"') % 2 or line.count('`') % 2 or line.count('\u201c') > line.count('\u201d'))


def marks_in(message):
    """MESSAGE's unquoted STEP markers: at a line start, or opening a `<parameter>` tag's text."""
    def placed(m):
        lead = message[message.rfind('\n', 0, m.start()) + 1:m.start()]
        return not quoted(message, m.start(1)) and (not lead.strip() or re.search(r"<parameter\b[^>]*>$", lead))
    return [m for m in MARK_ANY.finditer(message) if placed(m)]


def claimed(message):
    """The step ids MESSAGE's markers and `READY for step <id>` claims name."""
    claims = [c.group(2) for c in CLAIM.finditer(message) if not quoted(message, c.start(1))]
    return {m.group(1) for m in marks_in(message)} | set(claims)


def retagged(message, start):
    """Whether non-blank text follows the closing tag after a verdict at START (`READY</x> wait, tests fail`)."""
    close = TAG_END.search(message, start)
    return bool(close and TAG_END.sub('', message[close.end():]).strip() and not TOKEN.search(message, close.end()))


def leading(message):
    """Why MESSAGE, which begins with its verdict, is no verdict; else None. Narrow on purpose: an honest review's
    prose ("ready to apply", "not a downgrade", "was blocked by a timeout", a question it answers) stays a result."""
    lead = LEAD.match(message)
    if re.compile(r"(?<![\w-])(?:READY|BLOCKED)(?![\w-])").search(FENCED.sub('', message[lead.end():])):
        return "your final message gives a second verdict in capitals: give one verdict, once"
    claim = re.match(rf"\**{_}+(?i:for|on){_}+(?i:step){_}+s-[0-9a-f]{{8}}\b", message[lead.end():])
    if re.match(rf"\**{_}*[?？]", message[lead.end() + (claim.end() if claim else 0):]):
        return "a verdict followed by ? is a question, no verdict: give READY or BLOCKED: <why>"
    rest = message[lead.end():]
    first = re.split(r"(?<=[.!;])\s|\n", rest, maxsplit=1)[0]
    alone = any(TAKEN_BACK.fullmatch(line.strip(" \t.!,;:()*_-")) for line in rest.split('\n')[1:])
    if BARE_RETRACT.fullmatch(rest) or (lead.group(1) == 'READY' and (TAKEN_BACK.search(first) or alone)):
        return "a verdict taken back (READY. Not.) is no verdict: give READY or BLOCKED: <why>"
    if retagged(message, lead.end()):
        return "text after your verdict's closing tag takes it back: end with your verdict"
    return None


def mixed(message):
    """Why MESSAGE's verdict found later in it is no verdict: READY and BLOCKED both, one negated, asked or taken
    back, any other verdict word (lowercase too), or text after its closing tag; else None."""
    tokens = list(TOKEN.finditer(message))
    if len({t.group(1) for t in tokens}) > 1:
        return "your final message gives both READY and BLOCKED: give one verdict"
    for t in tokens:
        line = message[message.rfind('\n', 0, t.start()) + 1:].split('\n', 1)[0]
        if re.search(r"[?？]", line):
            return "a verdict on a line with a question mark is no verdict: give READY or BLOCKED: <why>"
        taken = t.group(1) == 'READY' and RETRACT.match(message, t.end())
        if NEGATED.search(message[max(0, t.start() - 16):t.start()]) or taken:
            return "a negated verdict (NOT READY, READY not) is no verdict: give READY or BLOCKED: <why>"
    if any(m.group(0) not in ('READY', 'BLOCKED') for m in LOOSE.finditer(message)):
        return "your verdict is taken back elsewhere (ready, not ready, blocked): give one verdict"
    if tokens and retagged(message, tokens[0].end()):
        return "text after your verdict's closing tag takes it back: end with your verdict"
    return None


def objects(message):
    """The top-level JSON objects in MESSAGE, as (start, end, value)."""
    found, at, decode = [], 0, json.JSONDecoder().raw_decode
    while (at := message.find('{', at)) >= 0:
        try:
            value, end = decode(message, at)
        except ValueError:
            at += 1
            continue
        found.append((at, end, value))
        at = end
    return found


def judged(message):
    """A judge step's result: the one JSON object in MESSAGE with a "verdict" key (fenced or bare; other JSON, prose
    or its STEP marker around it are fine), its "reasons" a list, and no wording outside it against that verdict."""
    found = [(a, b, value) for a, b, value in objects(message) if isinstance(value, dict) and 'verdict' in value]
    if len(found) != 1:
        return None
    start, end, value = found[0]
    body, rest = message[start:end], message[:start] + '\n' + message[end:]
    if len(VERDICT_KEY.findall(body)) != 1 or not isinstance(value.get('reasons'), list):
        return None
    against = AGAINST.get(str(value['verdict']).lower())
    rest = HONEST.sub(' ', rest) if value['verdict'] == 'approve' else rest
    return None if against is None or against.search(rest) else body


def plain(message):
    """A ready step's result with its verdict plain (`**READY**:` -> `READY:`), as callers test /^READY\\b/."""
    return LEAD.sub(lambda m: m.group(0).replace('*', '').replace('_', ''), message.strip(), count=1)


def bound(step, message):
    """STEP's result in a final message its rule refused as it stands (a model that wrote its result inside other
    text, or a tool call written as text): the text after this step's last marker, or for a `ready` step its verdict
    at a line start, right after its marker or as `READY for step <id>`, never in quotes. None: no claim (the message
    is read as it is). False: a claim names another step, or the verdicts disagree or are negated; never a result."""
    sid = step['id']
    marks = marks_in(message)
    claims = [c for c in CLAIM.finditer(message) if not quoted(message, c.start(1))]
    named = claimed(message)
    if not named:
        return None
    if named != {sid}:
        return False
    if step.get('rule') != 'ready':  # a verdict key in the text the marker drops would be a second verdict
        if not marks or VERDICT_KEY.search(message, 0, marks[-1].start()):
            return False if marks else None
        return FENCE.sub('', message[marks[-1].end():].strip())
    if mixed(message):
        return False
    after = [TOKEN.match(message, m.end()) for m in marks]
    at = [v.start() for v in after if v] + [c.start(1) for c in claims]
    at = [a for a in at + [v.start(1) for v in AT_LINE.finditer(message)] if not quoted(message, a)]
    if not at:
        return None
    # The verdict and its paragraph: the first one written in an accepted place.
    body = re.split(rf"\n{_}*\n", message[min(at):], maxsplit=1)[0]
    if '</' in body:
        body = body.split('</', 1)[0]
    return re.sub(r"^(READY|BLOCKED)\**", r"\1", FENCE.sub('', body.strip()), count=1)
