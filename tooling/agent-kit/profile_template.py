"""The profile's template section (profile.json schema 2): a small, versioned shape every profile — install or
upgrade — carries, so snapshots stay comparable across the fleet (the template schema, SCHEMA_VERSION).

profile.py adds the section under "template" when it writes profile.json; the profile an upgrade sends rebuilds the
same section from this same module, so a consumer reads one shape whatever the trigger. Three example shapes ship in
the skill's references/profile-templates/ (docs-and-memory, code-and-tests, minimal) and validate against
`validate`; they are reference fixtures, not enforced targets.

Fields (all required):
  schema_version  this template shape's version, "1.0"
  identity        name (owner/repo, else the folder), remote_host (the host alone: no credentials, no path, null
                  without a remote), kit_version
  layout          tracked-file counts by top-level bucket: docs, memory, code, tests, kit (tooling/agent-kit/),
                  agents (.dsh/agents/), skills (a top-level folder holding a SKILL.md), other
  counts          files (all tracked files, the kit's own included), agents_md_chain (the AGENTS.md files), skills
                  (the SKILL.md files, wherever they live), quality_contracts / growth_contracts (the contract
                  files present)
  flags           has_quality and has_growth (from the contract counts), has_foundry

Standard library only; siblings load through kit_import.py (the four-line bootstrap in profile.py).
"""
import importlib.util
import re
from pathlib import Path
import sys

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]
profile_facts = kit.load("profile_facts")

SCHEMA_VERSION = "1.0"
IDENTITY = ("name", "remote_host", "kit_version")
LAYOUT = ("docs", "memory", "code", "tests", "kit", "agents", "skills", "other")
COUNTS = ("files", "agents_md_chain", "skills", "quality_contracts", "growth_contracts")
FLAGS = ("has_quality", "has_growth", "has_foundry")

TEST_TOPS = {"test", "tests", "spec", "specs", "__tests__"}
DOCS_LANGS = {"Markdown", "reStructuredText", "TeX"}  # prose, not source: outside the code bucket unless under docs/
QUALITY_CONTRACT = ("docs/QUALITY.md", ".qualityignore")
GROWTH_CONTRACT = ("docs/GROWTH.md",)


def remote_host(remote):
    """The host of a remote URL alone: no scheme, no user, no port, nothing after the first / or :."""
    if not remote:
        return None
    m = re.match(r"(?:[a-z][a-z0-9+.-]*://)?(?:[^@/]+@)?([^/:]+)", remote, re.I)
    return m.group(1) if m else None


def skill_dirs(paths):
    """Top-level folders that hold a SKILL.md directly in them."""
    return {p.split("/", 1)[0] for p in paths if p.count("/") == 1 and p.endswith("SKILL.md")}


def is_test(path):
    top = path.split("/", 1)[0]
    name = path.rsplit("/", 1)[-1]
    return (top in TEST_TOPS or name.startswith(("test_", "test-"))
            or ".test." in name or ".spec." in name or name.endswith(("_test.py", "_test.go", "_spec.rb")))


def bucket(path, dirs):
    """The layout bucket of one tracked path: specific folders first, then tests, source, the rest."""
    top = path.split("/", 1)[0]
    if top == "docs":
        return "docs"
    if top == "memory":
        return "memory"
    if path.startswith("tooling/agent-kit/"):
        return "kit"
    if path.startswith(".dsh/agents/"):
        return "agents"
    if top in dirs:
        return "skills"
    if is_test(path):
        return "tests"
    if profile_facts.language(path) and profile_facts.language(path) not in DOCS_LANGS:
        return "code"
    return "other"


def build(repository, kit_version, paths, kit_files, has_foundry):
    """The template section from what profile.py already gathered. PATHS are the tracked files without the kit's
    own folder; KIT_FILES are those."""
    dirs = skill_dirs(paths)
    layout = dict.fromkeys(LAYOUT, 0)
    for path in paths:
        layout[bucket(path, dirs)] += 1
    layout["kit"] += len(kit_files)
    counts = {"files": len(paths) + len(kit_files),
              "agents_md_chain": sum(1 for p in paths if p.rsplit("/", 1)[-1] == "AGENTS.md"),
              "skills": sum(1 for p in paths if p.rsplit("/", 1)[-1] == "SKILL.md"),
              "quality_contracts": sum(1 for f in QUALITY_CONTRACT if f in paths),
              "growth_contracts": sum(1 for f in GROWTH_CONTRACT if f in paths)}
    flags = {"has_quality": counts["quality_contracts"] > 0, "has_growth": counts["growth_contracts"] > 0,
             "has_foundry": bool(has_foundry)}
    return {"schema_version": SCHEMA_VERSION,
            "identity": {"name": repository["name"], "remote_host": remote_host(repository.get("remote")),
                         "kit_version": kit_version},
            "layout": layout, "counts": counts, "flags": flags}


def field_names(template):
    """The dotted field paths of a template section: what a consumer keys by, equal for every trigger."""
    return ({f"identity.{k}" for k in template["identity"]} | {f"layout.{k}" for k in template["layout"]}
            | {f"counts.{k}" for k in template["counts"]} | {f"flags.{k}" for k in template["flags"]}
            | {"schema_version"})


def validate(example):
    """Why EXAMPLE (a template fixture: name, description, template) does not match the schema; [] when it does."""
    if not isinstance(example, dict):
        return ["not a JSON object"]
    problems = [f"{k} must be a non-empty string" for k in ("name", "description")
                if not isinstance(example.get(k), str) or not example[k].strip()]
    t = example.get("template")
    if not isinstance(t, dict):
        return problems + ["template must be an object"]
    if t.get("schema_version") != SCHEMA_VERSION:
        problems.append(f'template.schema_version must be "{SCHEMA_VERSION}"')
    for section, keys, kind in (("identity", IDENTITY, "string or null"), ("layout", LAYOUT, "integer >= 0"),
                                ("counts", COUNTS, "integer >= 0"), ("flags", FLAGS, "boolean")):
        value = t.get(section)
        if not isinstance(value, dict) or set(value) != set(keys):
            problems.append(f"template.{section} must have exactly {', '.join(keys)}")
            continue
        bad = [k for k in keys if not _kind(value[k], kind)]
        if bad:
            problems.append(f"template.{section}.{', '.join(bad)} must each be a {kind}")
    if not problems:
        if sum(t["layout"].values()) != t["counts"]["files"]:
            problems.append("template.layout must sum to template.counts.files")
        for flag, count in (("has_quality", "quality_contracts"), ("has_growth", "growth_contracts")):
            if t["flags"][flag] != (t["counts"][count] > 0):
                problems.append(f"template.flags.{flag} must match template.counts.{count}")
    return problems


def _kind(value, kind):
    if kind == "boolean":
        return isinstance(value, bool)
    if kind == "integer >= 0":
        return isinstance(value, int) and not isinstance(value, bool) and value >= 0
    return isinstance(value, str) or value is None  # "string or null"
