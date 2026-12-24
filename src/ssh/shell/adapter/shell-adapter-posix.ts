// POSIX (bash/sh/zsh) shell adapter.
import type { ShellAdapter } from './shell-adapter.js';
import type { ConcreteShellType } from '../../../config/types.js';
import { MCP_PROMPT } from '../mcp-prompt.js';

export class PosixShellAdapter implements ShellAdapter {
  readonly shellType: ConcreteShellType = 'posix';
  readonly eofChar = '\x04';
  readonly lineEnding = '\n';
  readonly exitCommand = 'exit';

  /**
   * The shell prompts between the lines of a multi-line command, inside its output, so both
   * prompts must print nothing. PS1 expands to nothing instead of being empty, because startup
   * scripts take an empty PS1 for a non-interactive shell.
   */
  buildInitCommands(): string {
    return [
      // zsh: expand PS1, and stop its line editor from echoing and padding
      '[ -z "${ZSH_VERSION-}" ] || setopt promptsubst nozle nopromptcr nopromptsp',
      'unset PROMPT_COMMAND',
      "export PS1='${__MCP_NONE-}'",
      "export PS2=''",
      'export TERM=dumb',
      'export DEBIAN_FRONTEND=noninteractive',
      'unset HISTFILE',
      'stty -echo 2>/dev/null || true',
      // Says once that the shell is ready; split so that the echoed line does not match
      `printf '%s%s\\n' ${MCP_PROMPT.slice(0, 6)} ${MCP_PROMPT.slice(6)}`,
    ].join('; ');
  }

  wrapCommand(command: string, marker: string): string {
    return `${command}; __MCP_EXIT=$?; echo ""; echo "${marker}"; echo $__MCP_EXIT\n`;
  }

  isEchoedCommandLine(line: string, marker: string): boolean {
    const hasExitCapture = line.includes('__MCP_EXIT') || line.includes('$__MCP_EXIT');
    const hasMarkerEcho = line.includes(`echo "${marker}"`) || line.includes(`"${marker}"`);
    const hasEchoPattern = line.includes('echo ""') && hasExitCapture;
    return hasExitCapture || hasMarkerEcho || hasEchoPattern;
  }
}
