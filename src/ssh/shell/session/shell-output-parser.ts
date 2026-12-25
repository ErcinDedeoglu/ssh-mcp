// End markers and parsing of marked shell output (pure functions).
import type { ShellAdapter } from '../adapter/shell-adapter.js';
import { MCP_PROMPT } from '../mcp-prompt.js';

export function generateMarker(): string {
  const timestamp = Date.now().toString(36);
  const random = Math.random().toString(36).substring(2, 10);
  return `__MCP_END_${timestamp}_${random}__`;
}

export function stripControlSequences(str: string): string {
  return str
    .replace(/\x1B\[[0-9;]*[Hf]/g, '\n') // Cursor position (H/f) → newline (implies visual line break)
    .replace(/\x1B\[[0-9;?]*[a-zA-Z]/g, '') // Other ANSI escape sequences
    .replace(/\x1B][^\x07]*\x07/g, '') // OSC sequences
    .replace(/\r(?!\n)/g, ''); // Carriage returns not followed by newline
}

function findStandaloneMarker(buffer: string, marker: string): number {
  // Allow optional trailing whitespace (Windows conhost may pad with spaces)
  const markerLinePattern = new RegExp(`(^|\\n)${marker}\\s*(\\r?\\n|$)`);
  const match = buffer.match(markerLinePattern);
  if (!match || match.index === undefined) return -1;
  return match.index + (match[1] === '\n' ? 1 : 0);
}

/** After a timeout the prompt still reports the interrupted command; that can precede the next output. */
const INTERRUPTED_REPORTS = /^\s*(?:__MCP_END_[a-z0-9]+_[a-z0-9]+__\s+\d+\s+)+/;

/** The command's own output: without echoed wrapper lines and prompts. */
export function cleanOutput(
  text: string,
  marker: string,
  adapter: ShellAdapter,
  command?: string,
): string {
  const lines = stripControlSequences(text).replace(INTERRUPTED_REPORTS, '').split('\n');
  const output = lines
    .filter(
      (line) => !adapter.isEchoedCommandLine(line, marker, command) && line.trim() !== MCP_PROMPT,
    )
    .join('\n')
    .trim();
  return output.startsWith(MCP_PROMPT) ? output.substring(MCP_PROMPT.length).trim() : output;
}

export function parseMarkedOutput(
  buffer: string,
  marker: string,
  adapter: ShellAdapter,
  command?: string,
): { output: string; exitCode: number; remaining: string } | null {
  // Clean escape sequences first so markers aren't broken by injected OSC/cursor sequences
  const cleaned = stripControlSequences(buffer);
  const markerIndex = findStandaloneMarker(cleaned, marker);
  if (markerIndex === -1) return null;

  const beforeMarker = cleaned.substring(0, markerIndex);
  const afterMarker = cleaned.substring(markerIndex + marker.length);
  const exitCodeMatch = afterMarker.match(/^[\s\r\n]*(\d+)/);
  if (!exitCodeMatch) return null;
  const exitCode = parseInt(exitCodeMatch[1], 10);
  const remaining = afterMarker.replace(/^[\s\r\n]*\d+[\s\r\n]*/, '');

  return {
    output: cleanOutput(beforeMarker, marker, adapter, command),
    exitCode,
    remaining: remaining.replace(new RegExp(`^${MCP_PROMPT}`, 'g'), ''),
  };
}
