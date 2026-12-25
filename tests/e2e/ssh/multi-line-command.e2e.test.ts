// Multi-line commands: the shell prompts between the lines, and none of that may reach stdout.
import { execFileSync } from 'node:child_process';
import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';
import { describe, expect, it } from 'vitest';
import { parseJson, runCli } from './cli.helpers.js';
import { isDockerRunning } from './ssh.setup.js';

const TARGET = 'test-server-1';

describe.skipIf(!isDockerRunning())('E2E multi-line commands', () => {
  async function run(command: string): Promise<string> {
    const result = await runCli(['exec', TARGET, command, '--json']);
    expect(result.code).toBe(0);
    return parseJson<{ stdout: string }>(result.stdout).stdout.replace(/\r\n/g, '\n');
  }

  it.each([
    ['separate lines', 'echo one\necho two', 'one\ntwo'],
    ['lines without a final line break', 'printf one\nprintf two', 'onetwo'],
    ['an if block', 'if test -e /nope; then\n  echo present\nelse\n  echo absent\nfi', 'absent'],
    ['a loop', 'for i in 1 2; do\n  echo $i\ndone\necho end', '1\n2\nend'],
    ['an open quote', 'echo "a\nb"', 'a\nb'],
    ['a line continuation', 'echo a \\\n  b', 'a b'],
  ])('returns only the output of %s', async (_name, command, expected) => {
    expect(await run(command)).toBe(expected);
  });

  it('keeps marker-like text that the command prints itself', async () => {
    expect(await run('echo "x __MCP_PROMPT__ y"\necho z')).toBe('x __MCP_PROMPT__ y\nz');
  });

  it('works after set -u and leaves PS1 set for startup scripts', async () => {
    expect(await run('set -u\ntest -n "$PS1" && echo ok')).toBe('ok');
  });

  it.each([
    ['a comment', 'echo a # note', 'a'],
    ['a heredoc', 'cat <<X\nhi\nX', 'hi'],
    ['a line break', 'echo a\n', 'a'],
  ])('does not hang on a command that ends in %s', async (_name, command, expected) => {
    expect(await run(command)).toBe(expected);
  });

  it('never executes stdin that the command leaves unread', async () => {
    const file = `/tmp/leftover-${Date.now()}`;
    const input = `set -e\nfalse\ntouch ${file}\n`;
    const result = await runCli(['exec', TARGET, 'bash -s', '--stdin'], { input });
    expect(result.code).toBe(1);
    expect(await run(`test -e ${file} && echo EXECUTED || echo safe`)).toBe('safe');
  });

  it.each([
    ['ignores it', 'true', 0],
    ['fails before reading it', 'cat > /nope/x', 1],
    ['does not exist', 'no-such-command', 127],
  ])('never executes stdin of a command that %s', async (_name, command, code) => {
    const file = `/tmp/unread-${Date.now()}`;
    const result = await runCli(['exec', TARGET, command, '--stdin'], { input: `touch ${file}\n` });
    expect(result.code).toBe(code);
    expect(await run(`test -e ${file} && echo EXECUTED || echo safe`)).toBe('safe');
  });

  it('unpacks a tar archive from stdin', async () => {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'ssh-mcp-tar-'));
    fs.writeFileSync(path.join(dir, 'script.sh'), 'set -eu\necho unpacked\n');
    const input = execFileSync('tar', ['-C', dir, '-cf', '-', 'script.sh']);
    fs.rmSync(dir, { recursive: true });

    const target = `/tmp/tar-${Date.now()}`;
    const command = `mkdir ${target} && tar -C ${target} -xf -`;
    expect((await runCli(['exec', TARGET, command, '--stdin'], { input })).code).toBe(0);
    expect(await run(`sh ${target}/script.sh`)).toBe('unpacked');
  });

  it.each([
    ['a failure under set -e', 'set -eu; echo a; false; echo NO', 1, 'a'],
    ['exit', 'echo a; exit 7', 7, 'a'],
    ['an unset variable under set -u', 'set -u; echo "$NOPE_X"; echo NO', 1, 'unbound variable'],
  ])('reports %s as JSON', async (_name, command, exitCode, output) => {
    const result = await runCli(['exec', TARGET, command, '--json']);
    const data = parseJson<{ stdout: string; exitCode: number }>(result.stdout);
    expect(data.exitCode).toBe(exitCode);
    expect(data.stdout).toContain(output);
    expect(data.stdout).not.toMatch(/NO$|logout/);
  });
});
