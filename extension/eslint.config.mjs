// ESLint flat config for the extension's TypeScript. It exists so that problems show live in the
// VS Code Problems panel (through the ESLint extension) and with `npm run lint`.
// The compiler (tsconfig.json) already reports type errors; these rules cover what it accepts.
import js from '@eslint/js';
import tseslint from 'typescript-eslint';

export default tseslint.config(
  // Only TypeScript sources are linted: out/ is compiler output, tool/ is a temporary copy made
  // while packaging, and the few plain JS files have no type information for these rules.
  { ignores: ['out/**', 'tool/**', 'node_modules/**', '**/*.{js,cjs,mjs}'] },
  js.configs.recommended,
  // The non-type-checked preset: the type-checked preset adds the no-unsafe-* family, which
  // floods on parsed JSON and webview messages. The type-aware rules wanted are listed below.
  ...tseslint.configs.recommended,
  {
    files: ['**/*.ts'],
    languageOptions: {
      parserOptions: {
        // Type-aware rules need the type checker; projectService uses the nearest tsconfig.json,
        // the same one the editor uses.
        projectService: true,
        // Resolve it from this folder, so linting also works when the repo root is the open folder.
        tsconfigRootDir: import.meta.dirname,
      },
    },
    rules: {
      // A promise nobody awaits loses its error, and the user's click then does nothing visible.
      '@typescript-eslint/no-floating-promises': 'warn',
      // An async function where a plain callback or a boolean is expected: rejections go
      // unhandled, and `if (promise)` is always true.
      '@typescript-eslint/no-misused-promises': 'warn',
      // `await` on something that is not a promise usually means the wrong function was called.
      '@typescript-eslint/await-thenable': 'warn',
      // Off: nearly all of its reports are `String(value || "")` on fields of parsed JSON, which are
      // typed `unknown` but hold text, so the noise buries the other rules.
      '@typescript-eslint/no-base-to-string': 'off',
      // Off: it reports the initial values that are given to a variable before a try or a branch
      // assigns it. Those are deliberate safe defaults, not mistakes.
      'no-useless-assignment': 'off',
      // `vscode` is required inside functions on purpose, so that modules load in the unit tests,
      // where plain node has no such module. Every other require() is still reported.
      '@typescript-eslint/no-require-imports': ['error', { allow: ['^vscode$'] }],
      // Dead names hide mistakes. A leading underscore marks one that is unused on purpose.
      '@typescript-eslint/no-unused-vars': [
        'warn',
        { argsIgnorePattern: '^_', varsIgnorePattern: '^_', caughtErrorsIgnorePattern: '^_' },
      ],
    },
  },
  // node:test's test() and describe() return promises that the runner itself awaits.
  { files: ['test/**/*.ts'], rules: { '@typescript-eslint/no-floating-promises': 'off' } },
);
