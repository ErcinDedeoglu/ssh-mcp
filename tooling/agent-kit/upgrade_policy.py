"""When a background upgrade of a skill is due and allowed (upgrade.py): the repository's version against the skill's
(a file, or a key of a JSON file), the switches that turn automatic upgrades on (off unless a person switched them on,
G399), the processes nobody sits at, the waits between tries, and the session's time limit.

  upgrade_policy.py [-C ROOT]   the status line: "upgrades: on demand (/agent-kit)" or "upgrades: automatic (...)"
"""

import importlib.util
import json
import os
from pathlib import Path
import re
import shlex
import sys

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]
out = kit.load("landed").out
conf_off, conf_on, switch_note, ON = kit.names("upgrade_source", "conf_off conf_on switch_note ON")

STALE_H, RETRY_H, MAX_TRIES = 3, 24, 2
TIMEOUT_S = 3600
OFF = ("off", "0", "false", "no")
# No switch on: off, and an older kit that reads off_why says so in these words (G399).
DEFAULT = {"where": "the kit's default", "by": "nobody switched them on", "why": "upgrades run when a person asks: "
           "/agent-kit"}
SWITCH = "git config agent-kit.auto-upgrade"
CONF_PATH = "tooling/agent-kit/upgrade.conf"


def key(v):
    try:
        return tuple(int(x) for x in str(v).strip().split("."))
    except ValueError:
        return None


def version_of(text, version_key):
    """The version in TEXT: the whole file, or the KEY of a JSON file. None when absent or unreadable."""
    if text is None:
        return None
    if not version_key:
        return text.strip() or None
    try:
        v = json.loads(text).get(version_key)
    except (ValueError, AttributeError):
        return None
    return str(v) if v else None


def read_file(path):
    try:
        return Path(path).read_text()
    except OSError:
        return None


def behind(have, want):
    """True when version WANT is newer than HAVE (no HAVE: older than any version)."""
    return key(want) is not None and (have is None or key(have) is None or key(want) > key(have))


def dsh_plan(root, kit_version):
    """The on-demand DSH work for ROOT, changing no preference: one agent-kit stage (Foundry is part of the kit since
    3.0.0), or none. A checkout of the 2.x layout (legacy_layout.py) is an upgrade whose init run migrates it."""
    root = Path(root).resolve(strict=True)
    rf, legacy = kit.load('release_files'), kit.load('legacy_layout')
    if out(root, 'rev-parse', '--show-toplevel') != str(root):
        raise ValueError('expected a Git checkout root')
    version_path = root / 'tooling/agent-kit/VERSION'
    for path in (version_path, root / rf.RECORD):
        if path.resolve() != path or (path.exists() and not path.is_file()):
            raise ValueError('invalid release metadata location')
    have = version_of(read_file(version_path), None)
    if not have and (version_path.exists() or (root / rf.RECORD).exists()):
        raise ValueError('missing installed Kit version')
    for version in ([kit_version] if have is None else [have, kit_version]):
        if not isinstance(version, str) or not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+', version):
            raise ValueError('invalid version: agent-kit')
    if have and behind(kit_version, have):
        raise ValueError('refusing older release: agent-kit')
    here, gone = rf.left_out(root, 'head')
    missing = set(here + gone)
    deleted = rf.git(root, 'ls-files', '--deleted', '-z')
    if deleted is None:
        raise ValueError('cannot inspect missing tracked files')
    missing.update(set(deleted.split('\0')).intersection(rf.listed(root)))
    if legacy.record(root) is not None:
        missing.add(legacy.RECORD)  # a 2.x layout left beside a current kit: init's migration removes it
    repair = sorted(missing)
    if have and not behind(have, kit_version) and not repair:
        return []
    action = 'install' if not have else 'upgrade' if behind(have, kit_version) else 'repair'
    return [{'skill': 'agent-kit', 'action': action, 'from': have, 'to': kit_version, 'repair': repair}]


def switches(root):
    """Each switch set for ROOT, strongest first: (where, value it says or None, its note)."""
    env = os.environ.get("AGENT_KIT_AUTO_UPGRADE", "").strip().lower()
    yield "AGENT_KIT_AUTO_UPGRADE", (env if env in OFF + ON else None), {}
    for says in (OFF, ON):
        note = conf_off(root, says)
        if note is not None:
            yield CONF_PATH, says[0], note
    value = out(root, "config", "--get", "agent-kit.auto-upgrade") or ""
    for says in (OFF, ON):
        note = switch_note(value, says)
        if note is not None:
            yield SWITCH, says[0], note


def off_why(root):
    """Why automatic upgrades do not run for ROOT: where a person switched them off, with the note the switch carries
    (who decided, why, since when: upgrade_source.switch_note); with none switched on, the kit's DEFAULT. None when a
    person switched them on and no switch says off. An off line anywhere wins."""
    found = [(where, said, note) for where, said, note in switches(root) if said]
    off_at = next(((w, n) for w, said, n in found if said in OFF), None)
    if off_at:
        return {"where": off_at[0], **off_at[1]}
    return None if found else dict(DEFAULT)


def on_why(root):
    """Where a person switched automatic upgrades on for ROOT, with the switch's note, else None (off_why says why
    not)."""
    if off_why(root) is not None:
        return None
    where, _, note = next(s for s in switches(root) if s[1] in ON)
    return {"where": where, **note}


def off(root):
    return off_why(root) is not None


def status_line(root):
    """The status of upgrades here, for init's report and the skills' status commands."""
    on, off_at = on_why(root), off_why(root)
    w = on or off_at or {}
    who = f" by {w['by']}" if w.get("by") else ""
    since = f" since {w['since']}" if w.get("since") else ""
    why = f": {w['why']}" if w.get("why") else ""
    if not on:  # a person's off line says who switched them off, and since when
        if off_at.get("where") == DEFAULT["where"]:
            return "upgrades: on demand (/agent-kit)"
        return (f"upgrades: on demand (/agent-kit); automatic upgrades switched off{who or ' (nobody recorded who)'}"
                f"{since}, in {off_at['where']}{why}")
    if not (who or since):
        return f"upgrades: automatic (switched on in {on['where']}; nobody recorded who)"
    return f"upgrades: automatic (switched on{who}{since}, in {on['where']}{why})"


def quiet():
    """Why no upgrade starts from this process, else None: a session nobody sits at, CI, or an upgrade itself."""
    env = os.environ
    if kit.load("nested_steps").in_upgrade(env=env):
        return "inside an upgrade"
    if env.get("CI"):
        return "CI"
    return None


def skill_release():
    """The release the DSH plugin `kit` installs and upgrades from: the skills folder's own committed agent-kit/ (the
    skill this file is in), clean and pushed (upgrade_source.release). (folder, version, commit); ValueError naming
    why the folder is no release."""
    skill = Path(__file__).resolve().parents[1]
    if not (skill / 'dsh/package.json').is_file():
        raise ValueError('not run from a skills folder (agent-kit/dsh is missing)')
    why, commit = kit.load('upgrade_source').release(skill)
    if why or not commit:
        raise ValueError(why or f'{skill} is not a Git checkout')
    version = version_of(read_file(skill / 'VERSION'), None)  # the committed bytes: the folder is clean
    return skill, version, commit


def skill_plan(root, mode):
    """The plan of plain /kit and `/kit upgrade` from the skills folder's release: MODE 'setup', or 'kit' or 'foundry'
    (an enrollment an older plugin saved), all the one agent-kit stage."""
    if mode not in ('kit', 'foundry', 'setup'):
        raise ValueError('enrollment required')
    return dsh_plan(root, skill_release()[1])


def installed_versions(root):
    """What this checkout has: {'agent-kit': version or None, 'foundry': whether Foundry's tools are installed}."""
    return {'agent-kit': version_of(read_file(root / 'tooling/agent-kit/VERSION'), None),
            'foundry': (root / 'tooling/agent-kit/foundry/dsh_roles.py').is_file()}


def published_version(skill):
    """Only the cached remote upstream, never HEAD, a local branch, or a guessed default."""
    run = kit.load('upgrade_source').run
    ref = (run(skill, 'rev-parse', '--symbolic-full-name', '@{u}') or '').strip()
    if ref.startswith('refs/remotes/'):
        version = (run(skill, 'cat-file', 'blob', f'{ref}:./VERSION', binary=True) or b'').strip()
        if re.fullmatch(rb'[0-9]+\.[0-9]+\.[0-9]+', version):
            return version.decode('ascii')
    return None


def rules_blocked(root, checkout=None):
    """Why init would refuse ROOT's AGENTS.md (standing_rules.py preflight), with the exact commands for CHECKOUT (the
    person's, when ROOT is a private clone of it), or None. Said before a job starts, never found out by one (#691)."""
    rules_mod = kit.load('standing_rules')
    rules = rules_mod.Rules(root, rules_mod.asset('rules.jsonl'))
    left = [] if rules.errors else kit.load('standing_rules_legacy').unmigrated(root, rules)
    if not left:
        return None
    script, target = (shlex.quote(str(p)) for p in (Path(__file__).resolve().with_name('standing_rules.py'), checkout or root))
    return (f"AGENTS.md holds rules this repository changed from the kit's text ({', '.join(rid for rid, _ in left)}), "
            f"not yet committed in {rules_mod.REPO_FILE}. Run `python3 {script} migrate {target}` (it keeps your "
            f"wording as overrides), commit {rules_mod.REPO_FILE}, then retry")


def blocked(root, checkout=None):
    """Every reason init would refuse ROOT now, on one line (init_preflight.refusals, init's own list, #729), or None.
    CHECKOUT: the person's, when ROOT is a private clone of it."""
    root, found = Path(root), []
    for check, why in kit.load('init_preflight').refusals(root, job=True):
        why = check == 'rules' and rules_blocked(root, checkout) or why
        lines = [re.sub(r'^(?:refused|fail): ', '', line.strip()) for line in why.splitlines()]
        found.append(' '.join(lines).replace(f'{root}/', '').rstrip('.'))
    if len(found) < 2:
        return found[0] + ('' if found[0].endswith('then retry') else '; commit the fix, then retry') if found else None
    return f'{len(found)} things to fix, then commit: ' + '; '.join(f'({n}) {why}' for n, why in enumerate(found, 1))


UNCOMMITTED = ("the kit's files in this checkout differ from its last commit, and a job works from that commit: commit them "
               "(or undo them), then run the same /kit command again")


def uncommitted(root):
    """UNCOMMITTED when the kit installed in ROOT is not the one its last commit holds (#584, #587), else None."""
    have = version_of(read_file(Path(root) / 'tooling/agent-kit/VERSION'), None)
    return UNCOMMITTED if have and have != (out(root, 'show', 'HEAD:tooling/agent-kit/VERSION') or '').strip() else None


def setup_report(root):
    """Plain /kit and /kit status: the installed version against the skills folder's, the stage plain /kit or
    `/kit upgrade` would run, and why the skills folder is no release (`why`, None when it is one)."""
    skill = Path(__file__).resolve().parents[1]
    have = installed_versions(root)
    available = version_of(read_file(skill / 'VERSION'), None)
    report = {'installed': have, 'available': {'agent-kit': available}, 'stages': [], 'why': None, 'notes': [],
              'skills': str(skill.parent)}
    try:
        _, version, _ = skill_release()
        # pullSkills also refuses tracked changes outside the skill itself.
        if kit.load('upgrade_source').run(skill, 'status', '--porcelain', '--untracked-files=no') != '':
            raise ValueError(f'{skill.parent} has uncommitted changes')
    except ValueError as error:
        return dict(report, why=str(error), published=published_version(skill))
    try:
        report['stages'] = dsh_plan(root, version)
        if report['stages']:
            report['why'], report['notes'] = uncommitted(root) or blocked(root), kit.load('quality_hints').judged_kit(root)
        report['notes'] += filter(None, [kit.load('release_files').kept_line(root)])
    except ValueError as error:
        report['why'] = str(error)
    return report


if __name__ == "__main__":
    if sys.argv[1:2] in (['--dsh-plan'], ['--dsh-setup']):
        try:
            print(json.dumps(skill_plan(Path.cwd(), sys.argv[2]) if sys.argv[1] == '--dsh-plan'
                             else setup_report(Path.cwd())))
        except (KeyError, OSError, ValueError, TypeError, IndexError):
            sys.exit('Cannot read the skills folder\'s release or the installed version records.')
        sys.exit(0)
    ROOT = Path(sys.argv[sys.argv.index("-C") + 1] if "-C" in sys.argv[:-1] else ".").resolve()
    print(status_line(ROOT))
