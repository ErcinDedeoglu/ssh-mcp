import type { Client } from 'ssh2';
import {
  DEFAULT_SHELL_TIMEOUT_MS,
  DEFAULT_STALL_TIMEOUT_MS,
  MAX_OUTPUT_SIZE,
  type ShellExecuteResult,
  type PendingCommand,
  type ShellSessionOptions,
  type ResolvedShellOptions,
  type ShellStream,
  type HistoryEntry,
  type ExecuteOptions,
} from './shell-session.types.js';
import { cleanOutput, parseMarkedOutput } from './shell-output-parser.js';
import { createShellStream, waitForInitialPrompt, waitForMcpPrompt } from './shell-session.io.js';
import { onShellClosed } from './shell-session-close.js';
import { createPendingCommand } from './shell-session-command.js';
import { ShellHistory } from './shell-session-history.js';
import {
  createTimerState,
  startTimeoutTimer,
  startStallTimer,
  resetStallTimer,
  clearTimers,
  type TimerState,
} from './shell-session-timers.js';
import type { ShellAdapter } from '../adapter/shell-adapter.js';
import { createShellAdapter, detectShellType } from '../adapter/shell-adapter.js';
import { writeCommand } from './shell-session-writer.js';
export type { ShellExecuteResult, HistoryEntry, ExecuteOptions } from './shell-session.types.js';

export class ShellSession {
  private stream: ShellStream | null = null;
  private ready = false;
  private buffer = '';
  private currentCommand: PendingCommand | null = null;
  private commandQueue: PendingCommand[] = [];
  private readonly options: ResolvedShellOptions;
  private readonly agentForward: boolean;
  private adapter: ShellAdapter | null = null;
  private readonly timers: TimerState = createTimerState();
  private outputSize = 0;
  private readonly historyTracker = new ShellHistory();
  constructor(opts: ShellSessionOptions = {}) {
    this.options = {
      timeoutMs: opts.timeoutMs ?? DEFAULT_SHELL_TIMEOUT_MS,
      stallTimeoutMs:
        opts.stallTimeoutMs === undefined ? DEFAULT_STALL_TIMEOUT_MS : opts.stallTimeoutMs,
    };
    this.agentForward = opts.agentForward ?? false;
    const shell = opts.shellType ?? 'auto';
    if (shell !== 'auto') this.adapter = createShellAdapter(shell);
  }
  get isReady(): boolean {
    return this.ready && this.stream !== null;
  }
  get hasAgentForward(): boolean {
    return this.agentForward;
  }
  get shellType(): string {
    return this.adapter?.shellType ?? 'auto';
  }
  get hasRunningCommand(): boolean {
    return this.currentCommand !== null;
  }
  async initialize(client: Client): Promise<void> {
    if (this.stream) return;
    this.stream = await createShellStream(client, { agentForward: this.agentForward });
    this.setupStreamHandlers();
    const promptText = await waitForInitialPrompt(this.stream, this.options.timeoutMs);
    if (!this.adapter) {
      this.adapter = createShellAdapter(detectShellType(promptText));
    }
    this.stream.write(this.adapter.buildInitCommands() + this.adapter.lineEnding);
    await waitForMcpPrompt(this.stream, this.options.timeoutMs);
    this.ready = true;
  }
  async execute(cmd: string, options?: ExecuteOptions | number): Promise<ShellExecuteResult> {
    if (!this.isReady) throw new Error('Shell session not initialized');
    return new Promise((resolve, reject) => {
      this.commandQueue.push(createPendingCommand(cmd, options, this.options, { resolve, reject }));
      if (this.commandQueue.length === 1) this.processNextCommand();
    });
  }
  destroy(): void {
    clearTimers(this.timers);
    this.rejectPendingCommands(new Error('Shell session destroyed'));
    this.stream?.end((this.adapter?.exitCommand ?? 'exit') + (this.adapter?.lineEnding ?? '\n'));
    this.stream = null;
    this.ready = false;
    this.buffer = '';
    this.historyTracker.clear();
  }
  private setupStreamHandlers(): void {
    if (!this.stream) return;
    this.stream.on('data', (d: Buffer) => this.handleData(d.toString()));
    onShellClosed(this.stream, (exitCode) => this.handleClose(exitCode));
    this.stream.on('error', (e: Error) => this.handleError(e));
  }
  private handleData(data: string): void {
    this.outputSize += data.length;
    if (this.outputSize > MAX_OUTPUT_SIZE) {
      this.handleError(new Error(`Output exceeded ${MAX_OUTPUT_SIZE} bytes limit`));
      return;
    }
    this.buffer += data;
    this.resetStallTimer();
    if (!this.currentCommand) return;
    try {
      this.currentCommand.onOutput?.(data);
    } catch {
      // Callback errors ignored to avoid breaking command execution
    }
    const cmd = this.currentCommand;
    const parsed = parseMarkedOutput(this.buffer, cmd.marker, this.adapter!, cmd.command);
    if (parsed) {
      this.completeCurrentCommand(parsed.output, parsed.exitCode);
      this.buffer = parsed.remaining;
    }
  }
  private handleClose(exitCode: number | undefined): void {
    this.ready = false;
    this.stream = null;
    const cmd = this.currentCommand;
    if (cmd && exitCode !== undefined) {
      const output = cleanOutput(this.buffer, cmd.marker, this.adapter!, cmd.command);
      this.completeCurrentCommand(output, exitCode);
    }
    this.rejectPendingCommands(new Error('Shell session closed unexpectedly'));
  }
  private handleError(err: Error, sendInterrupt = true): void {
    if (sendInterrupt) this.stream?.write('\x03');
    if (this.currentCommand) {
      this.currentCommand.reject(err);
      this.currentCommand = null;
    }
    clearTimers(this.timers);
    this.processNextCommand();
  }
  cancelCurrentCommand(): boolean {
    if (!this.currentCommand) return false;
    this.handleError(new Error('Command cancelled'), true);
    return true;
  }
  private processNextCommand(): void {
    if (this.currentCommand || this.commandQueue.length === 0 || !this.stream) return;
    this.currentCommand = this.commandQueue.shift()!;
    this.outputSize = 0;
    this.buffer = '';
    this.historyTracker.startCommand();
    const cmd = this.currentCommand;
    startTimeoutTimer(this.timers, cmd.timeoutMs, () =>
      this.handleError(new Error(`Command timed out after ${cmd.timeoutMs}ms`)),
    );
    startStallTimer(this.timers, cmd.stallTimeoutMs, () =>
      this.handleError(new Error(`Command stalled - no output for ${cmd.stallTimeoutMs}ms`)),
    );
    writeCommand({
      stream: this.stream,
      adapter: this.adapter!,
      command: cmd.command,
      marker: cmd.marker,
      stdin: cmd.stdin,
      isAlive: () => this.stream !== null && this.currentCommand !== null,
    });
  }
  private resetStallTimer(): void {
    if (!this.currentCommand) return;
    const ms = this.currentCommand.stallTimeoutMs;
    resetStallTimer(this.timers, ms, () =>
      this.handleError(new Error(`Command stalled - no output for ${ms}ms`)),
    );
  }
  private completeCurrentCommand(output: string, exitCode: number): void {
    if (!this.currentCommand) return;
    clearTimers(this.timers);
    this.historyTracker.record(this.currentCommand.command, output, exitCode);
    this.currentCommand.resolve({ stdout: output, stderr: '', exitCode });
    this.currentCommand = null;
    this.processNextCommand();
  }
  getHistory(limit?: number): HistoryEntry[] {
    return this.historyTracker.get(limit);
  }
  private rejectPendingCommands(error: Error): void {
    this.currentCommand?.reject(error);
    this.currentCommand = null;
    this.commandQueue.forEach((p) => p.reject(error));
    this.commandQueue = [];
    clearTimers(this.timers);
  }
}
