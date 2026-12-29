import { defineConfig } from '@playwright/test';
import { OPENED, OPENED_ENV, OPENED_PREFIX, OPENED_TEAM } from './e2e-http/opened';

const opened = { baseURL: process.env[OPENED_ENV + 'MV_TEAM_URL'] };

export default defineConfig({
  testDir: 'e2e-team',
  // 시험이 가져오는 '@playwright/test'를 e2e-http/shared-test.ts로 잇는다 (모든 창에 공통인 준비).
  tsconfig: './tsconfig.browser-specs.json',
  timeout: 300_000,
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
