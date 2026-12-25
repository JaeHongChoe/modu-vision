import { defineConfig, devices } from '@playwright/test';

// 도우미 패널을 진짜 팀 서버(백엔드의 모의 공급자 연결)로 걷는 시험. `npm run test:e2e:assistant`
export default defineConfig({
  testDir: 'e2e-assistant',
  testMatch: '*.spec.ts',
  // 시험이 가져오는 '@playwright/test'를 e2e-http/shared-test.ts로 잇는다 (모든 창에 공통인 준비).
  tsconfig: './tsconfig.browser-specs.json',
  globalSetup: './e2e-assistant/global-setup.ts',
  timeout: 420_000,
  workers: 1,
  reporter: [['list']],
  use: {
    ignoreHTTPSErrors: true,
    viewport: { width: 1440, height: 900 },
    trace: 'retain-on-failure',
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 900 } },
    },
  ],
});
