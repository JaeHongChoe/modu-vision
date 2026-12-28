import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: 'e2e-team',
  // 시험이 가져오는 '@playwright/test'를 e2e-http/shared-test.ts로 잇는다 (모든 창에 공통인 준비).
  tsconfig: './tsconfig.browser-specs.json',
  timeout: 300_000,
  workers: 1,
  use: { baseURL: process.env.MV_TEAM_URL, ignoreHTTPSErrors: true },
});
