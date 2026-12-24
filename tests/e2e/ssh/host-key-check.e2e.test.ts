// Host key check through the real CLI against the Docker SSH servers.
import * as fs from 'node:fs';
import * as path from 'node:path';
import { afterEach, beforeAll, beforeEach, describe, expect, it } from 'vitest';
import { HostKeyStore } from '../../../src/ssh/hostkey/host-key-store.js';
import { parseJson, runCli, waitFor } from './cli.helpers.js';
import {
  getShardConfigPath,
  getShardHostKeyFile,
  isDockerRunning,
  loadTestConfigFull,
} from './ssh.setup.js';

const TARGET = 'test-server-1';
const JUMP_TARGET = 'jump-target-internal';

describe.skipIf(!isDockerRunning())('E2E host key check', () => {
  let otherKey: Buffer;

  function forgetKeys(): void {
    fs.rmSync(getShardHostKeyFile(), { force: true });
  }

  /** Makes the record disagree with the server, as after a rebuild or an interception. */
  function recordOtherKey(serverId: string): void {
    const { host, port } = loadTestConfigFull().servers.find((s) => s.id === serverId)!;
    new HostKeyStore(getShardHostKeyFile()).save({ serverId, host, port }, otherKey);
  }

  function setHostKeyCheck(value: 'on' | 'off'): void {
    const config = loadTestConfigFull();
    for (const server of config.servers) server.hostKeyCheck = value;
    fs.writeFileSync(getShardConfigPath(), JSON.stringify(config));
  }

  beforeAll(() => {
    const file = path.join(import.meta.dirname, '../keys/test_key.pub');
    otherKey = Buffer.from(fs.readFileSync(file, 'utf-8').split(' ')[1], 'base64');
  });
  beforeEach(forgetKeys);
  afterEach(() => {
    forgetKeys();
    setHostKeyCheck('on');
  });

  it('announces the key on first use only', async () => {
    const first = await runCli(['exec', TARGET, 'echo hi', '--json']);
    expect(first.code).toBe(0);
    expect(first.stderr).toContain('First connection');
    expect(parseJson<{ notice: string }>(first.stdout).notice).toMatch(/SHA256:\S+ .*saved/);

    const second = await runCli(['exec', TARGET, 'echo hi', '--json']);
    expect(second.code).toBe(0);
    expect(second.stderr).toBe('');
    expect(parseJson<object>(second.stdout)).not.toHaveProperty('notice');
  });

  it('refuses a changed key, and trust saves nothing without a terminal', async () => {
    recordOtherKey(TARGET);
    const refused = await runCli(['exec', TARGET, 'echo hi', '--json']);
    expect(refused.code).toBe(1);
    expect(parseJson<{ error: string }>(refused.stderr).error).toBe('host_key_rejected');
    expect(refused.stderr).toContain(`ssh-mcp trust ${TARGET}`);

    const before = fs.readFileSync(getShardHostKeyFile(), 'utf-8');
    const trust = await runCli(['trust', TARGET]);
    expect(trust.code).toBe(1);
    expect(trust.stdout).toContain('presented: SHA256:');
    expect(fs.readFileSync(getShardHostKeyFile(), 'utf-8')).toBe(before);
  });

  it('checks the target behind a jump host', async () => {
    recordOtherKey(JUMP_TARGET);
    const refused = await runCli(['jump', TARGET, JUMP_TARGET, 'echo hi']);
    expect(refused.code).toBe(1);
    expect(refused.stderr).toContain(`ssh-mcp trust ${JUMP_TARGET} --via ${TARGET}`);

    const trust = await runCli(['trust', JUMP_TARGET, '--via', TARGET]);
    expect(trust.stdout).toContain('presented: SHA256:');
  });

  it('checks background jobs', async () => {
    recordOtherKey(TARGET);
    const started = await runCli(['exec', TARGET, 'echo hi', '--bg', '--json']);
    const { jobId } = parseJson<{ jobId: string }>(started.stdout);
    const job = await waitFor(async () => {
      const check = await runCli(['job', 'check', jobId, '--json']);
      const result = parseJson<{ status: string; error?: string }>(check.stdout);
      return result.status === 'failed' ? result : undefined;
    });
    expect(job?.error).toContain('has changed');
  });

  it('connects regardless of the key when the check is off', async () => {
    recordOtherKey(TARGET);
    setHostKeyCheck('off');
    const result = await runCli(['exec', TARGET, 'echo hi']);
    expect(result.code).toBe(0);
    expect(result.stderr).toBe('');
  });
});
