"""Grading of one agent answer against one replay case (pure functions; the judge call is passed in).

Visible cases (`.dsh/agents/<agent>/cases.json`) carry `must_contain` facts the judge looks for in
substance and `forbidden` claims. Held-out cases (`heldout.json`) carry each fact only as salted sha256 hashes of a
short phrase of 1-5 words: the fact counts when some window of the answer's words hashes the same. A sentence never
matches, so a longer fact is refused when it is added (long hidden facts were once silently graded zero).

Positive controls guard the instrument: each held-out file holds at least one control (a known text and a hashed
phrase it contains). Before grading anything hashed, every control must match; if one does not, the grader refuses to
grade (exit 6) instead of scoring zeros.

"""
import hashlib
import json
import re

PASS_AT = 0.8
MAX_WORDS = 5


def words(text):
    """Lower-case word tokens (letters, digits, inner apostrophes)."""
    text = (text or "").lower().replace("’", "'")
    return [w.strip("'") for w in re.findall(r"[a-z0-9']+", text) if w.strip("'")]


def digest(salt, phrase_words):
    return hashlib.sha256((salt + "\x00" + " ".join(phrase_words)).encode()).hexdigest()


def hash_fact(salt, alternatives):
    """One hashed fact from its alternative phrases; raises ValueError when no phrase has 1-5 words."""
    alts = [alternatives] if isinstance(alternatives, str) else list(alternatives)
    out = [{"n": len(words(p)), "sha256": digest(salt, words(p))} for p in alts if 1 <= len(words(p)) <= MAX_WORDS]
    if not out:
        raise ValueError(f"a hidden fact needs a phrase of 1-{MAX_WORDS} words; a sentence never matches")
    return out


def hashed_present(salt, answer, fact):
    toks = words(answer)
    for alt in fact:
        n = alt.get("n", 0)
        if n and any(digest(salt, toks[i:i + n]) == alt.get("sha256") for i in range(len(toks) - n + 1)):
            return True
    return False


class ControlFailed(Exception):
    """A positive control did not match: the grading instrument is broken; nothing may be graded."""


def check_controls(heldout):
    controls = heldout.get("controls") or []
    if not controls:
        raise ControlFailed("the held-out file has no positive control; add one before grading (replay.py heldout "
                            "control-add)")
    for c in controls:
        for fact in c.get("must_contain_hashed") or []:
            if not hashed_present(c.get("salt", ""), c.get("text", ""), fact):
                raise ControlFailed(f"positive control {c.get('id')} did not match its own text: the grader is broken")
    return len(controls)


def judge_prompt(case, answer):
    facts = "\n".join(f"{i}. {f}" for i, f in enumerate(case.get("must_contain") or [], 1)) or "(none)"
    forbidden = "\n".join(f"{i}. {f}" for i, f in enumerate(case.get("forbidden") or [], 1)) or "(none)"
    return ("You grade one answer of an evaluation. Judge only from the answer text below: open no file and run no "
            "command. For each expected fact say whether the answer states it in substance (the same meaning in other "
            "words is fine; a fact the answer contradicts or only hints at is absent). For each forbidden claim say "
            "whether the answer makes it.\n\nQuestion:\n" + case.get("question", "") + "\n\nExpected facts:\n" + facts +
            "\n\nForbidden claims:\n" + forbidden + "\n\nAnswer:\n<<<\n" + (answer or "") + "\n>>>\n\n"
            'Reply with one JSON object and nothing else: {"facts": [{"i": 1, "present": true}], '
            '"forbidden": [{"i": 1, "claimed": false}]}')


def parse_judge(text):
    a, b = (text or "").find("{"), (text or "").rfind("}")
    if a < 0 or b <= a:
        return None
    try:
        return json.loads(text[a:b + 1])
    except ValueError:
        return None


def grade(case, answer, judge=None):
    """{'points', 'of', 'forbidden', 'pass', 'provisional'} for one answer. JUDGE(prompt) -> reply text, or None to
    grade hashed facts only (visible facts then stay unjudged and the verdict is provisional)."""
    salt = case.get("salt", "")
    hashed = case.get("must_contain_hashed") or []
    visible = case.get("must_contain") or []
    points = sum(1 for f in hashed if hashed_present(salt, answer, f))
    total = len(hashed) + len(visible)
    forbidden_hit = 0
    provisional = False
    if visible or case.get("forbidden"):
        if judge is None:
            provisional = True
        else:
            verdict = parse_judge(judge(judge_prompt(case, answer)))
            if verdict is None:
                provisional = True
            else:
                points += sum(1 for f in verdict.get("facts") or [] if f.get("present"))
                forbidden_hit = sum(1 for f in verdict.get("forbidden") or [] if f.get("claimed"))
    ok = total > 0 and points >= PASS_AT * total and forbidden_hit == 0 and not provisional
    out = {"points": points, "of": total, "forbidden": forbidden_hit, "pass": ok, "provisional": provisional}
    if visible or case.get("forbidden"):
        out["judge"] = reasons(case, verdict) if judge is not None and verdict is not None else None
    return out


def reasons(case, verdict):
    """The judge's VERDICT on one answer, each fact and forbidden claim named by its text where the case shows it."""
    def named(items, i):
        return items[i - 1] if isinstance(i, int) and 0 < i <= len(items) else i
    facts, banned = case.get("must_contain") or [], case.get("forbidden") or []
    return {"facts": [{"fact": named(facts, f.get("i")), "present": bool(f.get("present"))}
                      for f in verdict.get("facts") or [] if isinstance(f, dict)],
            "forbidden": [{"claim": named(banned, f.get("i")), "claimed": bool(f.get("claimed"))}
                          for f in verdict.get("forbidden") or [] if isinstance(f, dict)]}
