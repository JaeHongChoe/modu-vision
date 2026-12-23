import { defineConfig, devices } from '@playwright/test';

// 진짜 백엔드와 함께 도는 시험. `npm run test:e2e:http`
// 백엔드·웹 서버는 e2e-http/global-setup.ts 가 띄우고 끝나면 정리한다.
const port = Number(process.env.MV_E2E_WEB_PORT ?? 4175);

// 현장 시간대를 정한 서버로 시험한다. 정하지 않으면 모든 관리자 화면에 그 안내가 나온다.
// 따로 주지 않으면 시험을 돌리는 컴퓨터의 시간대를 현장으로 둔다. 두 시계가 다른 경우는 site-time.spec.ts가 본다.
process.env.MV_TIMEZONE ??= Intl.DateTimeFormat().resolvedOptions().timeZone;

export default defineConfig({
  testDir: 'e2e-http',
  testMatch: '*.spec.ts',
  globalSetup: './e2e-http/global-setup.ts',
  timeout: 240_000,
  workers: 1,
  reporter: [['list']],
  use: {
    baseURL: `http://127.0.0.1:${port}`,
    viewport: { width: 1280, height: 860 },
    trace: 'retain-on-failure',
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'], viewport: { width: 1280, height: 860 } },
    },
  ],
});
