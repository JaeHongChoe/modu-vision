import { defineConfig, devices } from '@playwright/test';
import { OPENED, OPENED_HTTP, OPENED_PREFIX } from './e2e-http/opened';

// 진짜 백엔드와 함께 도는 시험. `npm run test:e2e:http`
// 백엔드·웹 서버는 e2e-http/global-setup.ts 가 띄우고 끝나면 정리한다.
const port = Number(process.env.MV_E2E_WEB_PORT ?? 4175);
const openedPort = Number(process.env.MV_E2E_OPENED_WEB_PORT ?? port + 1);
const chrome = { ...devices['Desktop Chrome'], viewport: { width: 1280, height: 860 } };
const opened = { ...chrome, baseURL: `http://127.0.0.1:${openedPort}` };

// 현장 시간대를 정한 서버로 시험한다. 정하지 않으면 모든 관리자 화면에 그 안내가 나온다.
// 시험 서버는 기본으로 서울 시각을 쓴다. 브라우저와 서버 컴퓨터의 시간대는 그대로 둔다.
process.env.MV_TIMEZONE ??= 'Asia/Seoul';

export default defineConfig({
  testDir: 'e2e-http',
  testMatch: '*.spec.ts',
  // 시험이 가져오는 '@playwright/test'를 e2e-http/shared-test.ts로 잇는다 (모든 창에 공통인 준비).
  tsconfig: './tsconfig.browser-specs.json',
  globalSetup: './e2e-http/global-setup.ts',
  timeout: 240_000,
  // 한 서버에 시험이 만든 프로젝트가 150개까지 쌓이면 '오늘' 목록이 다 그려지는 데 4코어에서 2.4초가 걸리고,
  // 느린 시험 서버에서는 기본값 5초를 넘긴다. 기다리는 시간만 늘리며, 시간을 재는 시험은 제 기준을 따로 적는다.
  expect: { timeout: 15_000 },
  workers: 1,
  reporter: [['list']],
  use: {
    baseURL: `http://127.0.0.1:${port}`,
    viewport: { width: 1280, height: 860 },
    trace: 'retain-on-failure',
  },
  projects: [
    // 제품이 나가는 값 그대로인 서버
    { name: 'chromium', testIgnore: OPENED_HTTP, grepInvert: new RegExp(OPENED), use: chrome },
    // 이번 버전이 닫아 두는 기능을 연 시험용 서버 (e2e-http/opened.ts)
    { name: OPENED_PREFIX, testMatch: OPENED_HTTP, use: opened },
    {
      name: OPENED_PREFIX + '-part',
      testIgnore: OPENED_HTTP,
      grep: new RegExp(OPENED),
      use: opened,
    },
  ],
});
