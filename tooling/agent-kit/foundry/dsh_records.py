"""Foundry's charter and records in `.dsh/foundry/` (G632, G634).

  dsh_records.py seed TARGET ASSETS    init: write each record ASSETS holds that TARGET lacks; restore the charter's
                                       generic clauses (`foundry:clause:*` blocks) and keep its local decisions;
                                       write .agents/skills/INDEX.md when it is missing

The charter's local decisions (one `- ` line each, in the block a person writes) are read at the committed base: `named`
refuses any change whose target an agent name or path in one names. A landed change's record is its own commit (what, why,
the judge's reasons, the undo); a file every landing wrote would make one change's undo conflict with the next. No proposal
may write this folder (dsh_change.ALWAYS); no job edits the charter; upgrades write DECISIONS.md entries (decision_entry).
Standard library only.
"""
from pathlib import Path
import re
import shutil
import sys
import time

FOLDER = '.dsh/foundry'
CHARTER = f'{FOLDER}/CHARTER.md'
RECORD_CAP, ENTRY = 250, 600
CLAUSE = re.compile(r'<!-- foundry:clause:([a-z-]+):begin -->.*?<!-- foundry:clause:\1:end -->', re.S)
LOCAL = re.compile(r'<!-- foundry:local-decisions:begin -->(.*?)<!-- foundry:local-decisions:end -->', re.S)


def _blob(root, base, path):
    roles = _sibling('dsh_roles')
    return roles.blob(root, base, path, optional=True)


def _sibling(name):
    import importlib.util
    spec = importlib.util.spec_from_file_location('foundry_' + name, Path(__file__).with_name(name + '.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def decisions(text):
    """The local decisions of a charter TEXT: each `- ` line of its local-decisions block."""
    block = LOCAL.search(text or '')
    return [ln.strip()[2:].strip() for ln in (block.group(1) if block else '').splitlines() if ln.strip().startswith('- ')]


def _names(decision, word):
    return bool(word) and re.search(r'(?<![\w.-])' + re.escape(word) + r'(?![\w-])', decision, re.I) is not None


def named(found, targets):
    """(target, decision) for the first target a local decision names: a path, or the agent name `.dsh/agents/<name>`
    holds; None when none does. FOUND: the decisions."""
    for target in targets:
        agent = re.match(r'\.dsh/agents/([a-z][a-z0-9-]*)(?:\.md|/)', target)
        for decision in found:
            if target in decision or (agent and _names(decision, agent.group(1))) or _names(decision, target):
                return target, decision
    return None


def refuse_named(root, base, targets):
    """Raise ValueError when a local decision of the charter at BASE names one of TARGETS (paths or agent names)."""
    hit = named(decisions(_blob(root, base, CHARTER)), targets)
    if hit:
        raise ValueError(f'a local decision names {hit[0]}: {hit[1]}'[:300])


def capped(text, cap):
    """TEXT with its oldest `- ` entries dropped until it has at most CAP lines; the header stays."""
    lines = (text or '').rstrip('\n').split('\n')
    first = next((i for i, ln in enumerate(lines) if ln.startswith('- ')), len(lines))
    head, body = lines[:first], lines[first:]
    while body and len(head) + len(body) > cap:
        body.pop(0)
        while body and not body[0].startswith('- '):
            body.pop(0)
    return '\n'.join(head + body) + '\n'


def one_line(value, limit=ENTRY):
    return ' '.join(str(value or '').split())[:limit]


def _append(current, header, entry, cap):
    return capped((current or header).rstrip('\n') + '\n' + entry + '\n', cap)


def decision_entry(text, job, migrations):
    """DECISIONS.md TEXT with one entry per migrated file of upgrade JOB: [{path, resolution, why}]."""
    day = time.strftime('%Y-%m-%d')
    for m in migrations:
        text = _append(text, '# Decisions\n\n## Entries\n', f"- {day} upgrade {job[:12]} {m['path']}: {m['resolution']}. "
                       f"Why: {one_line(m.get('why'), 500) or '-'}", RECORD_CAP)
    return text


def restore(local, shipped):
    """The charter LOCAL with every generic clause block replaced by SHIPPED's; its local decisions kept."""
    blocks = {m.group(1): m.group(0) for m in CLAUSE.finditer(shipped)}
    restored = CLAUSE.sub(lambda m: blocks.get(m.group(1), m.group(0)), local)
    mine = LOCAL.search(local)
    return LOCAL.sub(lambda _: mine.group(0), shipped) if not CLAUSE.search(local) and mine else restored


def seed(target, assets):
    """init: write each record ASSETS holds that TARGET's `.dsh/foundry/` lacks; restore the charter's clauses."""
    folder = Path(target) / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    for source in sorted(Path(assets).glob('*.md')):
        dest = folder / source.name
        if dest.is_symlink():
            continue
        if not dest.exists():
            shutil.copyfile(source, dest)
            print(f'wrote {dest}')
        elif source.name == 'CHARTER.md':
            text = dest.read_text()
            new = restore(text, source.read_text())
            if new != text:
                dest.write_text(new)
                print(f'restored the generic clauses of {dest}')
    _sibling('dsh_skill_actions').seed_index(target)
    return 0


if __name__ == '__main__':
    if len(sys.argv) == 4 and sys.argv[1] == 'seed':
        sys.exit(seed(sys.argv[2], sys.argv[3]))
    sys.exit(__doc__)
