// Decides whether a presented host key is trusted: saved by ssh-mcp, or accepted earlier in OpenSSH.
import type { HostKeyOwner, HostKeyStore } from './host-key-store.js';
import { readKnownHosts } from './openssh-known-hosts.js';

export type HostKeyVerdict = 'trusted' | 'new' | 'changed' | 'revoked';

export interface HostKeyTrust {
  expected: Buffer[];
  revoked: Buffer[];
}

export function loadHostKeyTrust(owner: HostKeyOwner, store: HostKeyStore): HostKeyTrust {
  const saved = store.find(owner);
  const known = readKnownHosts(owner.host, owner.port);
  return { expected: saved ? [saved, ...known.trusted] : known.trusted, revoked: known.revoked };
}

/** A key of another type than the known ones counts as changed: we asked for the known types first. */
export function judgeHostKey(key: Buffer, trust: HostKeyTrust): HostKeyVerdict {
  if (trust.revoked.some((k) => k.equals(key))) return 'revoked';
  if (trust.expected.some((k) => k.equals(key))) return 'trusted';
  return trust.expected.length === 0 ? 'new' : 'changed';
}
