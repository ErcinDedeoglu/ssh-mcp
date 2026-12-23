export const DEFAULT_MAX_OUTPUT_LENGTH = 10000;

export interface TruncationResult {
  text: string;
  truncated: boolean;
  originalLength: number;
}

export function truncateOutput(output: string, maxLength: number): TruncationResult {
  if (output.length <= maxLength) {
    return { text: output, truncated: false, originalLength: output.length };
  }

  const truncated = output.slice(0, maxLength);
  const notice = `\n\n[OUTPUT TRUNCATED: showing ${maxLength.toLocaleString()} of ${output.length.toLocaleString()} chars]`;
  return {
    text: truncated + notice,
    truncated: true,
    originalLength: output.length,
  };
}
