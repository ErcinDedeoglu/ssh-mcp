// Builds the queue entry for one command from its options and the session defaults.
import { generateMarker } from './shell-output-parser.js';
import type {
  ExecuteOptions,
  PendingCommand,
  ResolvedShellOptions,
} from './shell-session.types.js';

export function createPendingCommand(
  command: string,
  options: ExecuteOptions | number | undefined,
  defaults: ResolvedShellOptions,
  settle: Pick<PendingCommand, 'resolve' | 'reject'>,
): PendingCommand {
  const opts = typeof options === 'number' ? { timeoutMs: options } : (options ?? {});
  return {
    command,
    marker: generateMarker(),
    timeoutMs: opts.timeoutMs ?? defaults.timeoutMs,
    stallTimeoutMs:
      opts.stallTimeoutMs === undefined ? defaults.stallTimeoutMs : opts.stallTimeoutMs,
    stdin: opts.stdin,
    onOutput: opts.onOutput,
    ...settle,
  };
}
