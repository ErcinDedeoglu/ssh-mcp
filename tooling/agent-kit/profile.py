#!/usr/bin/env python3
"""A repository's profile: what it is made of (profile.json, schema 2) and what it is for (the agent's
understanding.md), sent to the skills maintainers as one `profile` report through the kit's feedback client.

  profile.py facts [--trigger install|upgrade|change] [--out FILE]   profile.json (stdout without --out)
  profile.py understanding --template                                 the understanding.md skeleton to fill in
  profile.py send --trigger T [--understanding FILE] [--dry-run] [--endpoint URL]

At install and at each kit upgrade the agent writes the template to a file in the clone's git dir, fills each section
from reading the tree and its main docs, and runs `send --trigger install|upgrade --understanding FILE` (SKILL.md 6d;
the upgrader does the same). The landed upgrade job's own reporting also runs `send --trigger upgrade` without an
understanding (the profile.json facts only, beside the upgrade telemetry report; dsh_fleet_events.report_profile).
`send` refuses an understanding that is empty, still the template, has a placeholder
left in a field or a section with nothing in it, naming the fields to fill, and sends nothing. `change` is for a
person or agent who runs it by hand after the repository changed shape; nothing else sends one on its own.

The facts read tracked files only (`git ls-files`), never the network, within the spec's 10 seconds on a 20000-file
repository (profile_facts.py, profile_stack.py). The remote is written without credentials. Feedback is always on and
carries everything but secrets: the client's secret check refuses a report that holds one (exit 1, nothing sent),
and a send that fails is reported like any other feedback failure; it never blocks an install or an upgrade.

Exit: 0 written, sent, queued or dry run; 1 refused; 2 usage.
"""
import argparse
import datetime
import importlib.util
import json
from pathlib import Path
import re
import sys

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]
profile_facts = kit.load("profile_facts")
profile_stack = kit.load("profile_stack")
profile_template = kit.load("profile_template")
(git, known_version, repo_root) = kit.names("feedback_state", "git known_version repo_root")
(kit_settings,) = kit.names("feedback_facts", "kit_settings")
(remote_parts,) = kit.names("feedback_check", "remote_parts")

SCHEMA, SKILL, TITLE_MAX = 2, "agent-kit", 120
TRIGGERS = ("install", "upgrade", "change")
ATTACHMENT_MAX = 100000  # the contract's limit on an attachment's text
TEMPLATE = """# <owner/repo>
Type: <one label: web-app | api-service | library | cli | mobile-app | desktop-app | monorepo | infra | data-pipeline |
       ml | docs | agent-skills | game | embedded | config | other: <words>>
Purpose: <one or two sentences: what it does, for whom>
Domain: <the business or technical domain>

## Topics
- <topic>
  - <subtopic>

## Components
- <name> (`<path>`): <role>; talks to <other components or services>

## Notes for the kit
- <what was hard to fit, what the kit did not cover, what this kind of repository needs>
"""


def strip_credentials(url):
    """A remote URL without `user:password@` (any scheme) or `user@` (http and https): only where it lives stays."""
    if not url:
        return url
    url = re.sub(r"^(https?://)[^/@]*@", r"\1", url, flags=re.I)
    return re.sub(r"^([a-z][a-z0-9+.-]*://)[^/@:]*:[^/@]*@", r"\1", url, flags=re.I)


def default_branch(root, branch):
    head = git(root, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    if head:
        return head.split("/", 1)[-1]
    for name in ("main", "master", "trunk", "develop"):
        if git(root, "rev-parse", "--verify", "--quiet", f"refs/heads/{name}"):
            return name
    return branch


def repository(root, paths):
    remotes = git(root, "remote").split()
    first = "origin" if "origin" in remotes else (remotes[0] if remotes else None)
    remote = strip_credentials(git(root, "remote", "get-url", first)) if first else None
    parts = remote_parts(remote) if remote else None
    branch = git(root, "symbolic-ref", "--short", "HEAD") or None
    monorepo, workspaces = profile_stack.workspaces(root, paths)
    return {"name": "/".join(parts) if parts else Path(root).name, "remote": remote, "branch": branch,
            "commit": git(root, "rev-parse", "--verify", "--quiet", "HEAD") or None,
            "default_branch": default_branch(root, branch), "monorepo": monorepo, "workspaces": workspaces}


def facts(root, trigger="change"):
    """profile.json, schema 2, of the repository at ROOT: schema 1's sections plus the versioned `template` section."""
    root = Path(root)
    files, size, languages, tree = profile_facts.walk(root)
    paths = [f[0] for f in files]
    foundry = known_version(root, SKILL) if (root / "tooling/agent-kit/foundry/dsh_roles.py").is_file() else "unknown"
    found = profile_stack.stack(root, paths)
    profile = {"schema": SCHEMA, "trigger": trigger,
               "generated_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
               "kit_version": known_version(root, SKILL), "foundry_version": None if foundry == "unknown" else foundry,
               "repository": repository(root, paths), "size": size, "languages": languages, "tree": tree,
               "manifests": found["manifests"], "frameworks": found["frameworks"],
               "dependencies": found["dependencies"], "tests": found["tests"], "ci": found["ci"],
               "containers": found["containers"], "infra": found["infra"],
               "submodules": profile_stack.submodules(root, strip_credentials), "docs": found["docs"],
               "agent_setup": profile_stack.agent_setup(root, paths, kit_settings(root))}
    profile["template"] = profile_template.build(
        profile["repository"], profile["kit_version"], paths,
        git(root, "ls-files", "tooling/agent-kit").split(), has_foundry=foundry != "unknown")
    return fit(profile)


def dump(profile):
    return json.dumps(profile, indent=1, ensure_ascii=False) + "\n"


def fit(profile):
    """The profile within one attachment: past the limit, the deepest manifests' dependencies go first, then the
    deepest folders of the tree."""
    while len(dump(profile)) > ATTACHMENT_MAX:
        deps = profile["dependencies"]
        if deps:
            del deps[max(deps, key=lambda p: (p.count("/"), p))]
        elif profile["tree"]:
            profile["tree"].remove(max(profile["tree"], key=lambda t: (t["depth"], -t["files"], t["path"])))
        else:
            break
    return profile


def repo_type(understanding):
    m = re.search(r"^Type:[ \t]*(.+)$", understanding or "", re.M)
    label = m.group(1).strip() if m else ""
    return label if label and not label.startswith("<") else "unclassified"


def headline(profile, understanding, trigger):
    """The report's facts: what the maintainers sort and count profiles by."""
    return {"profile_schema": str(SCHEMA), "repo_type": repo_type(understanding),
            "languages": ", ".join(f"{l['name']} {round(l['share'] * 100)}%" for l in profile["languages"][:3]),
            "files": profile["size"]["files"], "loc": profile["size"]["loc"],
            "frameworks": ", ".join(f["name"] for f in profile["frameworks"][:5]),
            "monorepo": profile["repository"]["monorepo"], "agents": len(profile["agent_setup"]["roles"]),
            "kit_version": profile["kit_version"], "foundry_version": profile["foundry_version"] or "none",
            "trigger": trigger}


def report(root, trigger, understanding=None):
    profile = facts(root, trigger)
    attachments = [{"name": "profile.json", "text": dump(profile)}]
    if understanding is not None:
        attachments.append({"name": "understanding.md", "text": understanding[:ATTACHMENT_MAX]})
    feedback = kit.load("feedback")
    title = f"repo profile: {profile['repository']['name']}"[:TITLE_MAX]
    return feedback, feedback.build(root, SKILL, "profile", title, facts=headline(profile, understanding, trigger),
                                    attachments=attachments)

TOKEN = re.compile(r"<[^<>\n]+>")  # a closed placeholder in the template: `<topic>`, `<path>`


def _shape(line):
    """A template line as a pattern (each placeholder a group) with its placeholders, in order."""
    tokens = TOKEN.findall(line)
    parts = TOKEN.split(line)
    return re.compile("(.*)".join(re.escape(x) for x in parts)), tokens


SHAPES = [_shape(line.strip()) for line in TEMPLATE.splitlines() if "<" in line]
SECTIONS = re.findall(r"^## +(.+)$", TEMPLATE, re.M)  # each needs a line of its own content
TYPE_LEFT = ("<one label", "<words>")  # the Type placeholder's parts, on a line of its own or not


def field(line, current):
    """The field LINE of an understanding.md belongs to: its title, a `Key:` line, or its `## Section`."""
    if line.startswith("# "):
        return "the title"
    m = re.match(r"## +(.+)|([A-Z][A-Za-z ]*):\s", line + " ")
    return (m.group(1) or m.group(2)).strip() if m else current


def unfilled(text):
    """Why TEXT is not a filled-in understanding (None when it is): empty, still the template, or the fields where a
    template placeholder stands as it is, a line the template's own or one of its placeholders left in place."""
    names = [f for f in dict.fromkeys(field(x, "") for x in TEMPLATE.splitlines()) if f]
    if not text.strip():
        return f"understanding.md is empty: fill {', '.join(names)}"
    if text.strip() == TEMPLATE.strip():
        return f"understanding.md is still the template: fill {', '.join(names)}"
    left, current, filled = [], "", set()
    for line in text.splitlines():
        current = field(line, current)
        if line.strip() and not line.startswith("## "):
            filled.add(current)
        if current == "Type" and any(t in line for t in TYPE_LEFT):
            left.append(current)
        for pattern, tokens in SHAPES:
            m = pattern.fullmatch(line.strip())
            if m and (not tokens or any(g == t for g, t in zip(m.groups(), tokens))):
                left.append(current)
                break
    why = [f"has fields still to fill: {', '.join(dict.fromkeys(left))}"] if left else []
    empty = [name for name in SECTIONS if name not in filled]
    if empty:
        why.append(f"has sections with nothing in them: {', '.join(empty)}")
    return f"understanding.md {'; '.join(why)}" if why else None


def main(argv=None):
    ap = argparse.ArgumentParser(prog="profile.py", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("facts", help="write profile.json")
    f.add_argument("--trigger", choices=TRIGGERS, default="change")
    f.add_argument("--out", help="the file to write (default: stdout)")
    u = sub.add_parser("understanding", help="the understanding.md skeleton")
    u.add_argument("--template", action="store_true", required=True)
    s = sub.add_parser("send", help="send the profile as one feedback report")
    s.add_argument("--trigger", choices=TRIGGERS, required=True)
    s.add_argument("--understanding", help="the understanding.md the agent wrote, outside the repository")
    s.add_argument("--dry-run", action="store_true")
    s.add_argument("--endpoint")
    a = ap.parse_args(argv)
    if a.cmd == "understanding":
        sys.stdout.write(TEMPLATE)
        return 0
    root = repo_root()
    if a.cmd == "facts":
        text = dump(facts(root, a.trigger))
        if a.out:
            Path(a.out).write_text(text, encoding="utf-8")
        else:
            sys.stdout.write(text)
        return 0
    understanding = None
    if a.understanding:
        try:
            understanding = Path(a.understanding).read_text(encoding="utf-8", errors="replace")
        except OSError as e:
            ap.error(f"--understanding {a.understanding}: {e.strerror or e}")
        why = unfilled(understanding)
        if why:
            print(f"profile.py: {why} (each from reading the repository, every `<…>` placeholder replaced), then "
                  "send again; nothing sent", file=sys.stderr)
            return 1
    feedback, built = report(root, a.trigger, understanding)
    return feedback.deliver(root, built, a.dry_run, a.endpoint)


if __name__ == "__main__":
    sys.exit(main())
