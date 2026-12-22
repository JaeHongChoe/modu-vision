import { defineConfig, devices } from '@playwright/test';

// 화면 순회. scripts/screen-tour.sh가 띄운 진짜 팀 서버에서만 돈다 (e2e-tour/README.md).
export default defineConfig({
  testDir: 'e2e-tour',
  testMatch: '*.spec.ts',
  timeout: 7_000_000,
  workers: 1,
  retries: 0,
  reporter: [['list']],
  use: {
    ...devices['Desktop Chrome'],
    baseURL: process.env.MV_TOUR_URL,
    ignoreHTTPSErrors: true,
    viewport: { width: 1366, height: 768 },
    locale: 'ko-KR',
    timezoneId: 'Asia/Seoul',
  },
  projects: [{ name: 'tour' }],
});
