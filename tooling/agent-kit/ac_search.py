"""Search AC messages (ac-guide.md): the filters first, then the rank. Nothing leaves the computer.

Lexical: SQLite's full-text index (BM25, English word stems), built in memory for each search. Semantic: sentence vectors
from Apple's on-device English model through `ac_encode.swift`, where macOS has it; each text's vectors are kept in this
clone's private folder, by the text's hash. `hybrid`, the default, joins both ranks with words of the same meaning, and
where there is no model it goes on without: `engine` always says what ran. `semantic` alone fails where there is no model.
"""
from array import array
import base64
from collections import defaultdict
from datetime import date, datetime, time, timedelta
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
from zoneinfo import ZoneInfo

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]
LEGACY, Problem, timestamp = kit.names("ac_store", "LEGACY Problem timestamp")
refs_of = kit.load("ac_record").refs_of
resolve, text_of, when = kit.names("ac_book", "resolve text_of when")

SAME = [set(line.split()) for line in (
    "provision provisioning bootstrap setup install machine host server runner",
    "repeat repeated repeating duplicate dedup deduplication replay idempotent retry twice again",
    "peer message messaging communication inbox sender recipient delivery relay transport",
    "phonebook address directory contact registry lookup", "history log logbook archive ledger audit record records",
    "credential credentials secret secrets password vault token tokens authentication",
    "evidence proof verify verified verification acceptance check", "deploy deployment rollout release publish publishing ship",
    "retire remove delete decommission teardown", "pipeline build compile ci workflow", "fix bug error failure broken crash")]
STOP = set("a an are at by can do for from how i in is it of on or the to what when where which who with".split())


def words(query, wide=False):
    found = set(re.findall(r"[^\W_]+", query.casefold())) - STOP
    return sorted(found.union(*(same for same in SAME if found & same)) if wide else found)[:128]


def lexical(rows, query, wide):
    """Indexes of ROWS (their texts), best first."""
    want = words(query, wide)
    if not want:
        return []
    try:
        db = sqlite3.connect(":memory:")
        db.execute("CREATE VIRTUAL TABLE t USING fts5(body, tokenize='porter unicode61')")
        db.executemany("INSERT INTO t(rowid, body) VALUES (?, ?)", list(enumerate(rows, 1)))
        match = " OR ".join(f'"{w}"' for w in want)
        return [r[0] - 1 for r in db.execute("SELECT rowid FROM t WHERE t MATCH ? ORDER BY bm25(t), rowid", (match,))]
    except sqlite3.OperationalError:  # an SQLite without FTS5: count the words
        hits = {i: len(set(want) & set(words(row))) for i, row in enumerate(rows)}
        return sorted((i for i in hits if hits[i]), key=lambda i: -hits[i])


def encode(texts):
    """(model revision, one vector per text) from the on-device model, or None."""
    script = Path(__file__).with_name("ac_encode.swift")
    if sys.platform != "darwin" or not script.is_file() or not shutil.which("swift"):
        return None
    try:
        r = subprocess.run(["swift", str(script)], input=json.dumps(texts).encode(), capture_output=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return None
    lines = [line.split(b":", 1) for line in r.stdout.splitlines()]
    if r.returncode or len(lines) != len(texts) or any(len(line) != 2 for line in lines):
        return None
    return lines[0][0].decode(), [base64.b64decode(blob) for _, blob in lines]


def passages(text):
    """Parts of TEXT of about a sentence or two, without the lines every request carries."""
    for line in text.splitlines():
        part = line.split()
        if part and part[0] not in ("AC", "KAC") and not line.startswith(("Evidence guide:", "Look it up:", "Source log:")):
            yield from (" ".join(part[i:i + 56]) for i in range(0, len(part), 48))


def semantic(home, rows, query):
    """Indexes of ROWS by meaning, best first; None without a model."""
    first = encode([query])
    if not first or not first[1][0]:
        return None
    version, wanted = first[0], array("f", first[1][0])
    home.local.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(home.local / "vectors.sqlite", timeout=30)
    try:
        db.execute("CREATE TABLE IF NOT EXISTS v(text TEXT, model TEXT, vectors TEXT, PRIMARY KEY(text, model))")
        names = [hashlib.sha256(row.encode("utf-8", "replace")).hexdigest() for row in rows]
        have = {name: data for name, data in db.execute("SELECT text, vectors FROM v WHERE model=?", (version,))}
        missing = {name: list(passages(row)) for name, row in zip(names, rows) if name not in have}
        parts = [(name, part) for name, found in missing.items() for part in found]
        for start in range(0, len(parts), 256):
            batch = parts[start:start + 256]
            made = encode([part for _, part in batch])
            if not made or made[0] != version:
                return None
            for (name, _), blob in zip(batch, made[1]):
                missing[name] = [x for x in missing[name] if not isinstance(x, str)] + [blob]
        with db:
            for name, blobs in missing.items():
                have[name] = " ".join(base64.b64encode(b).decode() for b in blobs if isinstance(b, bytes))
                db.execute("INSERT OR REPLACE INTO v VALUES (?, ?, ?)", (name, version, have[name]))
    finally:
        db.close()
    scores = {}
    for i, name in enumerate(names):
        vectors = [array("f", base64.b64decode(b)) for b in have[name].split()]
        scores[i] = max((sum(a * b for a, b in zip(wanted, v)) for v in vectors if len(v) == len(wanted)), default=0)
    return sorted((i for i in scores if scores[i] >= 0.2), key=lambda i: -scores[i])


def rank(home, texts, query, mode):
    """(engine, indexes of TEXTS best first): ranks joined by reciprocal rank fusion."""
    scores, engine = defaultdict(float), []

    def fuse(found, weight):
        for place, i in enumerate(found):
            scores[i] += weight / (20 + place)
    if mode != "semantic":
        fuse(lexical(texts, query, False), 1)
        engine.append("words")
    if mode == "hybrid":
        fuse(lexical(texts, query, True), .45)
        engine.append("related words")
    if mode != "lexical":
        found = semantic(home, texts, query)
        if found is None and mode == "semantic":
            raise Problem("this computer has no sentence model; use --mode hybrid, which works without one")
        fuse(found or [], 1)
        engine.append("sentence vectors (Apple, on this computer)" if found is not None else "no sentence model here")
    return " + ".join(engine), sorted(scores, key=lambda i: (-scores[i], i))


def bound(value, zone, upper):
    """A calendar day (whole, in ZONE) or a full time, as the records write times."""
    try:
        if len(value) == 10:
            return timestamp(datetime.combine(date.fromisoformat(value) + timedelta(days=int(upper)), time(), zone).isoformat())
    except ValueError:
        raise Problem(f"not a date: {value!r}") from None
    return timestamp(value)


def project(path, row):
    """The prototype's own earlier name, KAC, reads as AC in its old folder only."""
    name = row.get("project")
    return {name, "AC"} if name == "KAC" and path.startswith(LEGACY + "/") else {name}


def matching(found, cards, args):
    """The messages of FOUND ([(repository, path, row)]) every given filter lets through."""
    try:
        zone = ZoneInfo(args.timezone)
    except (KeyError, ValueError, OSError):
        raise Problem(f"unknown time zone {args.timezone!r}, as in Asia/Tokyo") from None
    since, until = args.since and bound(args.since, zone, False), args.until and bound(args.until, zone, True)
    sender, target = (who and resolve(cards, who) for who in (getattr(args, "from"), args.to))
    for repo, path, row in found:
        refs = refs_of(row)
        if (since and when(row) < since or until and when(row) >= until or sender and row.get("from") != sender
                or target and row.get("to") != target or args.message and row.get("messageId") != args.message
                or args.kind and row.get("kind") != args.kind.upper() or args.project and args.project not in project(path, row)
                or args.work and not any(work == args.work and args.revision in (None, n) for work, n in refs)
                or args.revision and not any(n == args.revision for _, n in refs)):
            continue
        yield repo, path, row


def search(home, found, cards, args):
    """The answer of `ac.py search`: newest first without a query, best first with one."""
    rows = sorted(matching(found, cards, args), key=lambda r: when(r[2]), reverse=True)
    engine = "filters"
    if args.query:
        rows = [row for row in rows if text_of(row[2])]
        engine, order = rank(home, [text_of(row) for _, _, row in rows], args.query, args.mode)
        rows = [rows[i] for i in order]
    results = []
    for repo, path, row in rows[:args.limit]:
        shown, text = {k: v for k, v in row.items() if k not in ("content", "schema")}, text_of(row)
        if text:
            shown["content" if args.full else "excerpt"] = text if args.full else " ".join(text.split())[:240]
        results.append({**shown, "repository": str(repo), "record": path})
    return {"engine": engine, "found": len(rows), "results": results}
