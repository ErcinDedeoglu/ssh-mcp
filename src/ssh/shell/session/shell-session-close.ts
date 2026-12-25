// Tells a shell that ended by itself from a lost connection.
import type { ShellStream } from './shell-session.types.js';

/** Passes the shell's exit code, or undefined when the connection was lost or the shell killed. */
export function onShellClosed(
  stream: ShellStream,
  handler: (exitCode: number | undefined) => void,
): void {
  let exitCode: number | undefined;
  stream.on('exit', (code: number | null) => (exitCode = code ?? undefined));
  stream.on('close', () => handler(exitCode));
}
