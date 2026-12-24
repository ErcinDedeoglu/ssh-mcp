// SSH host key basics: type and fingerprint of a raw key blob, and the algorithms that request it.
import { createHash } from 'node:crypto';
import type { ServerHostKeyAlgorithm } from 'ssh2';

const ALGORITHMS_BY_KEY_TYPE: Record<string, ServerHostKeyAlgorithm[]> = {
  'ssh-ed25519': ['ssh-ed25519'],
  'ecdsa-sha2-nistp256': ['ecdsa-sha2-nistp256'],
  'ecdsa-sha2-nistp384': ['ecdsa-sha2-nistp384'],
  'ecdsa-sha2-nistp521': ['ecdsa-sha2-nistp521'],
  'ssh-rsa': ['rsa-sha2-512', 'rsa-sha2-256', 'ssh-rsa'],
};

/** Key types ssh2 can verify; others in known_hosts (sk-*, ssh-dss) can never be presented to us. */
export function isSupportedKeyType(type: string): boolean {
  return type in ALGORITHMS_BY_KEY_TYPE;
}

/** The type is the blob's first length-prefixed string (RFC 4253, 6.6). */
export function hostKeyType(key: Buffer): string {
  return key.subarray(4, 4 + key.readUInt32BE(0)).toString('latin1');
}

/** Same format as `ssh-keygen -lf`: SHA256:<base64 without padding>. */
export function hostKeyFingerprint(key: Buffer): string {
  return `SHA256:${createHash('sha256').update(key).digest('base64').replace(/=+$/, '')}`;
}

export function describeHostKey(key: Buffer): string {
  return `${hostKeyFingerprint(key)} (${hostKeyType(key)})`;
}

/**
 * All algorithms, those of the known keys first: a server with several host keys
 * then presents the one on record instead of looking like it changed.
 */
export function preferredHostKeyAlgorithms(knownKeys: Buffer[]): ServerHostKeyAlgorithm[] {
  const known = new Set(knownKeys.map(hostKeyType));
  const types = Object.keys(ALGORITHMS_BY_KEY_TYPE);
  return [...types.filter((t) => known.has(t)), ...types.filter((t) => !known.has(t))].flatMap(
    (t) => ALGORITHMS_BY_KEY_TYPE[t],
  );
}
