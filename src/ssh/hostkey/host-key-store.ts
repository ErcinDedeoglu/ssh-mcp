/**
 * Host keys ssh-mcp saved itself: <config-dir>/known-hosts.jsonl, one record per line.
 * Append-only, the last record of a server wins: parallel CLI processes never lose each other's keys.
 */
import * as fs from 'node:fs';
import * as path from 'node:path';
import { getConfigPath } from '../../config/path.js';

/** Host and port are part of the identity: two projects may both call a server "staging". */
export interface HostKeyOwner {
  serverId: string;
  host: string;
  port: number;
}

interface HostKeyRecord extends HostKeyOwner {
  key: string;
  savedAt: string;
}

export class HostKeyStore {
  readonly file: string;

  constructor(file = path.join(path.dirname(getConfigPath()), 'known-hosts.jsonl')) {
    this.file = file;
  }

  /** Throws when the file is damaged: guessing would silently trust any key. */
  find(owner: HostKeyOwner): Buffer | undefined {
    if (!fs.existsSync(this.file)) return undefined;
    const lines = fs.readFileSync(this.file, 'utf-8').split('\n');
    let found: Buffer | undefined;
    lines.forEach((line, index) => {
      if (!line.trim()) return;
      const record = this.parse(line, index + 1);
      if (
        record.serverId === owner.serverId &&
        record.host === owner.host &&
        record.port === owner.port
      ) {
        found = Buffer.from(record.key, 'base64');
      }
    });
    return found;
  }

  save(owner: HostKeyOwner, key: Buffer): void {
    const record: HostKeyRecord = {
      serverId: owner.serverId,
      host: owner.host,
      port: owner.port,
      key: key.toString('base64'),
      savedAt: new Date().toISOString(),
    };
    fs.mkdirSync(path.dirname(this.file), { recursive: true, mode: 0o700 });
    fs.appendFileSync(this.file, `${JSON.stringify(record)}\n`, { mode: 0o600 });
  }

  private parse(line: string, lineNumber: number): HostKeyRecord {
    try {
      const record = JSON.parse(line) as HostKeyRecord;
      if (typeof record.key === 'string') return record;
    } catch {
      // Reported below
    }
    throw new Error(
      `Damaged host key record in ${this.file}, line ${lineNumber}. Remove that line and connect again.`,
    );
  }
}
