#!/usr/bin/env python3
"""Peers: the other DeepSeek Harness (DSH) sessions on this repository, and the contract their messages follow.

  peers.py check [ROOT]   memory/agreements/ entries hold (peer_contract.py); exit 1 with `fail:` lines
  peers.py contract       print the peer contract (tooling/agent-kit/peer-guide.md)
  peers.py list           says where the list is: DSH lists live sessions itself (/kit peers, list_peer_agents)

The DSH bundle's policy refuses a send_agent_message that breaks the contract (peer_contract.problems), and any
that a delegated agent sends: its lead sends what its report names. A background job's own work messages no one
(peer_sessions.headless_here): its supervisor tells the peers.
Off: `git config agent-kit.peers off` in a clone, or AGENT_KIT_PEERS=off. Exit 0 ok, 1 check failed, 2 usage.
"""

import importlib.util
from pathlib import Path
import sys

sys.dont_write_bytecode = True
_KIT = importlib.util.spec_from_file_location("agent_kit_kit_import", Path(__file__).resolve().with_name("kit_import.py"))
if _KIT.name not in sys.modules:  # siblings load by path, under private names (kit_import.py)
    _KIT.loader.exec_module(sys.modules.setdefault(_KIT.name, importlib.util.module_from_spec(_KIT)))
kit = sys.modules[_KIT.name]

LISTING = ("peers: /kit peers lists live sessions on this checkout. Where supported, list_peer_agents({agent}) "
           "lists running and idle peers by name and machine. See peers.py contract before using send_agent_message.")


def main(argv):
    cmd = argv[0] if argv else "list"
    if cmd == "check" and len(argv) <= 2:
        return kit.load("peer_contract").check_agreements(argv[1] if len(argv) > 1 else ".")
    if cmd == "contract" and len(argv) == 1:
        print(kit.load("peer_contract").contract(None))
        return 0
    if cmd == "list" and len(argv) <= 1:
        print(LISTING)
        return 0
    print(__doc__.strip(), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
