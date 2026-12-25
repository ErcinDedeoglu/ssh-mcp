import { ensureConnected, connectionFailure } from './ensure-connected.js';
import { getOrCreateShell, resolveTimeoutMs, resolveStallTimeoutMs } from './shell-acquisition.js';
import { failureFrom, type ActionDeps, type ActionOutcome } from './types.js';
import { DEFAULT_MAX_OUTPUT_LENGTH, truncateOutput } from '../output/truncation.js';

export interface ExecuteInput {
  serverId: string;
  command: string;
  stdin?: string | Buffer;
  timeout?: number;
  stallTimeout?: number | null;
  maxOutputLength?: number;
  agentForward?: boolean;
}

export interface ExecuteResult {
  serverId: string;
  command: string;
  stdout: string;
  stderr: string;
  exitCode: number | null;
  truncated: boolean;
  notice?: string;
}

export async function executeCommand(
  input: ExecuteInput,
  deps: ActionDeps,
): Promise<ActionOutcome<ExecuteResult>> {
  try {
    const { serverId, command, stdin, timeout, stallTimeout, maxOutputLength, agentForward } =
      input;

    const connectionResult = await ensureConnected(serverId, {
      config: deps.config,
      pool: deps.pool,
      forwardRegistry: deps.forwardRegistry,
    });
    if (!connectionResult.success) {
      return connectionFailure(connectionResult.errorInfo);
    }

    const { session, serverConfig } = connectionResult;

    const configAllowsAgentForward = serverConfig.agentForward ?? true;
    const effectiveAgentForward = configAllowsAgentForward && (agentForward ?? false);
    const { shell, recreated } = await getOrCreateShell(
      serverId,
      session.client,
      deps.shellRegistry,
      {
        agentForward: effectiveAgentForward,
        shellType: serverConfig.shell,
        serverConfig,
      },
    );
    const timeoutMs = resolveTimeoutMs(timeout, serverConfig, deps.config);
    const stallTimeoutMs = resolveStallTimeoutMs(stallTimeout);

    const result = await shell.execute(command, { timeoutMs, stallTimeoutMs, stdin });
    session.touch();

    const effectiveMaxOutputLength = maxOutputLength ?? DEFAULT_MAX_OUTPUT_LENGTH;
    const { text: stdout, truncated } = truncateOutput(result.stdout, effectiveMaxOutputLength);

    const data: ExecuteResult = {
      serverId,
      command,
      stdout,
      stderr: result.stderr,
      exitCode: result.exitCode,
      truncated,
    };
    const notices = [
      session.takeHostKeyNotice(),
      recreated
        ? 'Shell recreated with agent forwarding enabled (previous cwd/env state lost)'
        : undefined,
      shell.isReady
        ? undefined
        : 'The command ended the shell (exit, or a failure under set -e); cwd/env state is lost',
    ].filter((notice) => notice !== undefined);
    if (notices.length > 0) data.notice = notices.join(' ');

    return { ok: true, data };
  } catch (error) {
    return failureFrom(error);
  }
}
