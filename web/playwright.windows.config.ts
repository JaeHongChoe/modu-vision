import { defineConfig, type PlaywrightTestProject } from '@playwright/test';

/**
 * Windows PC의 브라우저가 Linux 팀 서버를 여는 시험 (.github/workflows/windows-client.yml).
 * 서버는 이미 실행 중이다: 주소는 MV_TEAM_URL, 첫 관리자의 비밀번호는 MV_TEAM_TEST_PASSWORD로 받는다.
 * 인증서 오류를 무시하지 않는다. 인증서를 신뢰하기 전과 뒤를 나누어 보는 것이 이 시험의 일이다.
 */
const BROWSERS = [
  ['edge', 'msedge'],
  ['chrome', 'chrome'],
] as const;
const SCREENS = [
  [1366, 768],
  [1920, 1080],
] as const;
const SCALES = [1, 1.25, 1.5];
/** Windows 작업 표시줄의 높이. 최대화한 창은 이만큼 작다 */
const TASKBAR = 48;

/**
 * 화면 크기와 Windows 배율에서 최대화한 창. 배율을 올리면 창의 칸 수가 그만큼 준다.
 * 시험 도구가 숨기는 스크롤 막대를 되살리고, Linux에서 글꼴 다듬기를 끄는 설정도 뺀다: 둘 다 줄바꿈을 바꾼다.
 */
function maximised(width: number, height: number, scale: number, channel: string) {
  return {
    viewport: null,
    channel,
    launchOptions: {
      ignoreDefaultArgs: ['--hide-scrollbars', '--font-render-hinting=none'],
      args: [
        '--lang=ko-KR',
        `--force-device-scale-factor=${scale}`,
        `--window-size=${Math.floor(width / scale)},${Math.floor(height / scale - TASKBAR)}`,
      ],
    },
  };
}

const measured = (name: string, channel: string): PlaywrightTestProject[] =>
  SCREENS.flatMap(([width, height]) =>
    SCALES.map((scale) => ({
      name: `${name}-${width}x${height}-${scale * 100}`,
      testMatch: 'screens.spec.ts',
      metadata: { width, height, scale },
      use: maximised(width, height, scale, channel),
    })),
  );

export default defineConfig({
  testDir: 'e2e-windows',
  // 팀 시험이 요청을 가로채는 동안 Linux와 같은 공통 준비를 쓴다.
  tsconfig: './tsconfig.browser-specs.json',
  timeout: 300_000,
  expect: { timeout: 15_000 },
  workers: 1,
  use: {
    baseURL: process.env.MV_TEAM_URL,
    locale: 'ko-KR',
    actionTimeout: 20_000,
    navigationTimeout: 30_000,
  },
  projects: [
    ...BROWSERS.flatMap(([name, channel]): PlaywrightTestProject[] => [
      {
        name: `untrusted-${name}`,
        testMatch: 'certificate.spec.ts',
        use: maximised(1366, 768, 1, channel),
      },
      {
        name: `first-hour-${name}`,
        testMatch: 'first-hour.spec.ts',
        // 한 브라우저는 작은 화면, 다른 브라우저는 배율을 올린 큰 화면에서 같은 일을 한다
        use:
          name === 'edge' ? maximised(1366, 768, 1, channel) : maximised(1920, 1080, 1.5, channel),
      },
      {
        // 실행 중인 어느 서버에서나 도는 팀 서버 시험을 고치지 않고 그대로 쓴다.
        // 시험 도구(Node)도 서버에 직접 묻는다: Windows의 신뢰 저장소를 쓰도록 NODE_OPTIONS=--use-system-ca로 돌린다
        name: `team-${name}`,
        testDir: 'e2e-team',
        testMatch: ['team.spec.ts', 'first-guide.spec.ts', 'help.spec.ts'],
        use: { channel },
      },
      ...measured(`screens-${name}`, channel),
    ]),
    // 같은 서버의 같은 화면을 Linux의 브라우저로 잰다 (비교 기준). Linux 쪽의 인증서 신뢰는 보지 않는다
    ...measured('linux', 'chromium').map((project) => ({
      ...project,
      use: { ...project.use, ignoreHTTPSErrors: true },
    })),
  ],
});
