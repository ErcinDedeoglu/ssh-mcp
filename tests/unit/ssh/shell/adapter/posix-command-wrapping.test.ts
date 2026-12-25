// Runs the wrapped commands in a real local shell: the wrapping has to survive any command text.
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import * as fs from 'node:fs';
import * as os from 'node:os';
import * as path from 'node:path';
import { describe, expect, it } from 'vitest';
import { PosixShellAdapter } from '../../../../../src/ssh/shell/adapter/shell-adapter-posix.js';

const MARKER = '__MCP_END_test_abc__';

describe.skipIf(process.platform === 'win32')('POSIX command wrapping in a real shell', () => {
  const adapter = new PosixShellAdapter();

  function run(script: string, env: NodeJS.ProcessEnv = process.env): [string, number] {
    const { stdout } = spawnSync('/bin/sh', { input: script, encoding: 'utf-8', env });
    const [output, exit] = stdout.split(`\n${MARKER}\n`);
    return [output.trimEnd(), Number(exit)];
  }

  it.each([
    ['a comment', 'echo a # note', 'a', 0],
    ['a heredoc', 'cat <<X\nhi\nX', 'hi', 0],
    ['a line break', 'echo a\n', 'a', 0],
    ['nothing but a comment', '# x', '', 0],
    ['single quotes', `echo "it's" 'a b'`, "it's a b", 0],
    ['a failing command', 'echo a; false', 'a', 1],
  ])('reports the end of a command that ends in %s', (_name, command, output, exit) => {
    expect(run(adapter.wrapCommand(command, MARKER))).toEqual([output, exit]);
  });

  it.each([
    ['a script that stops early', 'sh -s', 'set -e\nfalse\necho LEFTOVER\n', '', 1],
    ['a reader of one line', 'head -n 1', 'a\necho LEFTOVER\n', 'a', 0],
    ['a command that ignores input', 'true', 'echo LEFTOVER\n', '', 0],
    ['an exit in the command', 'read a; exit 5', 'x\necho LEFTOVER\n', '', 5],
  ])('never executes input left unread by %s', (_name, command, stdin, output, exit) => {
    expect(run(adapter.wrapCommandWithStdin(command, MARKER, stdin))).toEqual([output, exit]);
  });

  it.each([
    ['text without a line break', Buffer.from('marker')],
    ['nothing', Buffer.alloc(0)],
    ['one line of 100 KB', Buffer.alloc(100_000, 'x')],
    ['every byte value', Buffer.from(Array.from({ length: 2560 }, (_, i) => i % 256))],
  ])('passes %s byte for byte', (_name, stdin) => {
    const hash = `"${process.execPath}" -e 'const h = require("crypto").createHash("md5"); process.stdin.on("data", (d) => h.update(d)).on("end", () => console.log(h.digest("hex")))'`;
    const expected = createHash('md5').update(stdin).digest('hex');
    expect(run(adapter.wrapCommandWithStdin(hash, MARKER, stdin))).toEqual([expected, 0]);
  });

  it('does not run the command when the server has no base64', () => {
    const empty = fs.mkdtempSync(path.join(os.tmpdir(), 'ssh-mcp-nobase64-'));
    const script = adapter.wrapCommandWithStdin('echo RAN', MARKER, 'x');
    expect(run(script, { PATH: empty })).toEqual(['', 127]);
    fs.rmSync(empty, { recursive: true });
  });
});
