#!/usr/bin/env python3
"""Agent Communication (AC): what sessions wrote each other about work, searchable from either side (ac-guide.md).

On DeepSeek Harness with the kit plugin everything is recorded by itself; searching and `update` are all you run. The
commands under "by hand" do the same where the plugin does not run. The records are in Git, in the ref refs/agent-kit/ac,
not among the files: `show` and `search` are how to look, and only `sync` shares them. Nothing here sends a message.
"""
import argparse
import importlib.util
import json
from pathlib import Path
import shlex
import sys
from uuid import uuid4

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]
(Home, Problem, add, encoded, facts, ident, key_of, local, place, records, revision, save_local, timestamp, tip, waiting, work_id,
 writer) = kit.names("ac_store", "Home Problem add encoded facts ident key_of local place records revision save_local timestamp "
                     "tip waiting work_id writer")
book, policy, recording = kit.load("ac_book"), kit.load("ac_policy"), kit.load("ac_record")
GUIDE = Path(__file__).resolve().with_name("ac-guide.md")


def parser():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--repo", default=".", help="the repository to read, a peer's too (default: this one)")
    cmds = p.add_subparsers(dest="command", required=True, metavar="COMMAND")

    def cmd(name, about, *flags, **required):
        c = cmds.add_parser(name, help=about)
        for flag in flags:
            c.add_argument("--" + flag, required=flag in required.get("need", ()), **({"type": int} if flag == "revision" else {}))
        return c
    s = cmd("search", "find messages", "from", "to", "project", "kind", "work", "revision", "message", "since", "until")
    s.add_argument("query", nargs="?")
    s.add_argument("--timezone", default="UTC", help="of --since and --until, whole days in it (default UTC)")
    s.add_argument("--mode", choices=("hybrid", "lexical", "semantic"), default="hybrid")
    s.add_argument("--full", action="store_true", help="whole texts")
    s.add_argument("--peers", action="store_true", help="also the repositories of the sessions met, on this computer")
    b = cmd("phonebook", "find a session by name, repository or what it does", "for")
    b.add_argument("query", nargs="?")
    w = cmd("workbook", "the work asked of others from here", "owner", "work", "project")
    w.add_argument("--state", choices=("reserved", "sent", "answered", "answered?", "withdrawn", *book.STATES))
    w.add_argument("--history", action="store_true", help="also replaced revisions, and every outcome")
    cmd("inbox", "the requests sessions here received")
    o = cmd("show", "whole records: of a message or work id, or the newest")
    o.add_argument("id", nargs="?")
    cmd("status", "whether messages and their text are recorded here, and how many records are only here")
    cmd("sync", "share the records with a remote's, both ways").add_argument("--remote", default="origin")
    cmd("strip-text", "begin the records here anew, without any text or names")
    cmd("export", "write every record as a file into a new folder").add_argument("folder")
    u = cmd("update", "write down the outcome of work asked from here; its proof on stdin", "work", need=("work",))
    u.add_argument("--state", choices=book.STATES, required=True)
    cmd("role", "write down what a session does; the words on stdin", "session", need=("session",))
    cmd("id", "by hand: a new work id")
    a = cmd("prepare", "by hand: reserve a request (on stdin) once, and print what to send", "work", "from", "to", "project",
            need=("work", "from", "to"))
    for c in (s, b, o):
        c.add_argument("--limit", type=int, default=20)
    for c in (a, u):
        c.add_argument("--revision", type=int, default=1)
    cmd("accept", "by hand: a prepared request was sent", "work", "message", "sent-at",
        need=("work", "message", "sent-at")).add_argument("--revision", type=int, default=1)
    cmd("record", "by hand: record sent, received or delivery events (JSON on stdin)")
    cmd("receive", "by hand: take a request from its sender's log", "source", "message", "as", need=("source", "message", "as"))
    cmd("capture", "the kit plugin's: events, people and how far the log was read (JSON on stdin)")
    return p


def drafts(home):
    found = {}
    for path in sorted((home.local / "drafts").glob("*.json")):
        try:
            row = json.loads(path.read_text())
            found[(row["work"], row["revision"])] = row
        except (OSError, ValueError, KeyError):
            continue
    return found


def cards(home, rows=None):
    return book.phonebook(facts(home) if rows is None else rows, local(home, "people.json"))


def messages(home, peers):
    """[(repository, path, row)]: the messages here; with PEERS also those in the checkouts of the sessions met."""
    found, had, homes = [], set(), [home]
    for card in local(home, "people.json").values() if peers else ():
        try:
            other = Home(card["path"])
        except (Problem, KeyError, OSError):
            continue
        if other.common not in [h.common for h in homes]:
            homes.append(other)
    rows = [(h, kind, path, row) for h in homes for kind, path, row in facts(h) if kind in ("log", "received")]
    for h, kind, path, row in sorted(rows, key=lambda r: r[1] != "log"):  # a sender's record before a receiver's pointer
        if row.get("messageId") not in had:
            had.add(row.get("messageId"))
            found.append((h.root, path, row))
    return found


def find_session(home, args):
    rows = facts(home)
    known = cards(home, rows)
    if getattr(args, "for"):
        me = book.resolve(known, getattr(args, "for"))
        met = {row[side] for kind, _, row in rows if kind in ("log", "received") and me in (row.get("from"), row.get("to"))
               for side in ("from", "to")} - {me}
        known = {k: c for k, c in known.items() if k in met}
    found = sorted(known.values(), key=lambda c: c["last"], reverse=True)
    if not args.query:
        return {"engine": "filters", "results": found[:args.limit]}
    texts = [" ".join([c["name"], c["repo"], c["role"], *c["about"]]) for c in found]
    engine, order = kit.load("ac_search").rank(home, texts, args.query, "hybrid")
    return {"engine": engine, "results": [found[i] for i in order[:args.limit]]}


def show_work(home, args):
    rows = facts(home)
    known = cards(home, rows)
    owner = args.owner and book.resolve(known, args.owner)
    found = []
    for entry in book.workbook(rows, drafts(home)):
        old = entry["project"] == "KAC" and args.project == "AC"
        if (entry.get("superseded") and not args.history or owner and entry["to"] != owner or args.work not in (None, entry["work"])
                or args.project and entry["project"] != args.project and not old or args.state not in (None, entry["state"])):
            continue
        past = entry.pop("history")
        entry.update({"history": past} if args.history else {"latest": past[-1]} if past else {})
        entry["owner"] = known.get(entry["to"], {}).get("name") or entry["to"]
        found.append(entry)
    return found


def prepare(home, args, body):
    work, n, text = work_id(args.work), revision(args.revision), body.strip()
    if recording.refs_in(text) or not text.startswith("ASK:"):
        raise Problem("give the request starting `ASK:`, without an AC line: this adds it")
    known = cards(home)
    sender, target = (book.resolve(known, who) for who in (getattr(args, "from"), args.to))
    text += (f"\nAC {work} r{n}\nAnswer with result, proof and what remains, starting `ANSWER: AC {work} r{n}`.\n"
             f"Evidence guide: {GUIDE}\n"
             f"Look it up: python3 {shlex.quote(str(GUIDE.with_name('ac.py')))} --repo {shlex.quote(str(home.root))} search --work {work} --full")
    if wrong := kit.load("peer_contract").problems(text):
        raise Problem("; ".join(wrong))
    with writer(home):
        entries = [e for e in book.workbook(facts(home), drafts(home)) if e["work"] == work]
        same = next((e for e in entries if e["revision"] == n), None)
        if any(e["to"] != target or e["from"] != sender for e in entries):
            raise Problem("this work is with another session: see what it did, then ask under a new id")
        if any(e["state"] in book.FINAL for e in entries):
            raise Problem("this work is closed: a new request needs a new id")
        if same:
            old = drafts(home).get((work, n), {}).get("content") or next(
                (r.get("content") for k, _, r in facts(home) if k == "log" and r["messageId"] == same["messageId"]), None)
            if old not in (None, text):
                raise Problem(f"revision {n} was written with other words: a changed request is revision {n + 1}")
            return {"status": same["state"], "send": False}
        if any(e["revision"] > n for e in entries):
            return {"status": "superseded", "send": False}
        place(home.local / "drafts" / f"{work}-r{n}.json", json.dumps({
            "work": work, "revision": n, "from": sender, "to": target, "project": args.project or home.name,
            "content": text, "created": timestamp()}).encode())
    return {"status": "reserved", "send": True, "args": {"to": target, "content": text}}


def accept(home, args):
    draft = drafts(home).get((work_id(args.work), revision(args.revision)))
    sent = int(args.sent_at) if args.sent_at.isdigit() else args.sent_at
    if not draft:
        if any(k == "log" and r["messageId"] == args.message for k, _, r in facts(home)):
            return {"status": "duplicate", "messageId": args.message}
        raise Problem("no such prepared request: `record` the message that was sent; never send it again for this")
    return one(home, {**draft, "type": "sent", "messageId": args.message, "at": sent})


def one(home, event, people=None):
    done = recording.record(home, [event], people)
    result = done["results"][0] if done["results"] else {"status": "off"}
    if result["status"] == "skipped":
        raise Problem(result["why"])
    return result


def receive(home, args):
    source, target = Home(args.source), getattr(args, "as")
    row = next((r for k, _, r in facts(source) if k == "log" and r["messageId"] == args.message), None)
    if not row or row["to"] != target:
        raise Problem("the source has no such message to this session")
    if book.text_of(row) is None:
        return {"status": "text withheld by the sender", "claim": {}}
    known = {k: v for k, v in cards(source).items() if k in (row["from"], target)}
    known[row["from"]]["path"] = str(source.root)
    return one(home, {**row, "type": "received", "at": book.when(row)}, known)


def write(home, args, words):
    """`update` and `role`: one new record each; the older ones stay."""
    if not words.strip() or len(words) > 4000 or policy.private(words):
        raise Problem("give 1 to 4000 characters on stdin, without a key or a password")
    now = timestamp()
    stamp = now.replace(":", "").replace(".", "")
    with writer(home):
        if args.command == "role":
            who = book.resolve(cards(home), args.session)
            key, row = f"people/{who}/{stamp}.json", {"id": ident(who), "role": words.strip(), "at": now}
            known = local(home, "people.json")
            known[who] = {**known.get(who, {}), "role": row["role"]}  # found in this clone whatever the record may hold
            save_local(home, "people.json", known)
        else:
            work, n = work_id(args.work), revision(args.revision)
            entry = book.current(book.workbook(facts(home), drafts(home)), work)
            if entry["revision"] != n:
                raise Problem(f"revision {entry['revision']} is the current one; look at what it asks first")
            if entry["state"] in book.FINAL or not entry["messageId"] and args.state not in ("unknown", "cancelled"):
                raise Problem(f"this work is {entry['state']}" + ("" if entry["messageId"] else ": no message was recorded"))
            key = f"work/{work}/{stamp}-r{n}-{args.state}.json"
            row = {"work": work, "revision": n, "state": args.state, "evidence": words.strip(), "at": now}
        state, why = policy.bodies(home)
        row = row if state == "on" else policy.bare(row, why)
        return {**row, "record": add(home, key, {"schema": 2, **row})}


def status(home, args):
    text, why = policy.bodies(home)
    stuck = ""
    if waiting(home) and home.common == Home(".").common:  # a peer's repository is only read
        with writer(home):
            stuck = kit.load("ac_ref").land(home)
    return {"recording": policy.enabled(home), "text": text, "why": why, "records": len(records(home, tip(home))),
            "onlyHere": kit.load("ac_ref").only_here(home) or "the repository has no remote", "waiting": len(waiting(home)),
            **({"waitingFor": stuck} if stuck else {})}


def show(home, args):
    """The records whose message or work id is ID (its beginning is enough), or the newest of all."""
    rows = [(path, row) for _, path, row in facts(home) if not args.id or path.split("/")[-1].startswith(args.id) or any(
        str(value).startswith(args.id) for value in (row.get("messageId"), row.get("work"), *row.get("refs", ())))]
    return [{"record": path, **row} for path, row in sorted(rows, key=lambda r: book.when(r[1]), reverse=True)[:args.limit]]


def export(home, args):
    target, rows = Path(args.folder), facts(home)
    if target.exists() and any(target.iterdir()):
        raise Problem(f"{target} is not empty")
    for _, path, row in rows:
        place(target / path, encoded(row))
    return {"folder": str(target.resolve()), "records": len(rows)}


def run(args):
    if args.command == "id":
        return str(uuid4())
    home, name = Home(args.repo), args.command
    if name not in ("search", "show", "export", "phonebook", "workbook", "inbox", "status") and home.common != Home(".").common:
        raise Problem("write only in your own repository; --repo is for reading a peer's")
    if name == "search":
        rows = facts(home)
        return kit.load("ac_search").search(home, messages(home, args.peers), cards(home, rows), args)
    simple = {"phonebook": find_session, "workbook": show_work, "accept": accept, "receive": receive, "show": show, "export": export,
              "status": status, "inbox": lambda home, args: book.inbox(facts(home))}
    if name in simple:
        return simple[name](home, args)
    if name == "sync":
        return kit.load("ac_ref").sync(home, args.remote)
    if name == "strip-text":
        return {"withoutText": kit.load("ac_ref").strip(home)}
    said = sys.stdin.read()
    if name == "prepare":
        return prepare(home, args, said)
    if name in ("update", "role"):
        return write(home, args, said)
    data = json.loads(said)
    if name == "record":
        events = data if isinstance(data, list) else data.get("events") or [data]
        results = recording.record(home, events, None if isinstance(data, list) else data.get("people"))
        if any(r["status"] == "skipped" for r in results["results"]):
            raise Problem(json.dumps(results["results"]))
        return results
    if policy.enabled(home) and data.get("events"):
        policy.look(home)  # at most once a day; the message is long sent
    done = recording.record(home, data.get("events") or [], data.get("people"), data.get("session"), data.get("cwd"))
    return {**done, "state": local(home, "state.json")}


def main():
    try:
        result = run(parser().parse_args())
    except (Problem, KeyError, TypeError, ValueError, OSError) as error:
        sys.exit(f"ac: {error}")
    print(result if isinstance(result, str) else json.dumps(result, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
