#!/usr/bin/env python3
"""The 2.x layout, in one place: since 3.0.0 Foundry is part of agent-kit, and nothing else in the skill names the
separate skill it was before. Installed as tooling/agent-kit/legacy_layout.py; the DSH bundle carries a copy.

  legacy_layout.py check TARGET     before init writes anything: exit 1 naming each file the migration below would
                                    lose (a Foundry file the 2.x record lists whose bytes differ from it, a stale kit
                                    file an older kit-files.sha256 lists whose bytes differ from it); nothing written
  legacy_layout.py migrate TARGET   remove the 2.x Foundry layout and the stale kit files, naming what no record listed

Run by init.sh from the skill's scripts/ (the stale files are judged against that skill's own files). A 2.x repository
has Foundry's tools in tooling/agent-foundry/dsh/ and its install record (and a guide copy) in .agents/foundry/;
files from releases before 2.0.0 may sit beside them, in no record. The migration removes every file under both
folders: the same init run writes Foundry's tools to tooling/agent-kit/foundry/, and Foundry's data (.dsh/agents/,
.agents/models.json, publication.json, protect.json, the job records under the git dir) stays where it is. Stale kit
files are the tracked files under tooling/agent-kit/ (its top, lane-templates/ and foundry/) this skill no longer
ships that are not the repository's own (kit_manifest.OWN, upgrade.conf, repo-rules.jsonl).

A 2.x bundle planned two stages, agent-kit then agent-foundry: STAGE, OWNER and UPGRADERS are those names, and
`two_stage` tells a plan of that shape, which a 3.0.0 bundle refuses. Exit 0 ok, 1 refused, 2 usage.
"""

import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys

sys.dont_write_bytecode = True
FOUNDRY_TREE = "tooling/agent-foundry/"
FOUNDRY_DATA = ".agents/foundry/"
RECORD = ".agents/foundry/install.json"
STAGE = OWNER = "agent-foundry"  # the 2.x skill: its upgrade stage and its job steps' owner
UPGRADERS = ("agent-foundry-upgrader", "agent-foundry-upgrade-worker")
KIT = "tooling/agent-kit/"
KEEP = {"upgrade.conf", "repo-rules.jsonl"}  # the repository's own, beside kit_manifest.OWN


def two_stage(stages):
    """Whether STAGES is a 2.x plan: any stage for the separate Foundry skill."""
    return any(isinstance(s, dict) and s.get("skill") == STAGE for s in stages or ())


def named(skill, version, facts):
    """A feedback report's (skill, version, facts): one sent under the 2.x skill name is agent-kit's, at the kit's
    version, with Foundry as its area (a fact, not a second skill)."""
    if skill != STAGE:
        return skill, version, facts
    return "agent-kit", None, {"area": "foundry", **(facts or {})}


def record(root):
    """The 2.x Foundry install record at ROOT ({} when unreadable), or None where there is none."""
    path = Path(root) / RECORD
    if path.is_symlink() or not path.is_file():
        return None
    try:
        info = json.loads(path.read_bytes())
    except (OSError, ValueError):
        return {}
    return info if isinstance(info, dict) else {}


def version(root):
    """The Foundry version a 2.x record names, else None."""
    v = (record(root) or {}).get("version")
    return v if isinstance(v, str) and v else None


def git_files(root, *paths):
    r = subprocess.run(["git", "-C", str(root), "ls-files", "-z", "--", *paths], capture_output=True, text=True)
    return {p for p in r.stdout.split("\0") if p} if r.returncode == 0 else set()


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def foundry_files(root):
    """Every file of the 2.x layout here, tracked or not: (sorted paths, {path: sha256} the record lists)."""
    root = Path(root)
    found = set(git_files(root, FOUNDRY_TREE, FOUNDRY_DATA))
    for top in (FOUNDRY_TREE, FOUNDRY_DATA):
        base = root / top
        if base.is_dir() and not base.is_symlink():
            found |= {p.relative_to(root).as_posix() for p in base.rglob("*") if p.is_file() or p.is_symlink()}
    listed = (record(root) or {}).get("files")
    return sorted(found), listed if isinstance(listed, dict) else {}


def shipped(skill):
    """{folder under tooling/agent-kit/ ('' for its top): the names there that are not stale} (kit_manifest.py)."""
    spec = importlib.util.spec_from_file_location("agent_kit_skill_manifest", Path(skill) / "scripts/kit_manifest.py")
    kit_manifest = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(kit_manifest)  # the skill's, by path: never through sys.path (kit_import.py)
    top, lanes, foundry = kit_manifest.shipped_names()
    return {"": top | kit_manifest.OWN | KEEP, "lane-templates": lanes, "foundry": foundry}


def stale_kit_files(root, skill):
    """The tracked files under tooling/agent-kit/ this SKILL neither ships nor leaves to the repository."""
    names = shipped(skill)
    out = []
    for rel in sorted(git_files(root, KIT)):
        folder, _, name = rel[len(KIT):].rpartition("/")
        if folder in names and name not in names[folder]:
            out.append(rel)
    return out


def recorded(root):
    """{path: sha256} from the kit's record of what it last wrote."""
    try:
        rows = (Path(root) / KIT / "kit-files.sha256").read_text().splitlines()
    except OSError:
        return {}
    return {rel: sha for sha, _, rel in (r.partition("  ") for r in rows) if rel}


def edited(root, skill):
    """The files the migration would remove that a person changed since a record listed them."""
    root = Path(root)
    files, listed = foundry_files(root)
    out = [p for p in files if p in listed and (root / p).is_file() and digest(root / p) != listed[p]]
    kit = recorded(root)
    out += [p for p in stale_kit_files(root, skill) if p in kit and (root / p).is_file() and digest(root / p) != kit[p]]
    return out


def check(root, skill):
    changed = edited(root, skill)
    for rel in changed:
        print(f"refused: {rel} differs from the bytes its install record lists (a local edit)", file=sys.stderr)
    if changed:
        print("refused: this release removes these files of an older layout; move what the edits meant to the "
              "repository's own files, or restore them (git checkout -- <path>), then run init again. Nothing was "
              "changed.", file=sys.stderr)
        return 1
    return 0


def remove(root, rel):
    path = Path(root) / rel
    if path.is_symlink() or path.is_file():
        path.unlink()
    parent = path.parent
    while parent != Path(root) and parent.is_dir() and not parent.is_symlink() and not any(parent.iterdir()):
        parent.rmdir()
        parent = parent.parent


def migrate(root, skill):
    root = Path(root)
    if check(root, skill):
        return 1
    files, listed = foundry_files(root)
    unlisted = [p for p in files if p not in listed and p != RECORD]
    stale = stale_kit_files(root, skill)
    for old in ('docs/SIZE-DEBT.prompt', '.dsh/agents/kit-foundry-analyst.md'):  # no longer shipped; an edited one stays
        path = root / old
        if path.is_file() and path.resolve() == path and recorded(root).get(old) == digest(path):
            stale.append(old)
    for rel in files + stale:
        remove(root, rel)
    if files:
        print(f"migrated: removed the 2.x Foundry layout ({FOUNDRY_TREE}, {FOUNDRY_DATA}), {len(files)} file(s): "
              "Foundry's tools are in tooling/agent-kit/foundry/ now, and its data stays where it was")
    for rel in unlisted:
        print(f"migrated: removed {rel} (in no install record: left by a release before 2.0.0)")
    for rel in stale:
        print(f"migrated: removed {rel} (a kit file this release no longer ships)")
    return 0


def main(argv):
    if len(argv) != 2 or argv[0] not in ("check", "migrate"):
        print(__doc__, file=sys.stderr)
        return 2
    skill = Path(__file__).resolve().parents[1]
    return {"check": check, "migrate": migrate}[argv[0]](Path(argv[1]).resolve(), skill)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
