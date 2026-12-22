// 도우미 패널의 주요 상태를 밝게·어둡게 찍어 docs/assistant-*.png로 저장한다 (생성한 가짜 데이터만 쓴다).
// 실행: npm run build 한 뒤  node scripts/capture-assistant.ts [이름…]
import { chromium, type Page } from '@playwright/test';
import { spawn } from 'node:child_process';
import { mkdirSync } from 'node:fs';
import { resolve } from 'node:path';

const root = resolve(import.meta.dirname, '..');
const out = resolve(root, 'docs');
mkdirSync(out, { recursive: true });
// 같은 서버에서 다른 작업이 4176을 쓰고 있으면 CAPTURE_PORT로 바꾼다.
const PORT = process.env.CAPTURE_PORT ?? '4176';
const BASE = `http://127.0.0.1:${PORT}`;

const preview = spawn(
  process.execPath,
  [
    resolve(root, 'node_modules/vite/bin/vite.js'),
    'preview',
    '--host',
    '127.0.0.1',
    '--port',
    PORT,
    '--strictPort',
  ],
  { cwd: root, stdio: 'ignore' },
);

const ready = async () => {
  for (let i = 0; i < 50; i++) {
    try {
      if ((await fetch(BASE)).ok) return;
    } catch {
      /* 아직 안 떴다 */
    }
    await new Promise((r) => setTimeout(r, 200));
  }
  throw new Error('vite preview가 뜨지 않았습니다');
};

const panel = (p: Page) => p.locator('[data-assistant-panel]');

/** 장면을 고르고, 시작 화면에서 샘플 프로젝트를 만든 뒤 패널을 연다. */
async function enter(p: Page, scenario: string, opts: { project?: boolean; role?: string } = {}) {
  const role = opts.role ? `&role=${opts.role}` : '';
  await p.goto(`${BASE}/?fake=fast&assistant=${scenario}${role}`);
  if (opts.project !== false) {
    await p.getByRole('button', { name: '샘플로 시작' }).click();
    await p.getByRole('heading', { name: '사진과 이름표' }).waitFor();
  }
  await open(p);
}

async function open(p: Page) {
  const toggle = p.locator('.assistant-toggle');
  if ((await toggle.getAttribute('aria-expanded')) !== 'true') await toggle.click();
  await panel(p).waitFor();
}

async function ask(p: Page, text: string) {
  await panel(p).getByLabel('도우미에게 요청').fill(text);
  await panel(p).getByRole('button', { name: '보내기', exact: true }).click();
}

const shots: {
  name: string;
  setup: (p: Page) => Promise<void>;
  widths?: number[];
  page?: boolean;
}[] = [
  {
    name: '1-start',
    setup: async (p) => {
      await enter(p, 'journey', { project: false });
    },
  },
  {
    name: '2-files-request',
    setup: async (p) => {
      await enter(p, 'files', { project: false });
      await ask(p, '이 폴더의 사진으로 양품/불량 검사 모델을 만들어 주십시오.');
      await panel(p).getByRole('heading', { name: '사진이 필요합니다' }).waitFor();
    },
  },
  {
    name: '3-question',
    setup: async (p) => {
      await enter(p, 'journey');
      await ask(p, '정상 이름표를 지정하고 학습해 주십시오.');
      await panel(p).getByRole('heading', { name: '도우미가 묻습니다' }).waitFor();
    },
  },
  {
    name: '4-training',
    setup: async (p) => {
      await enter(p, 'training');
      await ask(p, '학습을 시작하고 끝나면 알려 주십시오.');
      await panel(p)
        .getByText('1 / 10회차')
        .or(panel(p).getByText(/[1-3] \/ 10회차/))
        .first()
        .waitFor();
      await panel(p).getByRole('button', { name: '학습 중지' }).waitFor();
    },
  },
  {
    name: '5-approval',
    setup: async (p) => {
      await enter(p, 'approval');
      await ask(p, '불필요한 사진 3장을 삭제해 주십시오.');
      await panel(p).getByRole('button', { name: '승인하고 실행' }).waitFor();
    },
  },
  {
    name: '6-rejected',
    setup: async (p) => {
      await enter(p, 'rejected');
      await ask(p, '불필요한 사진 3장을 삭제해 주십시오.');
      await panel(p).getByRole('button', { name: '거절' }).click();
      await panel(p).getByRole('heading', { name: '승인하지 않아 멈췄습니다' }).waitFor();
    },
  },
  {
    name: '7-done',
    setup: async (p) => {
      await enter(p, 'journey');
      await ask(p, '정상 이름표를 지정하고 학습해 주십시오.');
      await panel(p).getByRole('button', { name: '양품', exact: true }).click();
      await panel(p).getByRole('heading', { name: '도우미의 답변' }).waitFor({ timeout: 20000 });
    },
  },
  {
    name: '8-budget',
    setup: async (p) => {
      await enter(p, 'budget');
      await ask(p, '학습까지 진행해 주십시오.');
      await panel(p).getByRole('heading', { name: '실행 한도에 도달했습니다' }).waitFor();
    },
  },
  {
    name: '9-provider-error',
    setup: async (p) => {
      await enter(p, 'provider-error');
      await ask(p, '프로젝트를 확인해 주십시오.');
      await panel(p).getByRole('heading', { name: '도우미 연결에 문제가 생겼습니다' }).waitFor();
    },
  },
  {
    name: '10-session-expired',
    setup: async (p) => {
      await enter(p, 'session');
      await ask(p, '프로젝트를 확인해 주십시오.');
      await panel(p).getByRole('heading', { name: '로그인이 끝나 도우미가 멈췄습니다' }).waitFor();
    },
  },
  {
    name: '11-cancelled',
    setup: async (p) => {
      await enter(p, 'training');
      await ask(p, '학습을 시작해 주십시오.');
      await panel(p).getByRole('button', { name: '도우미 멈추기' }).click();
      await panel(p).getByRole('heading', { name: '도우미를 멈췄습니다' }).waitFor();
    },
  },
  {
    name: '12-not-configured-admin',
    setup: async (p) => {
      await enter(p, 'unconfigured');
      await panel(p).getByRole('heading', { name: '도우미가 아직 설정되지 않았습니다' }).waitFor();
    },
  },
  {
    name: '13-not-configured-member',
    setup: async (p) => {
      await enter(p, 'unconfigured', { role: 'member' });
      await panel(p).getByRole('heading', { name: '도우미가 아직 설정되지 않았습니다' }).waitFor();
    },
  },
  {
    name: '14-tablet-overlay',
    widths: [820],
    setup: async (p) => {
      await enter(p, 'journey');
      await ask(p, '정상 이름표를 지정하고 학습해 주십시오.');
      await panel(p).getByRole('heading', { name: '도우미가 묻습니다' }).waitFor();
    },
  },
  {
    name: '15-settings',
    page: true,
    setup: async (p) => {
      await p.goto(`${BASE}/assistant/settings?fake=fast`);
      await p.getByRole('heading', { level: 1, name: '도우미 설정' }).waitFor();
      await p
        .getByText('아직 도우미를 사용한 기록이 없습니다.')
        .or(p.getByText(/^실행 \d+회/))
        .waitFor();
    },
  },
];

const browser = await chromium.launch();
try {
  await ready();
  const only = process.argv.slice(2);
  for (const s of shots) {
    if (only.length && !only.includes(s.name)) continue;
    for (const width of s.widths ?? [1440]) {
      for (const scheme of ['light', 'dark'] as const) {
        const page = await browser.newPage({
          viewport: { width, height: 900 },
          colorScheme: scheme,
        });
        await page.addInitScript(() => localStorage.setItem('mv-assistant-open', '1'));
        await s.setup(page);
        await page.waitForTimeout(300);
        const suffix = width === 1440 ? '' : `-${width}`;
        const name = `assistant-${s.name}${suffix}-${scheme}.png`;
        await page.screenshot({ path: resolve(out, name) });
        console.log('saved', `docs/${name}`);
        await page.close();
      }
    }
  }
} finally {
  await browser.close();
  preview.kill();
}
