import { defineConfig, devices } from '@playwright/test';

// 같은 서버에서 다른 작업이 4173을 쓰고 있으면 MV_E2E_FAKE_PORT로 바꾼다.
const port = Number(process.env.MV_E2E_FAKE_PORT ?? 4173);

// 빌드한 번들을 vite preview로 띄워 시험한다 (개발 서버가 아니라 실제 산출물).
export default defineConfig({
  testDir: 'e2e',
  timeout: 60_000,
  reporter: [['list']],
  use: { baseURL: `http://127.0.0.1:${port}`, trace: 'retain-on-failure' },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: {
    command: `npm run build && npx vite preview --host 127.0.0.1 --port ${port} --strictPort`,
    url: `http://127.0.0.1:${port}`,
    reuseExistingServer: false,
    timeout: 120_000,
  },
});
