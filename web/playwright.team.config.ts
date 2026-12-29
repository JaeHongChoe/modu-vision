import { defineConfig } from '@playwright/test';
import { OPENED, OPENED_ENV, OPENED_PREFIX, OPENED_TEAM } from './e2e-http/opened';

const opened = { baseURL: process.env[OPENED_ENV + 'MV_TEAM_URL'] };

export default defineConfig({
  testDir: 'e2e-team',
  // 시험이 가져오는 '@playwright/test'를 e2e-http/shared-test.ts로 잇는다 (모든 창에 공통인 준비).
  tsconfig: './tsconfig.browser-specs.json',
  timeout: 300_000,
  // 한 서버에 시험이 만든 프로젝트가 쌓일수록 '오늘' 목록이 늦게 그려진다. 60개를 넘긴 느린 시험 서버에서 기본값 5초를
  // 넘긴 일이 있다. 기다리는 시간만 늘린다 (playwright.http.config.ts와 같은 값).
  expect: { timeout: 15_000 },
  workers: 1,
  use: { baseURL: process.env.MV_TEAM_URL, ignoreHTTPSErrors: true },
  projects: [
    // 제품이 나가는 값 그대로인 서버
    { name: 'team', testIgnore: OPENED_TEAM, grepInvert: new RegExp(OPENED) },
    // 이번 버전이 닫아 두는 라인 연동을 연 시험용 서버 (scripts/team-e2e.sh가 띄운다)
    { name: OPENED_PREFIX, testMatch: OPENED_TEAM, use: opened },
    {
      name: OPENED_PREFIX + '-part',
      testIgnore: OPENED_TEAM,
      grep: new RegExp(OPENED),
      use: opened,
    },
  ],
});
