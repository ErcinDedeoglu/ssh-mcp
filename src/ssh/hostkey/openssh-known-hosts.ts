// Reads the user's OpenSSH known_hosts file. Never writes it.
import { createHmac } from 'node:crypto';
import * as fs from 'node:fs';
import { expandHome } from '../../config/path.js';
import { isSupportedKeyType } from './host-key.js';

const KNOWN_HOSTS_PATH = '~/.ssh/known_hosts';
const DEFAULT_SSH_PORT = 22;

export interface KnownHostKeys {
  trusted: Buffer[];
  revoked: Buffer[];
}

function matchesPattern(name: string, pattern: string): boolean {
  const source = pattern
    .toLowerCase()
    .replace(/[.+^${}()|[\]\\]/g, '\\$&')
    .replace(/\*/g, '.*')
    .replace(/\?/g, '.');
  return new RegExp(`^${source}$`).test(name);
}

function matchesHosts(name: string, hosts: string): boolean {
  if (hosts.startsWith('|1|')) {
    const [, , salt, hash] = hosts.split('|');
    if (!salt || !hash) return false; // Damaged line: skip it, as ssh does
    return createHmac('sha1', Buffer.from(salt, 'base64')).update(name).digest('base64') === hash;
  }
  const patterns = hosts.split(',');
  if (patterns.some((p) => p.startsWith('!') && matchesPattern(name, p.slice(1)))) return false;
  return patterns.some((p) => !p.startsWith('!') && matchesPattern(name, p));
}

export function parseKnownHosts(content: string, host: string, port: number): KnownHostKeys {
  const bare = host.toLowerCase();
  const name = port === DEFAULT_SSH_PORT ? bare : `[${bare}]:${port}`;
  const keys: KnownHostKeys = { trusted: [], revoked: [] };

  for (const line of content.split(/\r?\n/)) {
    const fields = line.trim().split(/\s+/);
    const marker = fields[0].startsWith('@') ? fields.shift() : undefined;
    const [hosts, type, key] = fields;
    if (!key || hosts.startsWith('#') || !isSupportedKeyType(type)) continue;
    // ssh2 cannot check certificates, so a certificate authority says nothing about a plain key
    if (marker !== undefined && marker !== '@revoked') continue;
    if (!matchesHosts(name, hosts)) continue;
    (marker ? keys.revoked : keys.trusted).push(Buffer.from(key, 'base64'));
  }
  return keys;
}

export function readKnownHosts(host: string, port: number): KnownHostKeys {
  let content: string;
  try {
    content = fs.readFileSync(expandHome(KNOWN_HOSTS_PATH), 'utf-8');
  } catch {
    return { trusted: [], revoked: [] }; // Many users never ran ssh on this machine
  }
  return parseKnownHosts(content, host, port);
}
