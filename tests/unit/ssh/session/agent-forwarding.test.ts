// What a server really receives: agent forwarding only when the shell asks for it.
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { ServerConfig } from '../../../../src/config/types.js';
import { SessionKeeper } from '../../../../src/ssh/session/session.js';
import { createShellStream } from '../../../../src/ssh/shell/session/shell-session.io.js';
import { createHostKey, TestSshServer } from '../_fixtures/ssh-test-server.js';

describe('agent forwarding on a real connection', () => {
  let server: TestSshServer;
  let session: SessionKeeper | undefined;

  beforeEach(async () => {
    vi.stubEnv('SSH_AUTH_SOCK', '/tmp/ssh-mcp-test-agent.sock');
    server = new TestSshServer();
    await server.start([createHostKey()]);
  });

  afterEach(async () => {
    session?.disconnect();
    await server.stop();
    vi.unstubAllEnvs();
  });

  async function openShell(
    options: { agentForward?: boolean },
    config: Partial<ServerConfig> = {},
  ): Promise<unknown> {
    session = new SessionKeeper(server.config(config), { maxReconnectAttempts: 0 });
    await session.connect();
    return createShellStream(session.client, options);
  }

  it.each([
    ['is not set', {}],
    ['is true', { agentForward: true }],
  ])('requests nothing without the flag when config agentForward %s', async (_name, config) => {
    await openShell({}, config);
    expect(server.agentRequests).toBe(0);
  });

  it('requests nothing without the flag when the agent is used to log in', async () => {
    await openShell({}, { auth: { agent: true } });
    expect(server.agentRequests).toBe(0);
  });

  it('requests forwarding when the shell asks for it', async () => {
    await openShell({ agentForward: true });
    expect(server.agentRequests).toBe(1);
  });

  it('never forwards when the config forbids it', async () => {
    await openShell({ agentForward: true }, { agentForward: false });
    expect(server.agentRequests).toBe(0);
  });

  it('opens a plain shell on a server that refuses forwarding', async () => {
    server.refuseAgentForwarding = true;
    await expect(openShell({})).resolves.toBeDefined();
  });

  it('reports the refusal when forwarding was asked for', async () => {
    server.refuseAgentForwarding = true;
    await expect(openShell({ agentForward: true })).rejects.toThrow('agent forwarding');
  });
});
