import { describe, it, expect, beforeEach, vi } from 'vitest';
import { EventEmitter } from 'events';
import {
  waitForInitialPrompt,
  waitForMcpPrompt,
} from '../../../../../src/ssh/shell/session/shell-session.io.js';
import { type ShellStream } from '../../../../../src/ssh/shell/session/shell-session.types.js';
import { MCP_PROMPT } from '../../../../../src/ssh/shell/mcp-prompt.js';

describe('waitForInitialPrompt', () => {
  let mockStream: ShellStream;

  beforeEach(() => {
    mockStream = new EventEmitter() as ShellStream;
  });

  it('waits for $ prompt', async () => {
    const promise = waitForInitialPrompt(mockStream, 5000);

    mockStream.emit('data', Buffer.from('user@host:~$ '));

    await expect(promise).resolves.toBe('user@host:~$ ');
  });

  it('waits for # prompt (root)', async () => {
    const promise = waitForInitialPrompt(mockStream, 5000);

    mockStream.emit('data', Buffer.from('root@host:~# '));

    await expect(promise).resolves.toBe('root@host:~# ');
  });

  it('waits for > prompt', async () => {
    const promise = waitForInitialPrompt(mockStream, 5000);

    mockStream.emit('data', Buffer.from('C:\\Users\\test> '));

    await expect(promise).resolves.toBe('C:\\Users\\test> ');
  });

  it('rejects on timeout', async () => {
    vi.useFakeTimers();

    const promise = waitForInitialPrompt(mockStream, 1000);

    mockStream.emit('data', Buffer.from('no prompt here'));

    vi.advanceTimersByTime(1000);

    await expect(promise).rejects.toThrow('Timeout waiting for shell prompt');

    vi.useRealTimers();
  });

  it('handles prompt with trailing whitespace', async () => {
    const promise = waitForInitialPrompt(mockStream, 5000);

    mockStream.emit('data', Buffer.from('user@host:~$   \n'));

    await expect(promise).resolves.toContain('user@host:~$');
  });

  it('waits for zsh % prompt', async () => {
    const promise = waitForInitialPrompt(mockStream, 5000);

    mockStream.emit('data', Buffer.from('user@host ~ % '));

    await expect(promise).resolves.toBe('user@host ~ % ');
  });

  it('matches zsh prompt wrapped in ANSI escape sequences', async () => {
    const promise = waitForInitialPrompt(mockStream, 5000);

    mockStream.emit('data', Buffer.from('user@host ~ % \x1B[K\x1B[?2004h'));

    await expect(promise).resolves.toBe('user@host ~ % ');
  });

  it('matches zsh prompt with full PROMPT_SP preamble', async () => {
    const promise = waitForInitialPrompt(mockStream, 5000);

    // Exact bytes from macOS zsh: PROMPT_SP preamble + actual prompt + bracketed paste
    const zshOutput =
      '\x1B[1m\x1B[7m%\x1B[27m\x1B[1m\x1B[0m' +
      '                                            ' +
      '\r \r\r' +
      '\x1B[0m\x1B[27m\x1B[24m\x1B[J' +
      'ercin.dedeoglu@sbs-ercin ~ % \x1B[K\x1B[?2004h';
    mockStream.emit('data', Buffer.from(zshOutput));

    await expect(promise).resolves.toContain('ercin.dedeoglu@sbs-ercin ~ % ');
  });
});

describe('waitForMcpPrompt', () => {
  let mockStream: ShellStream;

  beforeEach(() => {
    mockStream = new EventEmitter() as ShellStream;
  });

  it('waits for MCP_PROMPT', async () => {
    const promise = waitForMcpPrompt(mockStream, 5000);

    mockStream.emit('data', Buffer.from(`${MCP_PROMPT} `));

    await expect(promise).resolves.toContain(MCP_PROMPT);
  });

  it('waits for MCP_PROMPT with trailing whitespace', async () => {
    const promise = waitForMcpPrompt(mockStream, 5000);

    mockStream.emit('data', Buffer.from(`${MCP_PROMPT}  \n`));

    await expect(promise).resolves.toContain(MCP_PROMPT);
  });

  it('rejects on timeout', async () => {
    vi.useFakeTimers();

    const promise = waitForMcpPrompt(mockStream, 1000);

    mockStream.emit('data', Buffer.from('wrong prompt$ '));

    vi.advanceTimersByTime(1000);

    await expect(promise).rejects.toThrow('Timeout waiting for shell prompt');

    vi.useRealTimers();
  });

  it('handles MCP_PROMPT in middle of output', async () => {
    const promise = waitForMcpPrompt(mockStream, 5000);

    mockStream.emit('data', Buffer.from('some output\n'));
    mockStream.emit('data', Buffer.from(`${MCP_PROMPT} `));

    await expect(promise).resolves.toContain(MCP_PROMPT);
  });

  it('does not match partial MCP_PROMPT', async () => {
    vi.useFakeTimers();

    const promise = waitForMcpPrompt(mockStream, 1000);

    const partialPrompt = MCP_PROMPT.substring(0, MCP_PROMPT.length - 2);
    mockStream.emit('data', Buffer.from(partialPrompt));

    vi.advanceTimersByTime(1000);

    await expect(promise).rejects.toThrow('Timeout waiting for shell prompt');

    vi.useRealTimers();
  });
});
