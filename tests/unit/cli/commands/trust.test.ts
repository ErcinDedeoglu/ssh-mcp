import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { TrustHostResult } from '../../../../src/actions/trust-host.js';

const inspectHostKeyMock = vi.hoisted(() => vi.fn());
const questionMock = vi.hoisted(() => vi.fn());

vi.mock('../../../../src/actions/trust-host.js', () => ({ inspectHostKey: inspectHostKeyMock }));
vi.mock('../../../../src/cli/context.js', () => ({ buildCliDeps: vi.fn(), cleanupCli: vi.fn() }));
vi.mock('node:readline/promises', () => ({
  createInterface: () => ({ question: questionMock, close: vi.fn() }),
}));

const { registerTrustCommand } = await import('../../../../src/cli/commands/trust.js');
const { captureConsole, runCapturingExit, ok, fail } =
  await import('../_fixtures/cli-command.helpers.js');

describe('trust command handler', () => {
  let cap: ReturnType<typeof captureConsole>;
  let accept: ReturnType<typeof vi.fn>;
  const tty = { in: process.stdin.isTTY, out: process.stdout.isTTY };

  beforeEach(() => {
    cap = captureConsole();
    accept = vi.fn();
    questionMock.mockReset();
    setTerminal(true, true);
  });
  afterEach(() => {
    cap.restore();
    setTerminal(tty.in, tty.out);
  });

  function setTerminal(input: boolean, output: boolean): void {
    process.stdin.isTTY = input;
    process.stdout.isTTY = output;
  }

  async function run(
    verdict: TrustHostResult['verdict'],
    args: string[] = [],
  ): Promise<number | undefined> {
    const data = { serverId: 'box', address: 'h:22', verdict, expected: ['SHA256:old'] };
    inspectHostKeyMock.mockResolvedValue(ok({ ...data, presented: 'SHA256:new', accept }));
    return runCapturingExit(registerTrustCommand, ['trust', 'box', ...args]);
  }

  it('shows both fingerprints and saves the key after "yes"', async () => {
    questionMock.mockResolvedValue('yes');
    expect(await run('changed')).toBe(0);
    expect(cap.logs.join('\n')).toContain('SHA256:old');
    expect(cap.logs.join('\n')).toContain('SHA256:new');
    expect(accept).toHaveBeenCalledOnce();
  });

  it.each(['y', 'no', ''])('saves nothing after "%s"', async (answer) => {
    questionMock.mockResolvedValue(answer);
    expect(await run('changed')).toBe(1);
    expect(accept).not.toHaveBeenCalled();
  });

  it.each([
    ['stdin', false, true],
    ['stdout', true, false],
  ])('never saves when %s is not a terminal', async (_name, input, output) => {
    setTerminal(input, output);
    expect(await run('changed')).toBe(1);
    expect(questionMock).not.toHaveBeenCalled();
    expect(accept).not.toHaveBeenCalled();
  });

  it.each([
    ['trusted', 0],
    ['unchecked', 0],
    ['revoked', 1],
  ] as const)('asks nothing for a %s key', async (verdict, code) => {
    expect(await run(verdict)).toBe(code);
    expect(questionMock).not.toHaveBeenCalled();
    expect(accept).not.toHaveBeenCalled();
  });

  it('passes the jump host on and reports a failed lookup', async () => {
    await run('trusted', ['--via', 'bastion']);
    expect(inspectHostKeyMock.mock.lastCall?.[0]).toEqual({ serverId: 'box', via: 'bastion' });
    inspectHostKeyMock.mockResolvedValue(fail('unreachable'));
    expect(await runCapturingExit(registerTrustCommand, ['trust', 'box'])).toBe(1);
    expect(cap.errors.join('\n')).toContain('unreachable');
  });
});
