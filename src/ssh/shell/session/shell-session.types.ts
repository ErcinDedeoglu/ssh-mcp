// ShellSession types and constants.
import type { ClientChannel } from 'ssh2';

export const DEFAULT_SHELL_TIMEOUT_MS = 30000;
export const DEFAULT_STALL_TIMEOUT_MS = 10000;
export const MAX_OUTPUT_SIZE = 10 * 1024 * 1024;
export const MAX_HISTORY_ENTRIES = 100;
export const MAX_HISTORY_OUTPUT_LENGTH = 50 * 1024;
export const STDIN_DELIVERY_DELAY_MS = 100;

export interface ShellExecuteResult {
  stdout: string;
  stderr: string;
  exitCode: number;
}

export interface HistoryEntry {
  timestamp: string;
  command: string;
  stdout: string;
  exitCode: number;
  durationMs: number;
}

export interface PendingCommand {
  command: string;
  marker: string;
  timeoutMs: number;
  stallTimeoutMs: number | null;
  stdin?: string | Buffer;
  onOutput?: (chunk: string) => void;
  resolve: (result: ShellExecuteResult) => void;
  reject: (error: Error) => void;
}

export interface ExecuteOptions {
  timeoutMs?: number;
  stallTimeoutMs?: number | null; // undefined = use session default, null/0 = disabled
  stdin?: string | Buffer; // The command's stdin, passed byte for byte on POSIX shells
  onOutput?: (chunk: string) => void; // Callback for streaming output during execution
}

export interface ShellSessionOptions {
  timeoutMs?: number;
  stallTimeoutMs?: number | null; // null = disabled
  agentForward?: boolean;
  shellType?: 'auto' | 'posix' | 'powershell' | 'cmd';
}

export type ResolvedShellOptions = Required<
  Omit<ShellSessionOptions, 'agentForward' | 'shellType'>
>;

export type ShellStream = ClientChannel & {
  stderr: NodeJS.ReadableStream;
};
