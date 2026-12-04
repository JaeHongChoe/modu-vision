import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: 'e2e-team',
  timeout: 300_000,
  workers: 1,
  use: { baseURL: process.env.MV_TEAM_URL, ignoreHTTPSErrors: true },
});
