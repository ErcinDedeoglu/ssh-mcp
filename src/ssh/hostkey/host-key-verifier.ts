// Connects the trust decision to ssh2: runs during the handshake, before any credential is sent.
import type { ConnectConfig } from 'ssh2';
import { describeHostKey, preferredHostKeyAlgorithms } from './host-key.js';
import type { HostKeyOwner, HostKeyStore } from './host-key-store.js';
import { judgeHostKey, loadHostKeyTrust } from './host-key-trust.js';

export class HostKeyRejectedError extends Error {
  override readonly name = 'HostKeyRejectedError';
}

export interface HostKeyVerifierOptions {
  owner: HostKeyOwner;
  store: HostKeyStore;
  /** What the user runs to accept a changed key, shown in the error. */
  trustCommand: string;
  onNotice?: (message: string) => void;
}

export class HostKeyVerifier {
  /** Why the last handshake was refused; ssh2 itself only says "Host denied". */
  failure: Error | undefined;
  private notice: string | undefined;
  private readonly options: HostKeyVerifierOptions;

  constructor(options: HostKeyVerifierOptions) {
    this.options = options;
  }

  /** ssh2 options for one connection attempt. Never throws: reconnects call it from a timer. */
  connectOptions(): Pick<ConnectConfig, 'algorithms' | 'hostVerifier'> {
    this.failure = undefined;
    const hostVerifier = (key: Buffer): boolean => this.verify(key);
    try {
      const { expected } = loadHostKeyTrust(this.options.owner, this.options.store);
      return {
        algorithms: { serverHostKey: preferredHostKeyAlgorithms(expected) },
        hostVerifier,
      };
    } catch {
      return { hostVerifier }; // verify() meets the same problem and refuses the key
    }
  }

  /** The first-connection message, once. */
  takeNotice(): string | undefined {
    const notice = this.notice;
    this.notice = undefined;
    return notice;
  }

  private verify(key: Buffer): boolean {
    const { owner, store } = this.options;
    try {
      const trust = loadHostKeyTrust(owner, store);
      const verdict = judgeHostKey(key, trust);
      if (verdict === 'new') this.remember(key);
      if (verdict === 'trusted' || verdict === 'new') return true;
      this.failure = new HostKeyRejectedError(
        verdict === 'revoked' ? this.revokedMessage(key) : this.changedMessage(key, trust.expected),
      );
    } catch (error) {
      this.failure = error instanceof Error ? error : new Error(String(error));
    }
    return false;
  }

  private remember(key: Buffer): void {
    const { owner, store, onNotice } = this.options;
    const seen = `First connection to '${owner.serverId}' (${owner.host}:${owner.port}): host key ${describeHostKey(key)}`;
    try {
      store.save(owner, key);
      this.notice = `${seen} saved. Later connections are refused if it changes.`;
    } catch (error) {
      // A read-only config folder must not stop connections that worked before
      const reason = error instanceof Error ? error.message : String(error);
      this.notice = `${seen} could not be saved, so a change will go unnoticed: ${reason}`;
    }
    onNotice?.(this.notice);
  }

  private changedMessage(key: Buffer, expected: Buffer[]): string {
    const { owner, trustCommand } = this.options;
    return (
      `The host key of '${owner.serverId}' (${owner.host}:${owner.port}) has changed. ` +
      `Expected ${expected.map(describeHostKey).join(' or ')}, got ${describeHostKey(key)}. ` +
      'The server was rebuilt, or someone is intercepting the connection. No credentials were sent. ' +
      'Agents: do not retry or work around this; ask the user. ' +
      `If the change is expected, the user runs this in a terminal: ${trustCommand}`
    );
  }

  private revokedMessage(key: Buffer): string {
    const { owner } = this.options;
    return (
      `The host key ${describeHostKey(key)} of '${owner.serverId}' (${owner.host}:${owner.port}) ` +
      'is marked @revoked in ~/.ssh/known_hosts. No credentials were sent. Do not connect; ask the user.'
    );
  }
}
