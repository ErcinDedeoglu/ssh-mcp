"""How a DSH step ends: its result checked by its rule, its tokens from the Host's meter, and its record closed.

A step's result is its final message (a leading `STEP <id>` taken off) plus its result file when it has one, checked
by the step's rule: `reply` (any message but one that opens with a tool call written as text), `judge` (one JSON object
with "verdict"), `json:<key>,<key>` (one leading JSON object holding every named key, a string one not blank, and no
tool call written as text anywhere), `ready` (the first line starts with READY or BLOCKED, and no other or negated
verdict anywhere). A message its rule refuses as it stands is read for
this step's marker or verdict later in it (`bound`). Before that, a step with a memory folder is asked once to write
what it learned there. A refused result says why; the DENIALS-th refusal records the step failed. Only the Host
that issued a step completes it (`activation_result`), never model-authored text.

Tokens: each step's `tokens_meter`, the input (cache reads and writes included) plus output tokens the DSH Host counted
for its agent, summed over the step and its child steps. A step the Host could not meter leaves the total unknown,
never zero. A record from before 3.7 carries a USD `meter` and `cost` instead; reports show those as legacy.
"""

import importlib.util
import json
import os
import secrets
import socket
from pathlib import Path
import re
import sys
import time

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]
ns = kit.load("nested_steps")
v = kit.load("step_verdicts")

VERDICT = re.compile(r"\{.*\"verdict\"\s*:\s*\"(approve|reject)\".*\}", re.S)
JSON_RULE = re.compile(r"json:([a-z]+(?:,[a-z]+){0,7})")
OPEN_FENCE = re.compile(r"```(?:json)?[ \t]*\n")
TEXT_CALL = re.compile(r"<(?:invoke|parameter|function_calls|send_message|tool_call)\b", re.I)


def _fleet():
    try:
        spec = importlib.util.spec_from_file_location("agent_kit_fleet_store", Path(__file__).with_name("fleet_store.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception:  # noqa: BLE001 - telemetry never blocks a step
        return None


def _note_format(d, step, reason, message, fixed=None):
    """Record a refused hand-back's fixed code, model and route (never its text) and the retry outcome."""
    mod = _fleet()
    if mod is None:
        return None
    route = step.get("route") or {}
    code = mod.refusal_code(step.get("rule"), f"{reason or ''} {step.get('refused') or ''}", message or "")
    mod.record(d, "format_error", {"step": step.get("id"), "model": route.get("model"), "provider": route.get("provider"),
                                   "effort": route.get("reasoningEffort"), "code": code, "fixed": fixed})
    return code


def rule_ok(rule):
    """Whether RULE is a result rule a step may carry."""
    return rule in ('reply', 'ready', 'judge') or (isinstance(rule, str) and JSON_RULE.fullmatch(rule) is not None)


def required(rule):
    """The keys a `json:<keys>` RULE asks for, else None."""
    found = JSON_RULE.fullmatch(rule) if isinstance(rule, str) else None
    return found.group(1).split(',') if found else None


# What each key of a `json:` rule holds: a non-empty string, a list (of strings for `reasons`), or any JSON value.
TEXT_KEYS = {'reason', 'verdict', 'text'}
LIST_KEYS = {'reasons': str, 'changes': None}


def _typed(key, value):
    if key in TEXT_KEYS:
        return isinstance(value, str) and bool(value.strip())
    if key in LIST_KEYS:
        kind = LIST_KEYS[key]
        return isinstance(value, list) and (kind is None or all(isinstance(v, kind) and v.strip() for v in value))
    return value is not None


def json_reply(keys, message):
    """Why MESSAGE is not one leading JSON object (bare or in one fence) holding every one of KEYS, each of its type
    (TEXT_KEYS non-empty strings, LIST_KEYS lists), else None. A tool call written as text OUTSIDE the object refuses it
    (the step wrote a call instead of making it); inside a string value it is the reply's own content."""
    shape = '{' + ', '.join(f'"{k}": ...' for k in keys) + '}'
    text = message.strip()
    fence = OPEN_FENCE.match(text)
    body = text[fence.end():] if fence else text
    try:
        value, end = json.JSONDecoder(parse_constant=int).raw_decode(body)  # int: NaN is no JSON
    except ValueError:
        value, end = None, 0
    if not isinstance(value, dict):
        if TEXT_CALL.search(message):
            return f'never write a tool call as text (call a tool you have as a tool); end with one JSON object and nothing else: {shape}'
        return f'end with one JSON object and nothing else: {shape}'
    if TEXT_CALL.search(body[end:]):
        return f'never write a tool call as text (call a tool you have as a tool); end with one JSON object and nothing else: {shape}'
    if '```' in re.sub(r'\A\s*```' if fence else r'\A', '', body[end:], count=1):  # as reply.js reads it (G979)
        return f'a second code block follows your JSON object; end with one JSON object and nothing else: {shape}'
    wrong = [k for k in keys if k not in value or not _typed(k, value[k])]
    return f'your JSON object lacks {", ".join(wrong)} (or holds the wrong type): {shape}' if wrong else None


def authorize_supervisor(directory, owner, role, job, parent, route, receipt_hash, options):
    """Consume the job offer once under the caller's clone lock, before issuing its supervisor."""
    path = directory.parent / 'dsh-jobs/current.json'
    if path.is_symlink() or not path.is_file():
        raise ValueError('missing job claim')
    row = json.loads(path.read_bytes())
    expected = {'kit-upgrade': ('agent-kit', 'kit-upgrader'), 'foundry-replay': ('agent-kit:foundry', 'kit-foundry-supervisor'),
                'foundry-optimize': ('agent-kit:foundry', 'kit-foundry-supervisor')}
    if (expected.get(row['command']) != (owner, role) or row['job'] != job or row['session'] != parent
            or row.get('route') != route or row['status'] != 'running' or row.get('issued')
            or row['host_node'] != socket.gethostname() or row['host_pid'] != os.getppid()
            or time.time() - row['started'] > 120 or not options.get('tools_read_only') or options.get('result_file')
            or not secrets.compare_digest(row['receipt_hash'], receipt_hash)):
        raise ValueError('invalid or spent supervisor claim')
    ns._write(path, dict(row, issued=True))


def spent(d, step, own=False):
    """(tokens or None, models) of STEP's agent and its child steps' agents so far (OWN: its agent's alone)."""
    used, models = 0, set()
    todo = [step]
    while todo:
        s = todo.pop()
        if s.get('ran_model'):
            models.add(s['ran_model'])
        if s.get('agent_id'):
            count = s.get('tokens_meter')
            used = None if used is None or count is None else used + count
        todo += [] if own else ns.children(d, s["id"])
    return used, sorted(models)


def checked(step, message):
    """Why STEP's hand-back MESSAGE is not its result yet, else None."""
    if not message.strip():
        return "your hand-back is empty: end with your result"
    if step.get("result_file") and not Path(step["result_file"]).is_file():
        return f"your result file {step['result_file']} is missing: write it, then hand back"
    if step.get("rule") == "judge" and (not VERDICT.search(message) or len(v.VERDICT_KEY.findall(message)) > 1):
        return 'end with one JSON object and nothing else: {"verdict": "approve" | "reject", "reasons": ["..."]}'
    keys = required(step.get("rule"))
    if keys:
        return json_reply(keys, message)
    if step.get("rule", "reply") == "reply" and TEXT_CALL.match(message.lstrip()):
        return "you wrote a tool call as text: call a tool you have as a tool, never as text; end with your result"
    if step.get("rule") == "ready" and not v.LEAD.match(message):
        return "your final message's first line starts with READY (your commit is in your tree) or BLOCKED: <why>"
    return v.leading(message) if step.get("rule") == "ready" else None


def finish(d, step, status, message=None, why=None):
    """STEP ended: its result, its tokens with its children's (`tokens`) and its agent's alone (`own_tokens`). A child
    step it issued and never started is stopped with it."""
    used, models = spent(d, step)
    own, _ = spent(d, step, own=True)
    step.update(status=status, message=message, why=why, tokens=used, own_tokens=own, models=models, t_end=time.time())
    if used is None:
        step["budget_note"] = "tokens unknown: " + unknown_tokens(d, step)
    ns.save(d, step)
    for c in ns.children(d, step["id"]):
        if c.get("status") == "issued":
            ns.update(d, c["id"], status="stopped", why=f"its parent step {step['id']} ended before starting it")


def activation_result(d, step_id, child_id, outcome, message):
    """Accept a managed activation from its Host, never rebind from model-authored text.

    The issuer serializes events for a step. A reason refuses this submission; otherwise
    read the persisted status (a recorded failure is not a successful result).
    """
    if not isinstance(step_id, str) or not re.fullmatch(r's-[0-9a-f]{8}', step_id):
        return 'invalid step id'
    step = ns.load(d, step_id)
    if (not step or step.get('runtime') != 'dsh' or step.get('id') != step_id or not child_id
            or step.get('agent_id') != child_id or step.get('status') not in ('running', 'stopping')):
        return 'activation is not bound to a live step'
    if outcome != 'completed':
        status = 'stopped' if outcome == 'aborted' or step['status'] == 'stopping' else 'failed'
        finish(d, step, status, why=step.get('why') or f'activation ended: {outcome}')
        return None
    if not isinstance(message, str):
        return 'expected a text result'
    mark = v.MARKED.match(message) or ns.STEP_MARK.match(message)
    if (mark and mark.group(1) != step_id) or v.claimed(message) - {step_id}:
        return 'result names a different step'
    if step.get('rule') == 'judge':  # the whole message, never the text after a marker alone
        message = v.judged(message)
        if message is None:
            return ('a judge hands back one JSON object with a "verdict" key and a "reasons" list, and no wording '
                    'against that verdict')
    elif mark:
        message = v.plain(message[mark.end():]) if step.get('rule') == 'ready' else message[mark.end():]
    else:  # a ready step that leads with its verdict is read as it stands (step_verdicts.leading)
        lead = step.get('rule') == 'ready' and checked(step, message) is None
        found = None if lead else v.bound(step, message)
        if found is False:
            return 'result names a different step, or its verdicts disagree, are negated or asked'
        message = v.plain(found if isinstance(found, str) else message)
    return complete(d, step, message)

def unread(step, message, replies=None, tool_calls=None):
    """Why a DSH activation's final MESSAGE gave STEP no result, from the text and the Host's counts."""
    parts = [f"no final message beginning STEP {step['id']} with a result its rule ({step.get('rule')}) accepts"]
    if isinstance(message, str) and TEXT_CALL.search(message):
        parts.append('the agent wrote a tool call as text instead of ending with its result')
    if replies == 0:
        parts.append('the step ended before any model reply')
    elif tool_calls == 0:
        parts.append('the step made no tool call and ended without a result')
    return '; '.join(parts)

def unknown_tokens(d, step):
    """Why STEP's tokens (with its child steps') are unknown: a step whose replies the Host could not count."""
    why, todo = [], [step]
    while todo:
        s = todo.pop()
        if s.get('agent_id') and s.get('tokens_meter') is None:
            why.append(f"step {s['id']} made no metered model request")
        todo += ns.children(d, s['id'])
    return ', '.join(dict.fromkeys(why)) or 'not metered'

def complete(d, step, message):
    """Shared completion policy after adapter-specific identity checks. Return a retry reason or None."""
    body = ns.STEP_MARK.sub("", message, count=1).strip()
    if step["status"] == "stopping":
        finish(d, step, "stopped", body, step.get("why"))
        return None
    if time.time() > step["deadline"]:
        finish(d, step, "failed", body, "time limit reached")
        return None
    if step.get("reflect") and not step.get("reflected"):
        step["reflected"] = True
        ns.save(d, step)
        return (f"before you hand back: write what this run taught you into {step['reflect']} (your memory, "
                "in your run tree), then hand back again with the same final message")
    why = checked(step, body)
    if why is None:
        finish(d, step, "done", body)
        return None
    step["attempts"] = int(step.get("attempts") or 0) + 1
    if step["attempts"] >= ns.DENIALS:
        finish(d, step, "failed", body, f"hand-back refused {step['attempts']} times: {why}")
        return None
    ns.save(d, step)
    return why

def contract(sid, rule):
    """How a managed step's agent hands back: the Host reads its final message, nothing else. A model told to message
    its parent wrote that tool call as text and never began its message with the marker (an upgrade failed so)."""
    first = {'ready': 'then READY or BLOCKED: <why> on that line',
             'judge': 'then one JSON object, the only verdict in that final message: no other approve or reject wording'
             }.get(rule, 'then your answer')
    if required(rule):
        first = 'then one JSON object with the keys ' + ', '.join(required(rule)) + ' and nothing else'
    return (f'How you hand back: end your turn with one final message that begins with `STEP {sid}`, {first}. '
            'That final message is your whole result: the Host delivers it to whoever started you. Use only the tools '
            'this step lists (none unless named here), call them as tools and never write a tool call as text; your '
            'working directory is your scratch folder. Do not use send_message, list_agents or any other tool to report.')

def final(d, sid, child, outcome, event):
    """A DSH activation's hand-back. A first refused final message gets one more turn (`retry`: the Host sends the
    reason back to the same activation, within the step's deadline and budget); a second ends the step failed, naming
    both reasons."""
    message = event.get('message', '')
    reason = activation_result(d, sid, child, outcome, message)
    s = ns.load(d, sid)
    fixed = (None if (reason is not None and not s.get('refused')) else (s['status'] == 'done' and reason is None))
    code = _note_format(d, s, reason, message, fixed) if (reason is not None or s.get('refused')) else None
    if code:
        ns.update(d, sid, refusal_code=code, **({"retry_fixed": s['status'] == 'done'} if reason is None else {}))
    if reason is not None and s['status'] in ('running', 'stopping') and s['agent_id'] == child:
        counts = {k: event[k] if type(event.get(k)) is int else None for k in ('replies', 'tool_calls')}
        why = f"{unread(s, message, **counts)} ({reason})"
        if event.get('retry') is True and not s.get('refused') and s['status'] == 'running' and time.time() < s['deadline']:
            ns.update(d, sid, refused=why[:600])
            return {'status': 'retry', 'reason': reason, 'message': None, 'why': why[:600]}
        why = f"refused twice: first {s['refused']}; then {why}" if s.get('refused') else f"hand-back refused once: {why}"
        finish(d, s, 'failed', why=why[:1200])
        s = ns.load(d, sid)
    done = s['status'] == 'done'
    return {'status': s['status'], 'reason': reason, 'message': s['message'] if done else None,
            'why': None if done else s.get('why')}

def abandon(d, s, event, why, number):
    """The Host ended a step without a result: record WHY, with the Host's token reading (0 for a step that never replied)."""
    if s['status'] != 'issued' and s.get('tokens_meter') is None and event.get('tokens') is not None:
        s = ns.update(d, s['id'], tokens_meter=number(event['tokens']))
    finish(d, s, 'failed', why=why)
