// A shell that ends by itself is a result; a lost connection is an error.
import { EventEmitter } from 'node:events';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ShellSession } from '../../../../../src/ssh/shell/session/shell-session.js';

const streams = vi.hoisted(() => [] as EventEmitter[]);

vi.mock('../../../../../src/ssh/shell/session/shell-session.io.js', () => ({
  createShellStream: () => {
    const stream = Object.assign(new EventEmitter(), { write: vi.fn(), end: vi.fn() });
    streams.push(stream);
    return Promise.resolve(stream);
  },
  waitForInitialPrompt: () => Promise.resolve('$ '),
  waitForMcpPrompt: () => Promise.resolve('__MCP_PROMPT__'),
}));

describe('ShellSession when the shell closes', () => {
  let session: ShellSession;
  let stream: EventEmitter;

  beforeEach(async () => {
    session = new ShellSession({ stallTimeoutMs: null });
    await session.initialize({} as never);
    stream = streams.at(-1)!;
  });

  it('returns output and status of a command that ends the shell', async () => {
    const result = session.execute('echo a; exit 7');
    stream.emit('data', Buffer.from('a\r\n'));
    stream.emit('exit', 7);
    stream.emit('close');

    await expect(result).resolves.toMatchObject({ stdout: 'a', exitCode: 7 });
    expect(session.isReady).toBe(false);
  });

  it.each([
    ['the connection is lost', []],
    ['the shell is killed', [null, 'KILL']],
  ])('fails when %s', async (_name, exit) => {
    const result = session.execute('sleep 5');
    if (exit.length > 0) stream.emit('exit', ...exit);
    stream.emit('close');
    await expect(result).rejects.toThrow('Shell session closed unexpectedly');
  });

  it('fails the commands still waiting behind it', async () => {
    const first = session.execute('exit 0');
    const second = session.execute('echo never');
    stream.emit('exit', 0);
    stream.emit('close');
    await expect(first).resolves.toMatchObject({ exitCode: 0 });
    await expect(second).rejects.toThrow('Shell session closed unexpectedly');
  });
});
