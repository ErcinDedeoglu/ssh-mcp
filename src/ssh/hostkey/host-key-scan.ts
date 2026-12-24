// Fetches a server's host key without logging in: the handshake is refused as soon as the key arrives.
import type { Duplex } from 'node:stream';
import { Client } from 'ssh2';
import { preferredHostKeyAlgorithms } from './host-key.js';

export interface HostKeyScanOptions {
  host: string;
  port: number;
  username: string;
  timeoutMs: number;
  /** Keys on record, so the server presents the same type a real connection would see. */
  knownKeys: Buffer[];
  sock?: Duplex;
}

export function scanHostKey(options: HostKeyScanOptions): Promise<Buffer> {
  return new Promise((resolve, reject) => {
    const client = new Client();
    let presented: Buffer | undefined;
    const finish = (error: Error): void => {
      if (presented) resolve(presented);
      else reject(error);
      client.destroy();
    };
    client.on('error', finish);
    client.on('close', () => finish(new Error('Connection closed before the host key arrived')));
    client.connect({
      host: options.host,
      port: options.port,
      username: options.username,
      readyTimeout: options.timeoutMs,
      sock: options.sock,
      algorithms: { serverHostKey: preferredHostKeyAlgorithms(options.knownKeys) },
      hostVerifier: (key: Buffer): boolean => {
        presented = key;
        return false;
      },
    });
  });
}
