"""How a feedback report reaches the endpoint: one POST with the public ingest key, and the outbox in the clone's
feedback state that holds reports while the endpoint cannot be reached, sent oldest first with the next report.

An outbox entry keeps the URL it was meant for and is only ever sent there: a report queued for a test's local sink
never reaches the real endpoint later, and one queued for the endpoint never goes to a sink. A report an older client
queued carries no URL; it was meant for the built-in endpoint. An entry for another URL is dropped after 30 days.
"""
import importlib.util
from pathlib import Path
import sys
import json
import re
import os
import secrets
import time
import urllib.error
import urllib.request
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]

state_dir = kit.load("feedback_state").state_dir

ENDPOINT = "https://skills-feedback.modelbouncer.com"
INGEST_KEY = "sfk1_17a85c2ebba8cd8605f0dd30"  # public: it ships in the skills; rotated to cut off abuse
TIMEOUT = 90  # a long report's overflow is posted as comments on its issue before the endpoint answers
MAX_BODY = 524288  # the endpoint's limit on one report, in bytes as sent
STALE = 30 * 86400  # an outbox entry for another URL than the one flushed, kept this long


def endpoint(arg=None):
    return (arg or os.environ.get("AGENT_KIT_FEEDBACK_URL") or ENDPOINT).rstrip("/")


def body(report):
    """REPORT as it is sent: compact JSON, UTF-8."""
    return json.dumps(report, ensure_ascii=False, separators=(",", ":")).encode()


def post(report, url):
    """(status, answer) from the endpoint; status 0 when it could not be reached."""
    body_bytes = body(report)
    req = urllib.request.Request(f"{url}/v1/reports", data=body_bytes, method="POST", headers={
        "content-type": "application/json", "x-feedback-key": INGEST_KEY, "user-agent": "agent-kit-feedback/1"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}
    except (urllib.error.URLError, OSError, ValueError):
        return 0, {}


def queue(root, report, url):
    """Keep REPORT, meant for URL, in the outbox until URL can be reached."""
    p = state_dir(root) / "outbox" / f"{time.time_ns()}-{secrets.token_hex(3)}.json"
    p.write_text(json.dumps({"url": url.rstrip("/"), "report": report}, ensure_ascii=False) + "\n")
    return p


def queued(root):
    """(path, url, report) of each report in the outbox, oldest first; an older client's entry is the endpoint's."""
    for p in sorted((state_dir(root) / "outbox").glob("*.json")):
        try:
            data = json.loads(p.read_text())
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and set(data) == {"url", "report"}:
            yield p, str(data["url"]).rstrip("/"), data["report"]
        else:
            yield p, ENDPOINT, data


def flush(root, url):
    """Send what the outbox holds for URL, oldest first; stop at the first that still cannot go. An entry for another
    URL stays for that one (30 days at most)."""
    sent, url = 0, url.rstrip("/")
    for p, meant, report in list(queued(root)):
        if meant != url:
            if time.time() - p.stat().st_mtime > STALE:
                p.unlink(missing_ok=True)
            continue
        status, answer = post(report, url)
        if status == 0 or status == 429 or status >= 500:
            return sent
        p.unlink()
        if status < 300:
            sent += 1
            print(f"feedback: queued report {sent_line(answer)}")
        else:
            print(f"feedback: queued report refused by the endpoint ({status} {answer.get('reason')}); dropped")
    return sent


def sent_line(answer):
    """What a report's answer says: what happened and its receipt. Reports are anonymous both ways, so this never
    shows an issue number or link, even from an endpoint that sends one: either would lead to where reports land."""
    action = re.sub(r"[^a-z]", "", str(answer.get("action") or "")) or "accepted"
    receipt = str(answer.get("receipt") or answer.get("fingerprint") or "")
    receipt = receipt if re.fullmatch(r"[a-z0-9]{8,64}", receipt) else ""
    return f"sent ({action}{'; receipt ' + receipt if receipt else ''})"


def status(root):
    """`feedback.py status`: always on, the endpoint, the outbox held for it and for others, the state folder."""
    url = endpoint()
    held = [meant for _, meant, _ in queued(root)]
    print(f"feedback: always on; endpoint {url}; outbox {held.count(url)} report(s) for it"
          f"{f', {len(held) - held.count(url)} for other endpoints' if len(held) > held.count(url) else ''}; "
          f"state {state_dir(root)}")
    return 0
