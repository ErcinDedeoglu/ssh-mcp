// A real in-process SSH server whose host keys can be chosen, and a temporary home for the key files.
import * as fs from 'node:fs';
import type { AddressInfo, Socket } from 'node:net';
import * as os from 'node:os';
import * as path from 'node:path';
import ssh2 from 'ssh2';
import type { ServerConfig } from '../../../../src/config/types.js';

export interface TestHostKey {
  privateKey: string;
  /** Raw public key blob, as ssh2 hands it to the verifier. */
  blob: Buffer;
  /** `<type> <base64>`, as in known_hosts. */
  line: string;
}

function generateKeyPair(type: 'ed25519' | 'rsa'): { private: string; public: string } {
  for (;;) {
    const pair =
      type === 'rsa'
        ? ssh2.utils.generateKeyPairSync('rsa', { bits: 2048 })
        : ssh2.utils.generateKeyPairSync('ed25519');
    // ssh2 1.17 now and then writes a key it cannot read back
    if (!(ssh2.utils.parseKey(pair.private) instanceof Error)) return pair;
  }
}

export function createHostKey(type: 'ed25519' | 'rsa' = 'ed25519'): TestHostKey {
  const pair = generateKeyPair(type);
  const line = pair.public.trim().split(' ').slice(0, 2).join(' ');
  return { privateKey: pair.private, line, blob: Buffer.from(line.split(' ')[1], 'base64') };
}

/** Retries: after a restart another process can hold the freed port for a moment. */
async function listen(server: ssh2.Server, port: number): Promise<void> {
  for (let attempt = 1; ; attempt++) {
    try {
      await new Promise<void>((resolve, reject) => {
        server.once('error', reject);
        server.listen(port, '127.0.0.1', () => {
          server.removeListener('error', reject);
          resolve();
        });
      });
      return;
    } catch (error) {
      if ((error as NodeJS.ErrnoException).code !== 'EADDRINUSE' || attempt === 40) throw error;
      await new Promise((resolve) => setTimeout(resolve, 50));
    }
  }
}

export class TestSshServer {
  authAttempts = 0;
  connections = 0;
  agentRequests = 0;
  /** Like sshd for a key limited with `restrict`. */
  refuseAgentForwarding = false;
  port = 0;
  private server: ssh2.Server | undefined;
  private sockets = new Set<Socket>();

  async start(keys: TestHostKey[]): Promise<void> {
    const server = new ssh2.Server({ hostKeys: keys.map((k) => k.privateKey) }, (client) => {
      client.on('authentication', (ctx) => {
        this.authAttempts++;
        ctx.accept();
      });
      client.on('error', () => undefined); // Refused handshakes are what we test
      client.on('session', (acceptSession) => {
        const session = acceptSession();
        session.on('pty', (accept) => accept?.());
        session.on('shell', (accept) => accept());
        session.on('auth-agent', (accept, reject) => {
          this.agentRequests++;
          if (this.refuseAgentForwarding) reject?.();
          else accept?.();
        });
      });
    });
    // The net.Server underneath gives the raw sockets, to cut a connection
    const raw = (server as unknown as { _srv: NodeJS.EventEmitter })._srv;
    raw.on('connection', (socket: Socket) => {
      this.connections++;
      this.sockets.add(socket);
      socket.on('close', () => this.sockets.delete(socket));
    });
    await listen(server, this.port);
    this.port = (server.address() as AddressInfo).port;
    this.server = server;
  }

  async stop(): Promise<void> {
    const server = this.server;
    if (!server) return;
    this.server = undefined;
    const closed = new Promise<void>((resolve) => server.close(() => resolve()));
    for (const socket of this.sockets) socket.destroy();
    await closed;
  }

  config(overrides: Partial<ServerConfig> = {}): ServerConfig {
    return {
      id: 'box',
      host: '127.0.0.1',
      port: this.port,
      username: 'tester',
      auth: { password: 'secret' },
      ...overrides,
    };
  }
}

export function createTempHome(): string {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'ssh-mcp-hostkey-'));
  fs.mkdirSync(path.join(home, '.ssh'));
  return home;
}
