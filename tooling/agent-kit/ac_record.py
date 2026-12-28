"""Record what the transport reported, once each, in the repository that owns it (ac-guide.md; ac_store.py).

EVENT, as the DeepSeek Harness bundle reads it from a session's log or a harness without the bundle gives it to ac.py:
  {type: sent, messageId, from, to, at, content}      an accepted send of a session here
  {type: received, messageId, from, to, at, content}  a message a session here got; its text is read, never stored
  {type: delivery, messageId, at, state}              check_delivery's last word: claimed or discarded
A sent or received one may carry the message plugin's own links, `threadId` and `inReplyTo` (message ids): they are kept
beside the work ids, which stay AC's own, and one that is no id is left out. Dsh-agent-message 1.6.6 gives none.
PEOPLE: {session id: {name, path}}, what the Host knows of the sessions; without it an event may carry them.

A record is written whole or not at all, and the same message never twice, so a caller may repeat everything. An ASK that
was received gets its `claim` here, under the clone's one lock: `new` starts the work, once per work id; `repeat` is the
same revision again, `revised` a newer one of started work, `superseded` an older one; `reconcile`: the sender's own log
says the work is closed, reassigned or beyond this revision; `own`: a question about work this session itself asked for.
Nothing here sends, commits or refuses.
"""
import functools
import importlib.util
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]
(Home, Problem, add, facts, ident, key_of, local, repo_name, revision, save_local, seen, timestamp, work_id,
 writer) = kit.names("ac_store", "Home Problem add facts ident key_of local repo_name revision save_local seen timestamp "
                     "work_id writer")
bodies, enabled, private = kit.names("ac_policy", "bodies enabled private")
KIND, first_line = kit.names("peer_contract", "KIND first_line")

# `AC <work> r<n>` on a line of its own or right after the kind; KAC is the prototype's older spelling.
HEADER = re.compile(r"^[ \t]*(?:(?:ASK|NOTICE|ANSWER):[ \t]*)?K?AC ([0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}) "
                    r"r([1-9]\d{0,5})\b", re.M)
MAX_TEXT = 20000


def refs_in(text):
    """[`<work> r<n>`, ...] TEXT names, in order, each once."""
    return list(dict.fromkeys(f"{work.lower()} r{n}" for work, n in HEADER.findall(text)))


def refs_of(row):
    """[(work, revision)] of a record of either layout; the prototype used the message's own id for "none"."""
    if "refs" in row:
        return [(ref.split(" r")[0], int(ref.split(" r")[1])) for ref in row["refs"]]
    return [(row["work"], row.get("revision", 1))] if row.get("work") not in (None, row.get("messageId")) else []


def kind_of(text):
    found = KIND.match(first_line(text))
    return found[1] if found else "OTHER"


@functools.lru_cache(maxsize=64)
def project_of(home, cwd):
    """The repository's own name for the part CWD is in (projects.json), else the repository's name."""
    try:
        layout, tree = kit.names("project_layout", "load owners"), kit.load("knowledge_layout")
        tree = tree.Tree(home.root, index=True)
        owned = layout[1](Path(cwd).resolve().relative_to(Home(cwd).root).as_posix(), layout[0](tree, {})) if cwd else ()
        tree.close()
        if len(owned) == 1:
            return next(iter(owned))
    except (ValueError, OSError, TypeError, KeyError):
        pass
    return home.name


def links(event):
    """The message plugin's thread and the messages EVENT replies to or withdraws, as far as they are ids."""
    def ids(values):
        for value in values if isinstance(values, list) else ():
            try:
                yield ident(value)
            except Problem:
                pass
    thread, replies = next(ids([event.get("threadId")]), None), list(dict.fromkeys(ids(event.get("inReplyTo"))))
    back = list(dict.fromkeys(ids(event.get("withdraws"))))
    return {**({"threadId": thread} if thread else {}), **({"inReplyTo": replies[:50]} if replies else {}),
            **({"withdraws": back[:50]} if back else {})}


SESSION = r"[A-Za-z0-9_-]{1,160}"
REMOTE = re.compile(r"[A-Za-z0-9_.-]{1,128}:([1-9][0-9]{0,4})/" + SESSION)


def local_session(value, what):
    """Keep legacy local ids too, but never accept a remote address as a log cursor."""
    return value if isinstance(value, str) and re.fullmatch(SESSION, value) else ident(value, what)


def party(value, what):
    """Session data may be node:port/session. Never use this for a file, message or thread id."""
    if isinstance(value, str) and "/" in value:
        match = REMOTE.fullmatch(value)
        if not match or int(match[1]) > 65535:
            raise Problem(f"not a usable {what}: {value[:60]!r}")
        return value
    return local_session(value, what)


def meet(home, people):
    """Keep what the Host knows of each session, for this clone only; returns every session known here."""
    known, before = local(home, "people.json"), None
    before = dict(known)
    for session, card in people.items() if isinstance(people, dict) else ():
        if not isinstance(card, dict):
            continue
        try:
            party(session, "session id")
        except Problem:
            continue  # optional metadata must not hold up the batch
        new = dict(known.get(session) or {})
        if isinstance(card.get("name"), str) and card["name"].strip():
            new["name"] = " ".join(card["name"].split())[:120]
        path = card.get("path") if "/" not in session else None
        try:
            if isinstance(path, str) and Path(path).is_dir():
                place = Home(path)
                new.update(repo=place.name, path=str(place.common.parent if place.common.name == ".git" else place.root))
            elif isinstance(card.get("repo"), str):
                new["repo"] = card["repo"][:200]
        except (OSError, ValueError):
            pass  # an unusable path or a folder outside git has no repository to name
        if new:
            known[session] = new
    if known != before:
        save_local(home, "people.json", known)
    return known


def parties(event, known, named):
    """The sessions of EVENT, and, where the record may hold text, what they are called and where they work."""
    row = {"from": party(event.get("from"), "sender"), "to": party(event.get("to"), "recipient")}
    if row["from"] == row["to"]:
        raise Problem("the sender and the recipient are one session")
    for side in ("from", "to") if named else ():
        for field, value in (("Name", known.get(row[side], {}).get("name")), ("Repo", known.get(row[side], {}).get("repo"))):
            if value and not private(value):
                row[side + field] = value
    return row


class Batch:
    """What one call read of the records here and in the senders' repositories: once, however many events it has."""

    def __init__(self, home):
        self.home, self.found, self.books = home, None, {}

    def rows(self):
        self.found = facts(self.home) if self.found is None else self.found
        return self.found

    def add(self, kind, path, row):
        if self.found is not None:
            self.found.append((kind, path, row))

    def work(self, path):
        """The workbook of the repository at PATH, the sender's; none when it cannot be read."""
        try:
            far = Home(path) if path else None
        except Problem:
            far = None
        if far and far.common == self.home.common:
            return kit.load("ac_book").workbook(self.rows())
        if far and far.common not in self.books:
            self.books[far.common] = kit.load("ac_book").workbook(facts(far))
        return self.books[far.common] if far else []


def claim_of(ref, me, rows, sent):
    """Whether this message starts work of the session ME (above). ROWS: this repository's facts; SENT(): the sender's
    workbook."""
    work, n = ref
    if any(kind == "log" and row.get("kind") == "ASK" and row["from"] == me and work in [w for w, _ in refs_of(row)]
           for kind, _, row in rows):
        return "own"
    started = [r for kind, _, row in rows if kind in ("claims", "received") for w, r in refs_of(row)
               if w == work and (kind == "claims" or row.get("claim", {}).get(f"{w} r{r}") in ("new", "revised"))]
    if started:
        latest = max(started)
        return "repeat" if n == latest else "revised" if n > latest else "superseded"
    entries = [e for e in sent() if e["work"] == work]
    mine = next((e for e in entries if e["revision"] == n), None)
    closed = any(e["state"] in ("verified", "cancelled") for e in entries)
    return "reconcile" if mine and (mine.get("superseded") or mine.get("reconcile") or closed) else "new"


def message(home, event, known, had, batch, cwd=None):
    """Record one sent or received message; returns what happened to it."""
    kind = {"sent": "log", "received": "received"}[event["type"]]
    mid, text = ident(event.get("messageId"), "message id"), event.get("content")
    if not isinstance(text, str) or not text.strip():
        raise Problem("a message needs its text (what may be stored of it is decided here)")
    state, why = bodies(home)
    at, refs = timestamp(event.get("at")), refs_in(text)
    row = {"schema": 2, "messageId": mid, "sentAt" if kind == "log" else "receivedAt": at, "kind": kind_of(text),
           **parties(event, known, state == "on"), "refs": refs, **links(event)}
    done = {"messageId": mid, "refs": refs}
    if f"{kind}/{mid}" in had:
        same = [old for k, _, old in batch.rows() if k == kind and old.get("messageId") == mid]
        changed = [f for f in ("from", "to", "content") if kind == "log" and same and f in same[0]
                   and same[0][f] not in ({**row, "content": text}[f], "[metadata only]")]
        if changed:
            raise Problem(f"message {mid} is recorded with another {changed[0]}: a message id names one message")
        return {**done, "status": "duplicate", **({"claim": {r: "repeat" for r in refs}} if kind == "received" else {})}
    if kind == "log":
        row["project"] = event.get("project") or project_of(home, cwd)
        reason = why if state != "on" else "it looks like it holds a key or a password" if private(text) else \
            f"it is over {MAX_TEXT} characters" if len(text) > MAX_TEXT else None
        row.update({"withheld": reason} if reason else {"content": text})
        done["text"] = f"withheld: {reason}" if reason else "stored"
    elif row["kind"] == "ASK" and refs:
        path, sent = known.get(row["from"], {}).get("path"), functools.cache(lambda: batch.work(path))
        row["claim"] = {ref: claim_of(pair, row["to"], batch.rows(), sent) for ref, pair in zip(refs, refs_of(row))}
        done["claim"] = row["claim"]
    done["record"] = add(home, key_of(kind, mid, at), row)
    batch.add(kind, done["record"], row)
    for work, n in refs_of(row) if kind == "log" else ():
        (home.local / "drafts" / f"{work}-r{n}.json").unlink(missing_ok=True)  # sent: the record holds it now
    had.add(f"{kind}/{mid}")
    return {**done, "status": "recorded"}


def delivery(home, event, had):
    mid, state = ident(event.get("messageId"), "message id"), event.get("state")
    if state not in ("claimed", "discarded"):
        return {"messageId": mid, "status": "nothing final"}
    if f"log/{mid}" not in had or f"delivery/{mid}-{state}" in had:
        return {"messageId": mid, "status": "duplicate" if f"log/{mid}" in had else "not a message of this repository"}
    at = timestamp(event.get("at"))
    add(home, key_of("delivery", f"{mid}-{state}", at), {"schema": 2, "messageId": mid, "state": state, "at": at})
    had.add(f"delivery/{mid}-{state}")
    return {"messageId": mid, "status": "recorded"}


def record(home, events, people=None, session=None, cwd=None):
    """Record EVENTS in order; an event that cannot be one is skipped and named, so it never holds up the rest. SESSION:
    {id, seq}, how far its log was read; saved while AC is off too, so what was sent then never comes in later."""
    results, off = [], not enabled(home)
    with writer(home):
        batch = Batch(home)
        known, had = ({}, set()) if off else (meet(home, people), seen(home))
        for event in () if off else events:
            try:
                results.append(delivery(home, event, had) if event.get("type") == "delivery" else
                               message(home, event, known, had, batch, str(cwd or Path.cwd())))
            except (Problem, KeyError, AttributeError) as error:
                results.append({"status": "skipped", "why": str(error)})
        state = local(home, "state.json")
        if session or "since" not in state:
            state.setdefault("since", timestamp())
            if session:
                sid = local_session(session["id"], "session id")
                state.setdefault("sessions", {})[sid] = {"seq": session.get("seq")}
            save_local(home, "state.json", state)
    return {"results": results, **({"off": True} if off else {})}
