// The host key check over real handshakes: SessionKeeper against an in-process SSH server.
import * as fs from 'node:fs';
import * as path from 'node:path';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { hostKeyFingerprint } from '../../../../src/ssh/hostkey/host-key.js';
import { HostKeyStore } from '../../../../src/ssh/hostkey/host-key-store.js';
import { HostKeyVerifier } from '../../../../src/ssh/hostkey/host-key-verifier.js';
import { SessionKeeper } from '../../../../src/ssh/session/session.js';
import { createHostKey, createTempHome, TestSshServer } from '../_fixtures/ssh-test-server.js';

const home = vi.hoisted(() => ({ dir: '' }));
vi.mock('../../../../src/config/path.js', () => ({
  expandHome: (p: string) => p.replace('~', home.dir),
  getConfigPath: () => `${home.dir}/config.json`,
}));

describe('host key check on real connections', () => {
  const original = createHostKey();
  const replacement = createHostKey();
  let server: TestSshServer;
  let store: HostKeyStore;
  let sessions: SessionKeeper[];

  beforeEach(async () => {
    home.dir = createTempHome();
    store = new HostKeyStore(path.join(home.dir, 'known-hosts.jsonl'));
    server = new TestSshServer();
    sessions = [];
    await server.start([original]);
  });

  afterEach(async () => {
    for (const session of sessions) session.disconnect();
    await server.stop();
    fs.rmSync(home.dir, { recursive: true, force: true });
  });

  function open(onNotice?: (message: string) => void): SessionKeeper {
    const config = server.config();
    const session = new SessionKeeper(config, {
      baseReconnectDelayMs: 10,
      hostKeys: new HostKeyVerifier({
        owner: { serverId: config.id, host: config.host, port: config.port },
        store,
        trustCommand: 'ssh-mcp trust box',
        onNotice,
      }),
    });
    sessions.push(session);
    return session;
  }

  function writeKnownHosts(line: string): void {
    fs.writeFileSync(path.join(home.dir, '.ssh', 'known_hosts'), `${line}\n`);
  }

  it('saves the key on first connection, says so once, then stays quiet', async () => {
    const onNotice = vi.fn();
    const first = open(onNotice);
    await first.connect();

    expect(onNotice).toHaveBeenCalledTimes(1);
    expect(first.takeHostKeyNotice()).toContain(hostKeyFingerprint(original.blob));
    expect(first.takeHostKeyNotice()).toBeUndefined();

    const second = open(onNotice);
    await second.connect();
    expect(second.takeHostKeyNotice()).toBeUndefined();
    expect(onNotice).toHaveBeenCalledTimes(1);
  });

  it('refuses a changed key before any credential is sent', async () => {
    await open().connect();
    await server.stop();
    await server.start([replacement]);
    server.authAttempts = 0;

    const error = await open()
      .connect()
      .catch((e: Error) => e);

    expect(error).toMatchObject({ name: 'HostKeyRejectedError' });
    const { message } = error as Error;
    expect(message).toContain(hostKeyFingerprint(original.blob));
    expect(message).toContain(hostKeyFingerprint(replacement.blob));
    expect(message).toContain('ssh-mcp trust box');
    expect(server.authAttempts).toBe(0);
  });

  it('connects again once the new key is saved', async () => {
    await open().connect();
    await server.stop();
    await server.start([replacement]);
    store.save({ serverId: 'box', host: '127.0.0.1', port: server.port }, replacement.blob);

    await expect(open().connect()).resolves.toBeUndefined();
  });

  it('stops reconnecting when the key changed while the connection was down', async () => {
    const session = open();
    await session.connect();
    const gaveUp = new Promise((resolve) => session.once('max-retries-reached', resolve));
    await server.stop();
    await server.start([replacement]);
    server.authAttempts = 0;
    server.connections = 0;

    await gaveUp;
    await new Promise((resolve) => setTimeout(resolve, 100));
    expect(server.connections).toBe(1);
    expect(server.authAttempts).toBe(0);
    expect(session.isConnected).toBe(false);
  });

  it('accepts a key from known_hosts without saving or announcing it', async () => {
    writeKnownHosts(`[127.0.0.1]:${server.port} ${original.line}`);
    const session = open();
    await session.connect();

    expect(session.takeHostKeyNotice()).toBeUndefined();
    expect(fs.existsSync(store.file)).toBe(false);
  });

  it('refuses a key that contradicts known_hosts on the very first connection', async () => {
    writeKnownHosts(`[127.0.0.1]:${server.port} ${replacement.line}`);
    await expect(open().connect()).rejects.toThrow('has changed');
    expect(server.authAttempts).toBe(0);
  });

  it('asks for the known key type when the server has several keys', async () => {
    const rsa = createHostKey('rsa');
    await server.stop();
    await server.start([original, rsa]);
    writeKnownHosts(`[127.0.0.1]:${server.port} ${rsa.line}`);

    await expect(open().connect()).resolves.toBeUndefined();
  });

  it('refuses to guess when the saved keys are damaged', async () => {
    fs.writeFileSync(store.file, '{broken\n');
    await expect(open().connect()).rejects.toThrow('Damaged host key record');
    expect(server.authAttempts).toBe(0);
  });

  it('still connects when the key cannot be saved, and says so', async () => {
    vi.spyOn(store, 'save').mockImplementation(() => {
      throw new Error('EROFS: read-only file system');
    });
    const session = open();
    await session.connect();
    expect(session.takeHostKeyNotice()).toContain('could not be saved');
  });
});
