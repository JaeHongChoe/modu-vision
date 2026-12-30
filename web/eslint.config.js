import js from '@eslint/js';
import globals from 'globals';
import tseslint from 'typescript-eslint';
import reactHooks from 'eslint-plugin-react-hooks';
import reactRefresh from 'eslint-plugin-react-refresh';
import prettier from 'eslint-config-prettier';
import siteTime from './eslint.site-time.js';

export default tseslint.config(
  { ignores: ['dist', 'node_modules', 'test-results', 'playwright-report'] },
  js.configs.recommended,
  ...tseslint.configs.recommended,
  siteTime,
  {
    files: ['**/*.{ts,tsx}'],
    languageOptions: { globals: { ...globals.browser } },
    plugins: { 'react-hooks': reactHooks, 'react-refresh': reactRefresh },
    rules: {
      'react-hooks/rules-of-hooks': 'error',
      'react-hooks/exhaustive-deps': 'error',
      // 공급자와 훅을 한 파일에 두는 것을 허용한다 (개발 중 빠른 새로고침에만 영향)
      'react-refresh/only-export-components': 'off',
      '@typescript-eslint/consistent-type-imports': 'error',
    },
  },
  {
    // 화면과 컴포넌트는 가짜 어댑터를 직접 가져올 수 없다. 어댑터는 main.tsx 한 곳에서만 연결한다.
    files: ['src/screens/**', 'src/components/**', 'src/domain/**', 'src/App.tsx'],
    rules: {
      'no-restricted-imports': [
        'error',
        {
          patterns: [
            {
              group: ['**/api/fake', '**/api/fake/*', '**/fake/*', '**/fake'],
              message: '화면은 가짜 어댑터를 직접 가져오지 말고 api 훅을 쓰세요.',
            },
          ],
        },
      ],
    },
  },
  {
    files: ['**/*.test.{ts,tsx}'],
    rules: { 'no-restricted-imports': 'off' },
  },
  {
    files: [
      'e2e/**/*.ts',
      'e2e-http/**/*.ts',
      'e2e-assistant/**/*.ts',
      'e2e-windows/**/*.{ts,mjs}',
      'e2e-tour/**/*.mjs',
      'scripts/**/*.ts',
      'playwright.config.ts',
      'playwright.http.config.ts',
      'playwright.assistant.config.ts',
      'playwright.windows.config.ts',
      'vite.config.ts',
      'eslint.config.js',
    ],
    languageOptions: { globals: { ...globals.node } },
  },
  prettier,
);
