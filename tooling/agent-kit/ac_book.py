"""What an AC repository's records add up to (ac-guide.md): the workbook, the inbox and the phonebook. All of it is worked
out from the records each time, so no second copy can go stale, and a repeated or late message changes nothing twice.

  workbook(rows)   the work sessions here asked others for: one entry per work id and revision
  inbox(rows)      the ASKs sessions here received, with each one's claim and whether it was answered
  phonebook(rows, local)   every session met: id, name, repository, role, what it was last written about

An answer belongs to the message it replies to (`inReplyTo`), else to the work id and revision it names. One with neither
is matched to the newest open ASK between the same two sessions, and says `guess: true`. A question its asker took back
(`withdraws`) is `withdrawn`, unless it was answered or asked again. The last word on work is its outcome: verified and cancelled close it.
"""
import importlib.util
from pathlib import Path
import sys

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]
Problem = kit.load("ac_store").Problem

STATES = ("blocked", "unknown", "reported", "verified", "cancelled")
FINAL = {"verified", "cancelled"}


def refs_of(row):
    return kit.load("ac_record").refs_of(row)  # loaded late: ac_record asks workbook() about a sender's work


def when(row):
    return row.get("sentAt") or row.get("receivedAt") or row.get("at") or row.get("created") or ""


def subject(row):
    text = row.get("content")
    return text.strip().splitlines()[0][:160] if text and text != "[metadata only]" else ""


def text_of(row):
    text = row.get("content")
    return None if text == "[metadata only]" else text


def old_workbook(rows):
    """The prototype's entries: {(work, revision): {assignment, receipt, history}}."""
    found = {}
    for kind, path, row in rows:
        if kind == "workbook":
            work, folder, name = path.split("/")[-3:]
            entry = found.setdefault((work, int(folder.lstrip("r"))), {"history": {}})
            if name.startswith("status-"):
                entry["history"][name] = row
            else:
                entry[name[:-5]] = row
    return found


def entry_for(key, asks, old, drafts):
    """One entry before its answers: the first message sent is the assignment, a later one a repeat or a conflict."""
    work, n = key
    asks = sorted(asks, key=lambda r: (r["messageId"] != old.get("receipt", {}).get("messageId"), when(r), r["messageId"]))
    first = asks[0] if asks else {}
    base = first or old.get("assignment") or drafts.get(key, {})
    entry = {"work": work, "revision": n, "from": base.get("from"), "to": base.get("to"), "project": base.get("project"),
             "at": when(base), "messageId": first.get("messageId"), "subject": subject(first), "state": "sent" if first else "reserved",
             "answers": [], "history": [old["history"][k] for k in sorted(old.get("history", {}))]}
    for other in asks[1:]:
        same = other["to"] == first["to"] and (None in (text_of(other), text_of(first)) or text_of(other) == text_of(first))
        entry.setdefault("repeats" if same else "conflicts", []).append(other["messageId"])
    return entry


def meant(row, requests):
    """The [(work, revision)] an ANSWER is for. REQUESTS: {message id: [(work, revision)]}. The messages it replies to come
    first, each whole unless the answer names some of its work ids; without one known here, the work ids it names."""
    named, linked = refs_of(row), []
    for message in row.get("inReplyTo", []):
        held = requests.get(message, [])
        linked += [key for key in held if key in named] or held
    return list(dict.fromkeys(linked or named))


def answers(entries, rows, requests):
    """Give each ANSWER to the entries it is meant for, or, when it says nothing, to the newest open one between the two."""
    loose, had = [], set()
    for kind, path, row in rows:
        if kind not in ("log", "received") or row.get("kind") != "ANSWER" or row["messageId"] in had:
            continue
        had.add(row["messageId"])
        said = {"messageId": row["messageId"], "from": row["from"], "at": when(row), "record": path, "subject": subject(row)}
        if not refs_of(row) and not row.get("inReplyTo"):
            loose.append((row, said))
        for key in meant(row, requests):
            if key in entries:
                entries[key]["answers"].append(said if row["from"] == entries[key]["to"] else {**said, "other": True})
    for row, said in sorted(loose, key=lambda pair: when(pair[0])):
        open_ = [e for e in entries.values() if (e["to"], e["from"]) == (row["from"], row["to"]) and e["messageId"]
                 and e["at"] <= when(row) and not e["answers"]]
        if open_:
            max(open_, key=lambda e: e["at"])["answers"].append({**said, "guess": True})


def taken_back(rows):
    """{(message id, asker)} of the questions their own asker withdrew."""
    return {(message, row.get("from")) for kind, _, row in rows if kind in ("log", "received") for message in row.get("withdraws", [])}


def workbook(rows, drafts=None):
    asks, delivered, said = {}, {}, {}
    taken = {(work, row.get("to")) for kind, _, row in rows if kind == "received"
             for work, n in refs_of(row) if row.get("claim", {}).get(f"{work} r{n}", "own") != "own"}
    for kind, _, row in rows:
        if kind == "log" and row.get("kind") == "ASK":
            # A question back about work this session was given is not that work handed on.
            for key in [r for r in refs_of(row) if (r[0], row["from"]) not in taken] or [(row["messageId"], 1)]:
                asks.setdefault(key, []).append(row)
        elif kind == "delivery":
            delivered[row["messageId"]] = row["state"]
        elif kind == "work":
            said.setdefault((row["work"], row["revision"]), []).append(row)
    old, drafts = old_workbook(rows), drafts or {}
    entries = {key: entry_for(key, asks.get(key, []), old.get(key, {}), drafts)
               for key in sorted({*asks, *old, *drafts})}
    requests = {}
    for key, sent in asks.items():
        for row in sent:
            requests.setdefault(row["messageId"], []).append(key)
    answers(entries, rows, requests)
    back = taken_back(rows)
    for key, entry in entries.items():
        entry["history"] += sorted(said.get(key, []), key=when)
        direct = [a for a in entry["answers"] if not a.get("other")]
        if entry["messageId"] in delivered:
            entry["delivery"] = delivered[entry["messageId"]]
        if entry["history"]:
            closed = [h["state"] for h in entry["history"] if h["state"] in FINAL]  # another clone may write on after that
            entry["state"] = closed[0] if closed else entry["history"][-1]["state"]
            if len(set(closed)) > 1:
                entry["reconcile"] = "two clones closed it differently: " + " and ".join(dict.fromkeys(closed))
        elif direct:
            entry["state"] = "answered" if any(not a.get("guess") for a in direct) else "answered?"
        elif asks.get(key) and all((row["messageId"], row["from"]) in back for row in asks[key]):
            entry["state"] = "withdrawn"
    settle(entries)
    return sorted(entries.values(), key=lambda e: (e["at"], e["work"], e["revision"]), reverse=True)


def settle(entries):
    """Which revision of a work id holds: a newer one replaces an older, except one sent to somebody else or after the
    work was closed. That one stays visible with `reconcile`: look at what was done before asking again."""
    current = {}
    for (work, _), entry in sorted(entries.items()):
        held = current.get(work)
        if held and entry["to"] != held["to"]:
            entry["reconcile"] = f"revision {held['revision']} is with another session"
        elif held and held["state"] in FINAL and entry["at"] > next(when(h) for h in held["history"] if h["state"] in FINAL):
            entry["reconcile"] = f"revision {held['revision']} was already {held['state']}"
        else:
            if held:
                held["superseded"] = True
            current[work] = entry
        if entry.get("conflicts"):
            entry.setdefault("reconcile", "the same revision was sent with another text or to another session")


def current(entries, work):
    """The entry of WORK that holds now."""
    held = [e for e in entries if e["work"] == work and not e.get("superseded") and
            not str(e.get("reconcile", "")).startswith("revision")]
    if not held:
        raise Problem(f"no work {work} was asked for from here")
    return held[0]


def inbox(rows):
    requests = {row["messageId"]: refs_of(row) or [(row["messageId"], 1)] for kind, _, row in rows
                if kind == "received" and row.get("kind") == "ASK"}
    replied = {key for kind, _, row in rows if kind == "log" and row.get("kind") == "ANSWER" for key in meant(row, requests)}
    found, claimed, back = [], {}, taken_back(rows)
    for _, path, row in sorted((r for r in rows if r[0] == "received" and r[2].get("kind") == "ASK"), key=lambda r: when(r[2])):
        claim = dict(row.get("claim", {}))
        for ref in [r for r, state in claim.items() if state == "new"]:
            first = claimed.setdefault(ref.split(" ")[0], row["messageId"])
            claim[ref] = "new" if first == row["messageId"] else "repeat"  # two clones, one work: the first holds
        found.append({"messageId": row["messageId"], "at": when(row), "from": row["from"], "to": row["to"], "claim": claim,
                      "fromName": row.get("fromName"), "answered": all(key in replied for key in requests[row["messageId"]]),
                      **({"withdrawn": True} if (row["messageId"], row["from"]) in back else {}), "record": path})
    return found[::-1]


def phonebook(rows, known=None):
    """{session: card}. Later messages rename a session; a role an agent wrote down stays until another one is."""
    cards = {}

    def card(session):
        return cards.setdefault(session, {"id": session, "name": "", "repo": "", "role": "", "last": "", "about": []})
    for kind, _, row in sorted(rows, key=lambda r: when(r[2])):
        if kind in ("log", "received") and row.get("from") and row.get("to"):
            for side in ("from", "to"):
                mine = card(row[side])
                mine["name"], mine["repo"] = row.get(side + "Name") or mine["name"], row.get(side + "Repo") or mine["repo"]
                mine["last"] = max(mine["last"], when(row))
            if subject(row):
                card(row["to"])["about"].append(subject(row))
        elif kind in ("phonebook", "people") and row.get("id"):
            card(row["id"]).update({k: row[k] for k in ("name", "repo", "role") if row.get(k)})
    for session, extra in (known or {}).items():
        card(session).update({k: v for k, v in extra.items() if k in ("name", "repo", "role", "path") and v})
    for mine in cards.values():
        mine["about"] = mine["about"][-5:]
    return cards


def resolve(cards, who):
    """The session WHO means: its id, or a name or repository only one session here has."""
    if who in cards or who.startswith("session-"):
        return who
    for field in ("name", "repo"):
        hits = [c["id"] for c in cards.values() if c[field].casefold() == who.casefold()]
        if len(hits) == 1:
            return hits[0]
        if hits:
            raise Problem(f"{who!r} is {len(hits)} sessions, use an id: {', '.join(sorted(hits)[:8])}")
    raise Problem(f"no session {who!r} in the phonebook here")
