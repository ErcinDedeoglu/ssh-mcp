// Agent forwarding through the real CLI: does the remote shell get an agent socket?
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { runCli } from './cli.helpers.js';
import { isDockerRunning } from './ssh.setup.js';

const TARGET = 'test-server-1';
const SHOW_SOCKET = 'echo "socket=[$SSH_AUTH_SOCK]"';

describe.skipIf(!isDockerRunning())('E2E CLI agent forwarding', () => {
  // sshd creates the remote socket when asked, whether or not an agent answers here
  beforeEach(() => vi.stubEnv('SSH_AUTH_SOCK', '/tmp/ssh-mcp-test-agent.sock'));
  afterEach(() => vi.unstubAllEnvs());

  it('gives a plain exec no agent', async () => {
    const result = await runCli(['exec', TARGET, SHOW_SOCKET]);
    expect(result.code).toBe(0);
    expect(result.stdout).toContain('socket=[]');
  });

  it('gives an exec through a jump host no agent', async () => {
    const result = await runCli(['jump', TARGET, 'jump-target-internal', SHOW_SOCKET]);
    expect(result.code).toBe(0);
    expect(result.stdout).toContain('socket=[]');
  });

  it('forwards the agent with --agent-forward', async () => {
    const result = await runCli(['exec', TARGET, SHOW_SOCKET, '--agent-forward']);
    expect(result.code).toBe(0);
    expect(result.stdout).toMatch(/socket=\[\/\S+\]/);
  });
});
