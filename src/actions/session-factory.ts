// Creates every SessionKeeper the actions use, so that no connection skips the host key check.
import * as path from 'node:path';
import type { Duplex } from 'node:stream';
import type { Config, ServerConfig } from '../config/types.js';
import { getServerConfigPath } from '../config/loader.js';
import { getConfigPath, hasExplicitConfigOverride } from '../config/path.js';
import type { ForwardRegistry } from '../ssh/forward/forward-registry.js';
import type { RemoteForwardRegistry } from '../ssh/forward/remote-forward-registry.js';
import { HostKeyStore } from '../ssh/hostkey/host-key-store.js';
import { HostKeyVerifier } from '../ssh/hostkey/host-key-verifier.js';
import { SessionKeeper } from '../ssh/session/session.js';

const DEFAULT_IDLE_SECONDS = 900;
const MS_PER_SECOND = 1000;

export interface SessionFactoryDeps {
  config: Config;
  forwardRegistry: ForwardRegistry;
  remoteForwardRegistry?: RemoteForwardRegistry;
}

export interface JumpRoute {
  jumpServerId: string;
  jumpStream: Duplex;
  maxReconnectAttempts: number;
}

/** The exact command for this setup: the same config must be loaded for the same key store. */
function trustCommand(serverId: string, jumpServerId?: string): string {
  const command = `ssh-mcp trust ${serverId}${jumpServerId ? ` --via ${jumpServerId}` : ''}`;
  if (hasExplicitConfigOverride()) return `${command} (with SSH_MCP_CONFIG=${getConfigPath()})`;
  const source = getServerConfigPath(serverId);
  const isProjectServer = source !== undefined && source !== getConfigPath();
  return isProjectServer ? `${command} (inside ${path.dirname(source)})` : command;
}

export function createSession(
  server: ServerConfig,
  deps: SessionFactoryDeps,
  jump?: JumpRoute,
): SessionKeeper {
  const hostKeys =
    server.hostKeyCheck === 'off'
      ? undefined
      : new HostKeyVerifier({
          owner: { serverId: server.id, host: server.host, port: server.port },
          store: new HostKeyStore(),
          trustCommand: trustCommand(server.id, jump?.jumpServerId),
          // stderr reaches the terminal in CLI mode and the client's server log in MCP mode
          onNotice: (message) => process.stderr.write(`${message}\n`),
        });

  const session = new SessionKeeper(server, {
    idleTimeoutMs:
      (server.timeouts?.idle ?? deps.config.defaults?.timeouts?.idle ?? DEFAULT_IDLE_SECONDS) *
      MS_PER_SECOND,
    keys: deps.config.keys,
    hostKeys,
    ...(jump && { jumpStream: jump.jumpStream, maxReconnectAttempts: jump.maxReconnectAttempts }),
  });
  session.on('disconnected', () => {
    deps.forwardRegistry.removeByServer(server.id);
    deps.remoteForwardRegistry?.removeByServer(server.id);
  });
  return session;
}
