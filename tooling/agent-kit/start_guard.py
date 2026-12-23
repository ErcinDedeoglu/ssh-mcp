#!/usr/bin/env python3
"""The start guard (A4, G418): a skill's agents do only that skill's jobs (the person's decision of 2026-12-14), so a
guarded role (GUARDED) starts only as a step its own skill's job issued. On DeepSeek Harness, dsh_steps.py calls
`dsh_child` before the Host starts a managed child: the issuing parent must be the live, running step of the same
owner, job, route and tree, holding its own receipt, on this host, and the child's role must be one its parent's kind
may start. Anything else is refused. A role outside GUARDED is the repository's own and is not guarded here."""

import importlib.util
import os
from pathlib import Path
import re
import secrets
import socket
import sys
import time

sys.dont_write_bytecode = True
ns = None  # nested_steps, loaded on first use


def steps():
    global ns
    if ns is None:
        spec = importlib.util.spec_from_file_location("agent_kit_kit_import",
                                                      Path(__file__).resolve().with_name("kit_import.py"))
        if spec.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
            spec.loader.exec_module(sys.modules.setdefault(spec.name, importlib.util.module_from_spec(spec)))
        ns = sys.modules[spec.name].load("nested_steps")
    return ns


KIT_JOB = "agent-kit's upgrades (Kit and Foundry, one stage)"
RUN = "Foundry's runs (/kit optimize, /kit replay)"
FOUNDRY = "agent-kit:foundry"  # the owner of Foundry's steps
# Each guarded agent: (its skill, what it is only for).
GUARDED = {
    "kit-upgrader": ("agent-kit", f"supervising {KIT_JOB}"),
    "kit-upgrade-worker": ("agent-kit", "the steps of an agent-kit upgrade"),
    "kit-upgrade-judge": ("agent-kit", "judging a migrated kit file inside an agent-kit upgrade"),
    "kit-foundry-supervisor": (FOUNDRY, f"supervising {RUN}"),
    "kit-foundry-optimizer": (FOUNDRY, f"the optimizer stage of {RUN}"),
    "kit-foundry-evolver": (FOUNDRY, f"the evolver stage of {RUN}"),
    "kit-foundry-judge": (FOUNDRY, "grading inside a Foundry run"),
    "kit-foundry-judge-reference": (FOUNDRY, "grading a change to Foundry's own graders inside a Foundry run"),
    "kit-foundry-variant": (FOUNDRY, "a variant's case run inside a Foundry run"),
    "kit-foundry-skill-builder": (FOUNDRY, f"building a skill inside {RUN}"),
}
# Kit agents a person or a lead agent may start (G781): never guarded here; Foundry runs kit-skill-builder's
# definition only as the guarded step role `kit-foundry-skill-builder`.
STARTABLE = ("kit-skill-builder",)


def dsh_child(directory, parent_id, owner, job, role, route, tree, options, receipt_hash):
    """Only the live parent can issue an allowed stage, using its own receipt."""
    sid = options.get('parent')
    if not sid:
        if role.strip().lower() in GUARDED:
            raise ValueError('managed worker requires an issuing parent')
        return
    if not re.fullmatch(r's-[0-9a-f]{8}', sid):
        raise ValueError('invalid parent step')
    parent = steps().load(directory, sid)
    if not parent or (parent['agent_id'], parent['status'], parent['owner'], parent['job']) != (
            parent_id, 'running', owner, job):
        raise ValueError('wrong issuing parent')
    kind = parent['agent_type']
    if kind not in GUARDED and role.strip().lower() not in GUARDED:
        return
    allowed = {'kit-upgrader': ('kit-upgrade-worker', 'kit-upgrade-judge'),
               'kit-foundry-supervisor': ('kit-foundry-optimizer', 'kit-foundry-evolver', 'kit-foundry-judge', 'kit-foundry-supervisor',
                                      'kit-foundry-skill-builder', 'kit-foundry-judge-reference'),
               'kit-foundry-evolver': ('kit-foundry-variant', 'kit-foundry-judge', 'kit-foundry-judge-reference')}
    if (role not in allowed.get(kind, ()) or parent['runtime'] != 'dsh' or parent['deadline'] <= time.time()
            or parent['tree'] != str(tree) or parent['route'] != route or not options.get('tools_read_only')
            or options.get('result_file') or parent['host_node'] != socket.gethostname()
            or parent['host_pid'] != os.getppid() or not secrets.compare_digest(parent['receipt_hash'], receipt_hash)):
        raise ValueError('unapproved child activation')
