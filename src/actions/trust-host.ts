// Looks up what host key a server presents now and how it compares with the one on record. CLI only.
import { describeHostKey } from '../ssh/hostkey/host-key.js';
import { scanHostKey } from '../ssh/hostkey/host-key-scan.js';
import { HostKeyStore } from '../ssh/hostkey/host-key-store.js';
import {
  judgeHostKey,
  loadHostKeyTrust,
  type HostKeyVerdict,
} from '../ssh/hostkey/host-key-trust.js';
import { createJumpStream } from '../ssh/session/jump-stream.js';
import { connectionFailure, ensureConnected, refreshConfig } from './ensure-connected.js';
import { failureFrom, type ActionDeps, type ActionOutcome } from './types.js';

const DEFAULT_SCAN_TIMEOUT_SECONDS = 10;

export interface TrustHostInput {
  serverId: string;
  /** Jump host to reach the server through. */
  via?: string;
}

export interface TrustHostResult {
  serverId: string;
  address: string;
  verdict: HostKeyVerdict | 'unchecked';
  expected: string[];
  presented: string;
  /** Saves exactly the key described in `presented`. */
  accept: () => void;
}

export async function inspectHostKey(
  input: TrustHostInput,
  deps: ActionDeps,
): Promise<ActionOutcome<TrustHostResult>> {
  try {
    refreshConfig(deps.config);
    const server = deps.config.servers.find((s) => s.id === input.serverId);
    if (!server) {
      return { ok: false, message: `Server '${input.serverId}' not found in configuration` };
    }

    let sock;
    if (input.via) {
      const jump = await ensureConnected(input.via, deps);
      if (!jump.success) return connectionFailure(jump.errorInfo);
      sock = await createJumpStream(jump.session, server.host, server.port);
    }

    const owner = { serverId: server.id, host: server.host, port: server.port };
    const store = new HostKeyStore();
    const trust = loadHostKeyTrust(owner, store);
    const key = await scanHostKey({
      ...owner,
      username: server.username,
      timeoutMs: (server.timeouts?.connection ?? DEFAULT_SCAN_TIMEOUT_SECONDS) * 1000,
      knownKeys: trust.expected,
      sock,
    });

    return {
      ok: true,
      data: {
        serverId: server.id,
        address: `${server.host}:${server.port}`,
        verdict: server.hostKeyCheck === 'off' ? 'unchecked' : judgeHostKey(key, trust),
        expected: trust.expected.map(describeHostKey),
        presented: describeHostKey(key),
        accept: () => store.save(owner, key),
      },
    };
  } catch (error) {
    return failureFrom(error);
  }
}
