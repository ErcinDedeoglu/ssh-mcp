#!/usr/bin/env python3
"""Skill feedback: send a short report about a skill to the skills maintainers.

  feedback.py send    --skill S --kind K --title T [--version V] [--fact k=v ...] [--once EVENT]
                      [--what TEXT] [--expected TEXT] [--tried TEXT] [--said TEXT] [--rule TEXT] [--attach PATH ...]
                      [--dry-run]   (each text option also as --<option>-file PATH, or as --<option> - for stdin)
  feedback.py moment  kit-install|kit-upgrade [--previous V] [--kept N] [--seconds S] [--check]
                      [--dry-run]
  feedback.py refusal --skill S --gate G --reason TEXT [--version V]
  feedback.py flush | status | disclosure

The feedback service delivers reports to the skills maintainers. `status` shows the selected endpoint.
The contract (GET /v1/contract) is bundled as feedback-contract-v1.json. A report names the person, the
computer and the repository; the answer is a receipt (`sent (opened; receipt skillsfp...)`), never where the report
landed, and an agent has no reason to look for it. Every report's facts say what the kit here runs with (feedback_facts.py): its version, parallel mode,
OpenCode plugin, own gates, rule guards, automatic upgrades, and `scratch` for a trial folder (under a temporary
directory, with no remote or only remotes that are folders on this machine). A challenge says what got in the way (--what), what should have happened (--expected, required), what
was tried (--tried) and what the skill printed, verbatim (--said). Text with backticks or $(...) goes in a file
(--said-file PATH) or on stdin (--said - <<'EOF'), never in double quotes, where the shell runs it (feedback_text.py).
Its `context` says where it came
from (feedback_context.py): the agent harness (name, version, model, effort, session), this machine (OS,
hardware, hostname, user, tool versions), this workspace (path, remote URL without credentials, branch, commit),
the git user's name and email, and installed skill versions. AGENT_KIT_HARNESS, AGENT_KIT_MODEL or --model
override what is detected. --attach PATH (up to 10) adds a file's text verbatim under its file name: code, a diff,
a log, full output (each cut at 100000 characters, saying so). Reports land in the maintainers' private repository,
so a report may carry everything that helps: this repository's names, remotes, organisation, people, emails, paths,
hostnames, code and verbatim output. Only secrets are refused: before anything leaves, the report must conform to
the contract, hold no secret anywhere (private keys, tokens, API keys, JWTs), and stay within the endpoint's 524288
bytes; a hit refuses, exit 1, naming the rule; nothing is sent. --dry-run prints exactly what would go.

kinds: install, upgrade, run (key moments; a background upgrade that did not land is one), failure (the same
refusal 3 times in 24 hours in this clone, sent by `refusal` with the facts that classify it (feedback_facts.py); supervision gone wrong, `supervision: <what>`; a kit
tool that crashed, `crash: <tool>: <exception type>`, kit_import.py), challenge (an obstacle a skill put in an
agent's way: a gate it cannot satisfy, contradictory skill files, a person correcting what a skill told it), note (a
gotcha, a non-obvious workaround, a struggle or a learning about a skill another repository would need), profile
(what this repository is made of and is for, sent by profile.py at install and upgrade). --once EVENT sends a report
only the first time this clone names EVENT (a relay that repeats, a supervisor that retries), and never sends EVENT
itself.

Skill feedback is always on, in every repository: there is no switch (feedback_notice.py retires an older kit's).
Secrets never leave, and the secret check above holds for every report. For new reports, --endpoint overrides
AGENT_KIT_FEEDBACK_URL, which overrides the default. Tests use a local sink. Queued reports keep their original URL.
The install id, refusal counts and outbox live in <git-common-dir>/agent-kit/feedback/, never in a working tree.
Exit: 0 sent, queued or dry run; 1 refused; 2 usage.
"""
import importlib.util
import argparse
import json
import os
import pathlib
import re
import sys

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", pathlib.Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]
feedback_check = kit.load("feedback_check")
feedback_context = kit.load("feedback_context")
feedback_facts = kit.load("feedback_facts")
feedback_notice = kit.load("feedback_notice")
feedback_state = kit.load("feedback_state")
(cause, count, folder_version, install_id, known_version, newer, normalize_reason, repo_root) = kit.names(
    "feedback_state", "cause count folder_version install_id known_version newer normalize_reason repo_root")
feedback_text = kit.optional("feedback_text", FIELDS=(), add=lambda p: None, resolve=lambda a, e: None)  # (#420)
feedback_transport = kit.load("feedback_transport")
(ENDPOINT, INGEST_KEY, TIMEOUT, endpoint, flush, post, queue, sent_line) = kit.names("feedback_transport",
    "ENDPOINT INGEST_KEY TIMEOUT endpoint flush post queue sent_line")

MAX_FACTS = 40  # the contract's facts.maxProperties
MAX_ATTACHMENTS, ATTACHMENT_MAX = 10, 100000  # the contract's attachments.maxItems and an attachment's text limit
TEXT_MAX = 20000  # the contract's limit on what, expected, tried and said
CITED = re.compile(r"([\w-]+(?:\.[\w-]+)*\.[A-Za-z][A-Za-z0-9]{0,4}):(\d+)\b")  # a source file:line a text cites
DISCLOSURE = feedback_notice.DISCLOSURE


def fact_value(text):
    if re.fullmatch(r"-?\d{1,15}", text):
        return int(text)
    return {"true": True, "false": False}.get(text, text)


def attachment(path):
    """{name, text} for the file PATH: its name and its text, cut at the contract's limit with a line saying so."""
    p = pathlib.Path(path)
    text = p.read_text(encoding="utf-8", errors="replace")
    if len(text) > ATTACHMENT_MAX:
        note = f"\n... ({{}} characters cut: the attachment limit is {ATTACHMENT_MAX})\n"
        keep = ATTACHMENT_MAX - len(note.format(len(text)))
        text = text[:keep] + note.format(len(text) - keep)
    return {"name": p.name[:200] or "attachment", "text": text}


def build(root, skill, kind, title, version=None, facts=None, what=None, expected=None, tried=None, rule=None,
          model=None, said=None, attachments=None):
    skill, version, facts = kit.optional("legacy_layout", named=lambda *a: a).named(skill, version, facts)
    report = {"contract": 1, "skill": skill, "version": version or known_version(root, skill), "kind": kind,
              "title": title, "install": install_id(root)}
    skills = {"agent-kit": known_version(root, "agent-kit")}  # one skill, one version: Foundry is part of it
    context = feedback_context.collect(root, skills, model)
    if context:
        report["context"] = context
    # Every report says what the kit here runs with; a fact the sender gives wins, and the kit's yield to the cap.
    given = facts or {}
    auto = [(k, v) for k, v in feedback_facts.kit_settings(root).items() if k not in given]
    report["facts"] = {k: feedback_facts.short(v) for k, v in {**dict(auto[:max(0, MAX_FACTS - len(given))]),
                                                               **given}.items()}
    report["facts"].update(evidence(root, report, (what, said, expected, tried)))
    text = {k: v for k, v in (("what", what), ("expected", expected), ("tried", tried), ("said", said),
                              ("rule", rule)) if v}
    if text:
        report["challenge"] = text
    if attachments:
        report["attachments"] = list(attachments)
    if not report["facts"]:
        del report["facts"]
    return report

def evidence(root, report, texts):
    """Facts for triage (G820, G822), within the facts cap: `newer_release`, the newer release a skills folder here
    holds (False: none; left out when no folder records one), and for a challenge, failure or note that cites a source
    `file:line`, its `cause` (skill and the first cited line, hashed) unless the report has one."""
    out, facts = {}, report["facts"]
    available = folder_version(root, report["skill"])
    if available and report["version"] != "unknown" and "newer_release" not in facts:
        found = newer(available, report["version"])
        if found is not None:
            out["newer_release"] = found
    cited = next((m for t in texts if t for m in [CITED.search(t)] if m), None)
    if cited and report["kind"] in ("challenge", "failure", "note") and "cause" not in facts:
        source = f"{cited.group(1)}:{cited.group(2)}"
        out.update(cause=cause(report["skill"], source), cause_source=source)
    return dict(list(out.items())[:max(0, MAX_FACTS - len(facts))])


def pretty(report):
    """The payload as the issue's report block shows it (JSON.stringify(report, null, 2))."""
    return json.dumps(report, indent=2, ensure_ascii=False)

def deliver(root, report, dry_run=False, url=None):
    problem = feedback_check.validate(feedback_check.contract(), report)
    if problem:
        print(f"feedback: refused: the report breaks the contract: {problem}; nothing was sent", file=sys.stderr)
        return 1
    hit = feedback_check.leak(report)
    if hit:
        print(f"feedback: refused: rule {hit[0]} in {hit[1]}: the report holds a secret (only secrets are refused); "
              "take it out and send again. Nothing was sent", file=sys.stderr)
        return 1
    size = len(feedback_transport.body(report))
    if size > feedback_transport.MAX_BODY:
        print(f"feedback: refused: the report is {size} bytes, over the endpoint's {feedback_transport.MAX_BODY} "
              "bytes; attach less or shorter text. Nothing was sent", file=sys.stderr)
        return 1
    if dry_run:
        print(pretty(report))
        print("feedback: dry run, nothing sent", file=sys.stderr)
        return 0
    url = endpoint(url)
    _, blocked = feedback_transport.drain(root, url)
    status, answer = (0, {}) if blocked else post(report, url)
    if feedback_transport.retry(url, status, answer):
        p = queue(root, report, url)
        why = f"endpoint unreachable ({status or 'no answer'})"
        if blocked:
            why = "waiting for an earlier report"
        elif 200 <= status < 500 and status != 429:
            why = f"unexpected endpoint reply ({status})"
        print(f"feedback: {why}; queued in {p}, sent with the next report")
        return 0
    if status >= 300:
        print(f"feedback: refused by the endpoint: {status} {answer.get('reason')} {answer.get('rule') or ''} "
              f"{answer.get('detail') or ''}".rstrip(), file=sys.stderr)
        return 1
    print(f"feedback: {sent_line(answer)}")
    return 0

def refusal(root, skill, gate, reason, version=None, url=None, fix=None, extra=None):
    """Count one refusal; the 3rd of the same within 24 hours (a ROUTINE one: the 10th) sends one report, then none
    for 24 hours. Kit and repository gates alike (.githooks/gates.d/, a host's checker): each gate and rule on its own,
    the reason as a category in the title, verbatim in `said` above FIX, the way forward the gate printed (G455), and
    the facts that classify it: whose gate, the commit and its staged paths, the gate's history, a `cause` (G818)."""
    rule = normalize_reason(reason)
    due, seen = count(root, skill, gate, rule)
    if not due:
        return 0
    title = f"repeated refusal: {gate}: {rule}"[:120]
    facts = {**feedback_facts.refusal_facts(root, skill, gate, rule, seen), **(extra or {})}
    report = build(root, skill, "failure", title, version, facts=facts,
                   what=f"The same refusal happened {seen} times within 24 hours in one clone.",
                   rule=rule, said="\n".join(x for x in (reason, (fix or "").strip()) if x)[:TEXT_MAX] or None)
    return deliver(root, report, url=url)

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0], epilog=DISCLOSURE)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("send", description="File a challenge (what a skill got wrong: --what, --expected, --tried, "
                       "--said) or a note (what another repository would need: --what, --tried). Never put text with "
                       "backticks or $(...) in double quotes, where the shell runs it: use --<option>-file or `-`.")
    s.add_argument("--skill", required=True)
    s.add_argument("--kind", required=True)
    s.add_argument("--title", required=not feedback_text.FIELDS)
    s.add_argument("--version")
    s.add_argument("--fact", action="append", default=[], metavar="KEY=VALUE")
    s.add_argument("--what", help="what got in the way, or what the report says")
    s.add_argument("--expected", help="what the skill should have let happen: required for a challenge, asked for a "
                   "failure (you can always say what you expected)")
    s.add_argument("--tried", help="what you tried, and what each attempt did")
    s.add_argument("--said", help="what the skill printed, verbatim: the refusal or hook line (checked like all text)")
    s.add_argument("--rule", help="the gate, guard or rule involved")
    s.add_argument("--attach", action="append", default=[], metavar="PATH",
                   help=f"a file to send verbatim under its name: code, a diff, a log (up to {MAX_ATTACHMENTS})")
    s.add_argument("--model", help="the model you run on, when the harness does not say (overrides detection)")
    s.add_argument("--once", metavar="EVENT", help="send only the first time this clone names EVENT (never sent)")
    feedback_text.add(s)
    m = sub.add_parser("moment")
    m.add_argument("name", choices=("kit-install", "kit-upgrade"))
    m.add_argument("--previous")
    m.add_argument("--kept", type=int, help="kit files init set aside as possible local patches")
    m.add_argument("--seconds", type=int, help="how long init ran")
    m.add_argument("--check", action="store_true", help="run check.sh once, writing nothing, and report its verdict")
    r = sub.add_parser("refusal")
    r.add_argument("--skill", required=True)
    r.add_argument("--gate", required=True)
    r.add_argument("--reason", default="")
    r.add_argument("--version")
    r.add_argument("--fact", action="append", default=[], metavar="KEY=VALUE")
    f = sub.add_parser("flush")
    for p in (s, m, r, f):
        p.add_argument("--endpoint", help=f"override AGENT_KIT_FEEDBACK_URL or the default ({ENDPOINT}); "
                       "queued reports keep their original URLs")
    for p in (s, m):
        p.add_argument("--dry-run", action="store_true")
    sub.add_parser("status")
    sub.add_parser("disclosure")
    a = ap.parse_args(argv)
    root = repo_root()
    if a.cmd == "disclosure":  # once loudly where feedback used to be off (feedback_notice.py)
        print(feedback_notice.disclosure(root))
        return 0
    if a.cmd == "status":
        return feedback_transport.status(root)
    if a.cmd == "flush":
        print(f"feedback: flushed {flush(root, endpoint(a.endpoint))} report(s)")
        return 0
    if a.cmd == "refusal":
        fix = os.environ.get("AGENT_KIT_REFUSAL_FIX")  # the dispatcher's: an older client ignores it
        extra = {}
        for item in a.fact:
            key, sep, value = item.partition("=")
            if sep:
                extra[key.strip()] = fact_value(value.strip())
        return refusal(root, a.skill, a.gate, a.reason, a.version, a.endpoint, fix, extra)
    if a.cmd == "moment":
        kind = a.name.split("-", 1)[1]
        # One install and one upgrade report per version in a clone (G387): an upgrade's worker and its landing, or a
        # re-run init, report the same moment once.
        event = None if a.dry_run else f"moment:{kind}:{known_version(root, 'agent-kit')}"

        def moment():
            facts = feedback_facts.kit_facts(root, a.previous)
            if kind == "upgrade":
                facts.update(feedback_facts.upgrade_facts(a.kept, a.seconds))
            if a.check:  # a trial install's verdict tells the maintainers nothing, and costs a check.sh run
                facts["check_after_init"] = "skipped" if facts.get("scratch") else feedback_facts.check_after_init(root)
            return deliver(root, build(root, "agent-kit", kind, f"kit {kind}", facts=facts), a.dry_run, a.endpoint)
        return feedback_state.once(root, event, moment, f"feedback: this {kind} of this version was reported already; "
                                   "nothing sent")

    def send():  # the event counts as reported only once its report was sent or queued
        feedback_text.resolve(a, ap.error)
        if a.kind == "challenge" and not a.expected:  # G821: triage cannot tell a bug from a gate working without it
            ap.error("a challenge needs --expected (or --expected-file): what should have happened instead")
        facts = {}
        for item in a.fact:
            key, sep, value = item.partition("=")
            if not sep:
                ap.error(f"--fact {item!r}: expected KEY=VALUE")
            facts[key.strip()] = fact_value(value.strip())
        if len(a.attach) > MAX_ATTACHMENTS:
            ap.error(f"--attach: at most {MAX_ATTACHMENTS} files, {len(a.attach)} given")
        attached = []
        for path in a.attach:
            try:
                attached.append(attachment(path))
            except OSError as e:
                ap.error(f"--attach {path}: {e.strerror or e}")
        report = build(root, a.skill, a.kind, a.title, a.version, facts, a.what, a.expected, a.tried, a.rule,
                       a.model, a.said, attached)
        return deliver(root, report, a.dry_run, a.endpoint)
    return feedback_state.once(root, None if a.dry_run else a.once, send,
                               "feedback: this event was reported already; nothing sent")

if __name__ == "__main__":
    sys.exit(main())
