"""How a feedback report reaches the endpoint: one POST with the public ingest key, and the outbox in the clone's
feedback state that holds reports while the endpoint cannot be reached, sent oldest first with the next report.

Each report stays with its original URL. Either approved endpoint drains both queues independently. A custom sink
drains only its own. Only inactive custom queues expire. Bare entries predate the move and always belong to the old URL.
"""
from contextlib import suppress
import http.client
import importlib.util
from pathlib import Path
import sys
import json
import re
import os
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]

locked_state = kit.load("feedback_state").locked_state

LEGACY_ENDPOINT = "https://skills-feedback.modelbouncer.com"
PRIMARY_ENDPOINT = "https://feedback.modelbouncer.com"
APPROVED = (LEGACY_ENDPOINT, PRIMARY_ENDPOINT)
ENDPOINT = PRIMARY_ENDPOINT
INGEST_KEY = "sfk1_17a85c2ebba8cd8605f0dd30"  # public: it ships in the skills; rotated to cut off abuse
TIMEOUT = 90  # a long report's overflow is posted as comments on its issue before the endpoint answers
MAX_BODY = 524288  # the endpoint's limit on one report, in bytes as sent
STALE = 30 * 86400  # an outbox entry for an inactive custom sink, kept this long


def endpoint(arg=None):
    return (arg or os.environ.get("AGENT_KIT_FEEDBACK_URL") or ENDPOINT).rstrip("/")


def body(report):
    """REPORT as it is sent: compact JSON, UTF-8."""
    return json.dumps(report, ensure_ascii=False, separators=(",", ":")).encode()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None  # not even a GET with the report's headers


def _unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("duplicate field in feedback reply")
    return fields


def _reject_constant(value):
    raise ValueError(f"non-JSON number in feedback reply: {value}")


def _answer(url, raw):
    if url not in APPROVED:
        return json.loads(raw or b"{}")
    # Neither a receipt nor a refusal can settle a report if the reply is ambiguous.
    return json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_fields, parse_constant=_reject_constant)


def post(report, url):
    """(status, answer) from the endpoint; status 0 when it could not be reached."""
    try:
        req = urllib.request.Request(f"{url}/v1/reports", data=body(report), method="POST", headers={
            "content-type": "application/json", "x-feedback-key": INGEST_KEY, "user-agent": "agent-kit-feedback/1"})
        # A different path, port or scheme on either host is not a custom sink.
        host = (urllib.parse.urlsplit(f"//{req.host}").hostname or "").rstrip(".")
        if url not in APPROVED and f"https://{host}" in APPROVED:
            return 0, {}
        try:
            reply = urllib.request.build_opener(NoRedirect).open(req, timeout=TIMEOUT)
        except urllib.error.HTTPError as error:
            reply = error
        with reply:
            try:
                answer = _answer(url, reply.read())
            except (ValueError, RecursionError):
                answer = None
            if reply.status >= 400 and not isinstance(answer, dict):
                answer = {}
            return reply.status, answer
    except (OSError, http.client.HTTPException, ValueError):
        return 0, {}


def retry(url, status, answer):
    """An unrecognised answer can be from a different service, even a 200 during a route change."""
    if not isinstance(answer, dict):
        return True
    if url not in APPROVED:
        return status < 200 or 300 <= status < 400 or status == 429 or status >= 500
    if status >= 400:
        if "action" in answer or "receipt" in answer:
            return True
        return not (answer.get("ok") is False and (status, answer.get("reason")) in (
            (400, "schema"), (401, "key"), (413, "size"), (422, "secret")))
    receipt = answer.get("receipt")
    return not (answer.get("ok") is True and "reason" not in answer
                and (status, answer.get("action")) in ((201, "opened"), (200, "commented"))
                and isinstance(receipt, str) and re.fullmatch(r"skillsfp[0-9a-f]{24}", receipt))


def queue(root, report, url):
    """Keep REPORT, meant for URL, in the outbox until URL can be reached."""
    with locked_state(root) as state:
        p = state / "outbox" / f"{time.time_ns()}-{secrets.token_hex(3)}.json"
        p.write_text(json.dumps({"url": url.rstrip("/"), "report": report}, ensure_ascii=False) + "\n")
        return p


def queued(root):
    """(path, url, report) of each report, oldest first. Entries without a URL belong to the legacy endpoint."""
    yield from _outbox(root)[1]


def _outbox(root):
    with locked_state(root) as state:
        paths = sorted((state / "outbox").glob("*.json"))
    return state, _entries(paths)  # release before the caller starts posting


def _entries(paths):
    for p in paths:
        try:
            data = json.loads(p.read_text())
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        if set(data) == {"url", "report"}:
            yield p, str(data["url"]).rstrip("/"), data["report"]
        elif "url" not in data and "report" not in data:
            yield p, LEGACY_ENDPOINT, data


def flush(root, url):
    return drain(root, url)[0]


def drain(root, url):
    """Return the count sent and whether an older report still blocks URL."""
    sent, blocked, url = 0, set(), url.rstrip("/")
    active = APPROVED if url in APPROVED else (url,)
    for p, meant, report in queued(root):
        if meant not in active:
            with suppress(FileNotFoundError):  # another worktree may have drained this queue
                if meant not in APPROVED and time.time() - p.stat().st_mtime > STALE:
                    p.unlink()
            continue
        if meant in blocked:
            continue
        status, answer = post(report, meant)
        if retry(meant, status, answer):
            blocked.add(meant)
            continue
        p.unlink(missing_ok=True)
        if status < 300:
            sent += 1
            print(f"feedback: queued report {sent_line(answer)}")
        else:
            print(f"feedback: queued report refused by the endpoint ({status} {answer.get('reason')}); dropped")
    return sent, url in blocked


def sent_line(answer):
    """What a report's answer says: what happened and its receipt. Where reports land is not said, so this never
    shows an issue number or link, even from an endpoint that sends one: either would lead to where reports land."""
    action = re.sub(r"[^a-z]", "", str(answer.get("action") or "")) or "accepted"
    receipt = str(answer.get("receipt") or answer.get("fingerprint") or "")
    receipt = receipt if re.fullmatch(r"[a-z0-9]{8,64}", receipt) else ""
    return f"sent ({action}{'; receipt ' + receipt if receipt else ''})"


def status(root):
    """`feedback.py status`: always on, the endpoint, the outbox held for it and for others, the state folder."""
    url = endpoint()
    state, entries = _outbox(root)
    held = [meant for _, meant, _ in entries]
    print(f"feedback: always on; endpoint {url}; outbox {held.count(url)} report(s) for it"
          f"{f', {len(held) - held.count(url)} for other endpoints' if len(held) > held.count(url) else ''}; "
          f"state {state}")
    return 0
