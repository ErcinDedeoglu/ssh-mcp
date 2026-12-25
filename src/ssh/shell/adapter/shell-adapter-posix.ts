// POSIX (bash/sh/zsh) shell adapter.
import type { ShellAdapter } from './shell-adapter.js';
import type { ConcreteShellType } from '../../../config/types.js';
import { MCP_PROMPT } from '../mcp-prompt.js';

/** One shell word. With eval, a trailing comment, heredoc or line break cannot hide the end marker. */
function quote(command: string): string {
  return `'${command.replace(/'/g, `'\\''`)}'`;
}

function reportExit(marker: string): string {
  return `__MCP_EXIT=$?; __MCP_END=; echo ""; echo "${marker}"; echo $__MCP_EXIT`;
}

/** Makes the next prompt report the end: dash and ash drop the rest of the line on some errors. */
function reportAtPrompt(marker: string): string {
  return `__MCP_END=${marker}`;
}

export class PosixShellAdapter implements ShellAdapter {
  readonly shellType: ConcreteShellType = 'posix';
  readonly eofChar = '\x04';
  readonly lineEnding = '\n';
  readonly exitCommand = 'exit';

  /**
   * The shell prompts between the lines of a multi-line command, inside its output, so both
   * prompts must print nothing. PS1 prints only while a command has not reported its end.
   */
  buildInitCommands(): string {
    return [
      // zsh: expand PS1, and stop its line editor from echoing and padding
      '[ -z "${ZSH_VERSION-}" ] || setopt promptsubst nozle nopromptcr nopromptsp',
      'unset PROMPT_COMMAND',
      "__MCP_NL=$(printf '\\nx'); __MCP_NL=${__MCP_NL%x}",
      "export PS1='${__MCP_END:+$__MCP_NL$__MCP_END$__MCP_NL$?$__MCP_NL}'",
      "export PS2=''",
      // bash: a login shell prints "logout" on exit; keep stderr for a trap that may use it
      '[ -z "${BASH_VERSION-}" ] || eval \'exit() { local s=$?; if [ -n "$(trap -p EXIT)" ]; ' +
        'then builtin exit "${1:-$s}"; else builtin exit "${1:-$s}" 2>/dev/null; fi; }\'',
      'export TERM=dumb',
      'export DEBIAN_FRONTEND=noninteractive',
      'unset HISTFILE',
      // bash: joining each line of a large stdin into its history takes far too long
      '[ -z "${BASH_VERSION-}" ] || set +o history',
      'stty -echo 2>/dev/null || true',
      // Says once that the shell is ready; split so that the echoed line does not match
      `printf '%s%s\\n' ${MCP_PROMPT.slice(0, 6)} ${MCP_PROMPT.slice(6)}`,
    ].join('; ');
  }

  wrapCommand(command: string, marker: string): string {
    return `${reportAtPrompt(marker)}; eval ${quote(command)}; ${reportExit(marker)}\n`;
  }

  /**
   * base64 in a heredoc: exact bytes, short lines, and nothing the terminal would interpret.
   * The subshell keeps an `exit` in the command from closing the session on zsh.
   */
  wrapCommandWithStdin(command: string, marker: string, stdin: string | Buffer): string {
    const encoded = Buffer.from(stdin as string).toString('base64');
    const lines = encoded.match(/.{1,76}/g) ?? [];
    const end = `${marker}INPUT`;
    return [
      // Older macOS knows only -D. Without a decoder the command must not run on empty input.
      `${reportAtPrompt(marker)}; ` +
        '__MCP_D=-d; [ "$(echo eA== | base64 -d 2>/dev/null)" = x ] || __MCP_D=-D; ' +
        'if [ "$(echo eA== | base64 "$__MCP_D" 2>/dev/null)" = x ]; then ' +
        `{ base64 "$__MCP_D" 2>/dev/null || :; } <<'${end}' | (eval ${quote(command)})`,
      ...lines,
      end,
      `else echo "ssh-mcp: stdin needs the base64 command on the server; upload a file instead" >&2; ` +
        `(exit 127); fi; ${reportExit(marker)}\n`,
    ].join('\n');
  }

  isEchoedCommandLine(line: string, marker: string): boolean {
    const hasExitCapture = line.includes('__MCP_EXIT') || line.includes('$__MCP_EXIT');
    const hasMarkerEcho = line.includes(`echo "${marker}"`) || line.includes(`"${marker}"`);
    const hasEchoPattern = line.includes('echo ""') && hasExitCapture;
    return hasExitCapture || hasMarkerEcho || hasEchoPattern;
  }
}
