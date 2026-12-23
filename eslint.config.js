import tseslint from '@typescript-eslint/eslint-plugin';
import tsparser from '@typescript-eslint/parser';
import maxLinesRule from './eslint-rules/max-lines.cjs';

const localPlugin = {
  rules: {
    'max-lines': maxLinesRule,
  },
};

const commonRules = {
  ...tseslint.configs.recommended.rules,
  '@typescript-eslint/no-unused-vars': ['error', { argsIgnorePattern: '^_' }],
  '@typescript-eslint/explicit-function-return-type': 'off',
  '@typescript-eslint/no-explicit-any': 'warn',
  '@typescript-eslint/no-floating-promises': 'error',
  '@typescript-eslint/no-misused-promises': 'error',
  'local/max-lines': ['error', 200],
};

// Layer direction: config/output/package <- ssh <- actions <- {tools, cli}
const forbidImports = (files, group, message) => ({
  files,
  rules: { 'no-restricted-imports': ['error', { patterns: [{ group, message }] }] },
});

export default [
  {
    files: ['src/**/*.ts', 'tests/**/*.ts'],
    languageOptions: {
      parser: tsparser,
      parserOptions: {
        ecmaVersion: 2022,
        sourceType: 'module',
        project: './tsconfig.eslint.json',
      },
    },
    plugins: {
      '@typescript-eslint': tseslint,
      local: localPlugin,
    },
    rules: commonRules,
  },
  forbidImports(
    ['src/config/**/*.ts', 'src/output/**/*.ts', 'src/package/**/*.ts'],
    ['**/ssh/**', '**/actions/**', '**/tools/**', '**/cli/**'],
    'Base modules import no feature layer (docs/QUALITY.md, layer-direction).',
  ),
  forbidImports(
    ['src/ssh/**/*.ts'],
    ['**/actions/**', '**/tools/**', '**/cli/**', '@modelcontextprotocol/**'],
    'The SSH layer knows no frontend or action (docs/QUALITY.md, layer-direction).',
  ),
  forbidImports(
    ['src/actions/**/*.ts'],
    ['**/tools/**', '**/cli/**', '@modelcontextprotocol/**', 'zod', 'commander'],
    'Actions stay frontend-agnostic (docs/QUALITY.md, layer-direction).',
  ),
  forbidImports(
    ['src/tools/**/*.ts'],
    ['**/cli/**', 'commander'],
    'The two frontends never import each other (docs/QUALITY.md, layer-direction).',
  ),
  forbidImports(
    ['src/cli/**/*.ts'],
    ['**/tools/**', '@modelcontextprotocol/**', 'zod'],
    'The two frontends never import each other (docs/QUALITY.md, layer-direction).',
  ),
  {
    ignores: ['dist/', 'node_modules/', '*.config.ts', '*.config.js'],
  },
];
