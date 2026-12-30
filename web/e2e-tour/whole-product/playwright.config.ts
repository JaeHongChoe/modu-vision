import { defineConfig } from '@playwright/test';

/** 채운 서버(run.sh serve)의 화면을 찍는다. 읽기만 하는 걸음이라 세 창이 함께 돈다. */
export default defineConfig({
  testDir: '.',
  timeout: 180_000,
  retries: 0,
  fullyParallel: true,
  workers: Number(process.env.WALKERS ?? 3),
  outputDir: `${process.env.WALK}/results`,
  use: {
    baseURL: process.env.URL,
    ignoreHTTPSErrors: true,
    locale: 'ko-KR',
    timezoneId: 'Asia/Seoul',
    actionTimeout: 20_000,
  },
});
