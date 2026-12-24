import * as fs from 'node:fs';
import * as path from 'node:path';
import { afterEach, beforeEach, describe, expect, it } from 'vitest';
import { HostKeyStore } from '../../../../src/ssh/hostkey/host-key-store.js';
import { judgeHostKey } from '../../../../src/ssh/hostkey/host-key-trust.js';
import { createHostKey, createTempHome } from '../_fixtures/ssh-test-server.js';

const owner = { serverId: 'staging', host: '10.0.0.1', port: 22 };

describe('HostKeyStore', () => {
  const first = createHostKey().blob;
  const second = createHostKey().blob;
  let dir: string;
  let store: HostKeyStore;

  beforeEach(() => {
    dir = createTempHome();
    store = new HostKeyStore(path.join(dir, 'nested', 'known-hosts.jsonl'));
  });
  afterEach(() => fs.rmSync(dir, { recursive: true, force: true }));

  it('returns the last key saved for a server', () => {
    expect(store.find(owner)).toBeUndefined();
    store.save(owner, first);
    store.save(owner, second);
    expect(store.find(owner)).toEqual(second);
  });

  it('keeps servers with the same id but another address apart', () => {
    store.save(owner, first);
    expect(store.find({ ...owner, host: '10.0.0.2' })).toBeUndefined();
    expect(store.find({ ...owner, port: 2222 })).toBeUndefined();
  });

  it.skipIf(process.platform === 'win32')('is private to the user', () => {
    store.save(owner, first);
    expect(fs.statSync(store.file).mode & 0o777).toBe(0o600);
  });

  it('names the damaged line', () => {
    store.save(owner, first);
    fs.appendFileSync(store.file, 'oops\n');
    expect(() => store.find(owner)).toThrow(/line 2/);
  });

  it('puts a revoked key above a trusted one', () => {
    expect(judgeHostKey(first, { expected: [first], revoked: [first] })).toBe('revoked');
    expect(judgeHostKey(first, { expected: [first], revoked: [] })).toBe('trusted');
    expect(judgeHostKey(first, { expected: [], revoked: [] })).toBe('new');
    expect(judgeHostKey(first, { expected: [second], revoked: [] })).toBe('changed');
  });
});
