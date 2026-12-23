"""The repository's worker settings for the orchestration contract (orchestration_contract.py).

`tooling/agent-kit/upgrade.conf` may say `workers=off` (the lead hands no work to the harness's general agent) and
`worker.<role>=<agent>` for the scout, builder and reviewer roles, naming one of the repository's own roles
(`.dsh/agents/<agent>.md`; check.sh warns when it is missing). This module reads them and words the lines the
kit's block in docs/ORCHESTRATION.md ends with. The kit ships no worker agents of its own.
"""
import re
from pathlib import Path

ROLES = {"kit-scout": "scout", "kit-builder": "builder", "kit-reviewer": "reviewer"}
CONF = "tooling/agent-kit/upgrade.conf"
OFF = ("off", "0", "false", "no")
AGENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")  # a role's name


# The block's lines for the settings, one each. SETTING matches exactly these and every earlier form (any agent
# name), so the kit's line for an old setting goes, and a person's line that only starts like one is kept. When this
# wording changes, keep the old form in FORMER.
OFF_LINE = ("- This repository's workers: off (`workers=off` in `{conf}`): the lead hands no work to the harness's "
            "general agent{named}; it does that work itself.")
NAMED = " (a role named below goes to its agent)"
ROLE_LINE = ("- This repository's {role}: `{agent}` (`worker.{role}` in `{conf}`): brief it for the {role} role, with "
             "that role's brief and result.")
FORMER = (("- This repository's workers: the kit's are not installed here (`workers=off` in `{conf}`): brief this "
           "repository's own agents as this file says{named}, or do the work in the lead."),
          ("- This repository's {role}: `{agent}` (`worker.{role}` in `{conf}`): use it where this file says {name}, "
           "with the same brief and result; the kit's {name} is not installed here."))


def _forms():
    offs = [OFF_LINE, FORMER[0]]
    out = [re.escape(o.format(conf=CONF, named=n)) for o in offs for n in ("", NAMED)]
    for name, role in ROLES.items():
        for form in (ROLE_LINE, FORMER[1]):
            out.append(re.escape(form.format(role=role, agent="AGENT", conf=CONF, name=name)).replace(
                "AGENT", AGENT.pattern))
    return out


SETTING = "^(?:{})$".format("|".join(_forms()))


def settings(root):
    """(off, roles) from ROOT's committed upgrade.conf: off when it says `workers=off` (0, false, no; the last
    `workers=` line counts), roles {role: agent} for each `worker.<role>=<agent>` (the last line of a key counts).
    Anything after `#` is a note."""
    off, roles = False, {}
    path = Path(root) / CONF
    for line in path.read_text(errors="replace").splitlines() if path.is_file() else []:
        key, eq, value = (part.strip() for part in line.partition("#")[0].partition("="))
        role = key[len("worker."):] if key.startswith("worker.") else None
        if key == "workers" and eq:
            off = value.lower() in OFF
        elif role in ROLES.values():
            if AGENT.fullmatch(value):
                roles[role] = value
            else:
                roles.pop(role, None)
    return off, roles


def setting_lines(root):
    """The block's lines for ROOT's settings: `workers=off`, then each mapped role, in the roles' order."""
    off, roles = settings(root)
    lines = [OFF_LINE.format(conf=CONF, named=NAMED if roles else "")] if off else []
    return lines + [ROLE_LINE.format(role=role, agent=roles[role], conf=CONF)
                    for role in ROLES.values() if role in roles]
