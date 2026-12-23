import { expect, test, type Page } from '@playwright/test';
import { mkdirSync, writeFileSync } from 'node:fs';

/**
 * 프로젝트 설정 · 내가 확인할 것 · 역할별 화면 · 현장에서 배운 것 · 변화 감지의 모든 상태를
 * 1280·820, 밝게·어둡게로 찍고 낱말 수·높이·보이는 단추 수·가로 넘침을 남긴다 (합성 데이터만).
 * 찍을 때만 돈다: `MV_SHOTS=1 npx playwright test design-capture`
 */
test.skip(!process.env.MV_SHOTS, '캡처는 MV_SHOTS=1일 때만 찍는다');
test.setTimeout(600_000);

type State = {
  dir: 'project-access' | 'field';
  name: string;
  path: string;
  ready: (page: Page) => Promise<unknown>;
  prep?: (page: Page) => Promise<unknown>;
};

const h1 = (text: string) => (page: Page) =>
  expect(page.getByRole('heading', { name: text, level: 1 })).toBeVisible();
const settings = (role: string, scene = '') =>
  '/p/recent-screw/settings?fake=fast&role=' + role + (scene ? '&review=' + scene : '');
const field = (scene = '', role = 'manager') =>
  `/p/recent-screw/operate/model/field?fake=fast&role=${role}${scene ? '&field=' + scene : ''}`;
const drift = (scene = '', role = 'manager') =>
  `/p/recent-screw/operate/drift?fake=fast&role=${role}${scene ? '&field=' + scene : ''}`;
const open = (text: string) => (page: Page) =>
  page
    .locator('summary')
    .filter({ hasText: new RegExp('^' + text) })
    .click();

async function claimSecond(page: Page) {
  await page.getByRole('radio', { name: /^두 사람 확인/ }).check({ force: true });
  const row = page.locator('.queue-row').first();
  const name = await row.locator('.nm').innerText();
  await row.getByRole('button', { name: /맡고 확인 시작/ }).click();
  await expect(page.locator('.claim-bar')).toBeVisible();
  await expect(page.locator('#main img').first()).toBeVisible();
  return name;
}

const STATES: State[] = [
  {
    dir: 'project-access',
    name: 'settings',
    path: settings('manager'),
    ready: h1('프로젝트 설정'),
  },
  {
    dir: 'project-access',
    name: 'preview',
    path: settings('manager'),
    ready: h1('프로젝트 설정'),
    prep: (p) => p.getByRole('radio', { name: /^지정한 사람만/ }).check(),
  },
  {
    dir: 'project-access',
    name: 'assigned',
    path: settings('manager'),
    ready: h1('프로젝트 설정'),
    prep: async (p) => {
      await p.getByRole('radio', { name: /^지정한 사람만/ }).check();
      await p.getByRole('button', { name: '지정한 사람만 허용' }).click();
      await p.getByLabel('민수 역할').selectOption('inspector');
      await expect(p.getByText(/민수의 역할을/)).toBeVisible();
    },
  },
  {
    dir: 'project-access',
    name: 'people-many',
    path: settings('manager', 'many'),
    ready: h1('프로젝트 설정'),
  },
  {
    dir: 'project-access',
    name: 'checks',
    path: settings('manager'),
    ready: h1('프로젝트 설정'),
    prep: async (p) => {
      await open('두 사람 확인')(p);
      await p.getByRole('radio', { name: '모든 합격을 두 사람이 확인' }).check();
      await p.getByRole('button', { name: '설정 적용' }).click();
      await expect(p.getByText(/두 사람 확인을 켰습니다/)).toBeVisible();
      await expect(p.getByText(/판정이 갈린 사진이 없습니다/)).toBeVisible();
    },
  },
  {
    dir: 'project-access',
    name: 'disagreement',
    path: '/?fake=fast&role=manager&review=second',
    ready: h1('오늘'),
    prep: async (p) => {
      const name = await claimSecond(p);
      await p.locator('.lq-classes input').first().check();
      await p.getByRole('button', { name: /^내 (이름표|표시) 제출$/ }).click();
      await p.getByRole('alertdialog').getByRole('button', { name: '제출' }).click();
      await p.getByRole('button', { name: '반려…' }).click();
      await p.getByRole('checkbox', { name: '정의서 기준과 다름' }).check();
      await p.getByLabel(/^의견/).fill('이름표를 다시 확인합니다.');
      await p.getByRole('button', { name: '반려 확정' }).click();
      await h1('오늘')(p);
      await p.getByRole('button', { name: "'" + name + "' 더보기", exact: true }).click();
      await p.getByRole('menuitem', { name: '프로젝트 설정' }).click();
      await open('두 사람 확인')(p);
      await expect(p.getByRole('row', { name: /이름표를 다시 확인합니다/ })).toBeVisible();
    },
  },
  {
    dir: 'project-access',
    name: 'connections',
    path: settings('admin'),
    ready: h1('프로젝트 설정'),
    prep: async (p) => {
      await open('현장 연결')(p);
      await expect(p.getByRole('row', { name: /라인 키/ })).toBeVisible();
    },
  },
  {
    dir: 'project-access',
    name: 'loading',
    path: settings('manager', 'loading'),
    ready: (p) => expect(p.locator('.state-block')).toBeVisible(),
  },
  {
    dir: 'project-access',
    name: 'error',
    path: settings('manager', 'error'),
    ready: (p) => expect(p.getByRole('alert')).toBeVisible(),
  },
  {
    dir: 'project-access',
    name: 'refused',
    path: settings('viewer'),
    ready: (p) => expect(p.getByRole('alert')).toBeVisible(),
  },
  {
    dir: 'project-access',
    name: 'queue',
    path: '/?fake=fast&role=labeller',
    ready: (p) => expect(p.locator('.queue-row').first()).toBeVisible(),
  },
  {
    dir: 'project-access',
    name: 'queue-mixed',
    path: '/?fake=fast&role=manager&review=second',
    ready: (p) => expect(p.locator('.queue-row').first()).toBeVisible(),
  },
  {
    dir: 'project-access',
    name: 'claimed',
    path: '/?fake=fast&role=labeller',
    ready: (p) => expect(p.locator('.queue-row').first()).toBeVisible(),
    prep: async (p) => {
      await p
        .locator('.queue-row')
        .first()
        .getByRole('button', { name: /맡고 확인 시작/ })
        .click();
      await expect(p.locator('.claim-bar')).toBeVisible();
      await p.getByRole('link', { name: '모두비전 오늘' }).click();
      await expect(p.locator('.queue-row').first()).toContainText('내가 맡음');
    },
  },
  {
    dir: 'project-access',
    name: 'claim-second',
    path: '/?fake=fast&role=manager&review=second',
    ready: h1('오늘'),
    prep: async (p) => void (await claimSecond(p)),
  },
  {
    dir: 'project-access',
    name: 'photos-viewer',
    path: '/p/recent-screw/data?fake=fast&role=viewer',
    ready: (p) => expect(p.locator('.view-grid img').first()).toBeVisible(),
  },
  {
    dir: 'project-access',
    name: 'results-viewer',
    path: '/p/recent-screw/result?fake=fast&role=viewer',
    ready: h1('결과 확인'),
  },
  {
    dir: 'project-access',
    name: 'results-inspector',
    path: '/p/recent-screw/result?fake=fast&role=inspector',
    ready: h1('결과 확인'),
  },
  {
    dir: 'project-access',
    name: 'training-refused',
    path: '/p/recent-screw/train?fake=fast&role=viewer',
    ready: (p) => expect(p.getByRole('alert')).toBeVisible(),
  },

  { dir: 'field', name: 'field', path: field(), ready: h1('현장에서 배운 것') },
  { dir: 'field', name: 'field-empty', path: field('empty'), ready: h1('현장에서 배운 것') },
  {
    dir: 'field',
    name: 'field-send',
    path: field(),
    ready: h1('현장에서 배운 것'),
    prep: async (p) => {
      await open('판정한 사진 보내기')(p);
      await p.getByLabel('사람이 판정한 사진').selectOption({ index: 1 });
      await p.getByRole('button', { name: '이름표 후보로 보내기' }).click();
      await expect(p.getByText(/이름표 후보로 보냈습니다/)).toBeVisible();
    },
  },
  {
    dir: 'field',
    name: 'field-holdout',
    path: field(),
    ready: h1('현장에서 배운 것'),
    prep: async (p) => {
      await open('판정한 사진 보내기')(p);
      for (const index of [1, 2]) {
        await p.getByLabel('사람이 판정한 사진').selectOption({ index });
        await p.getByRole('button', { name: '평가 목록에 담기' }).click();
      }
      await p.getByRole('button', { name: '평가 사진으로 고정' }).click();
      await expect(p.getByRole('button', { name: '고정', exact: true })).toBeVisible();
    },
  },
  {
    dir: 'field',
    name: 'field-review',
    path: field(),
    ready: h1('현장에서 배운 것'),
    prep: async (p) => {
      await open('제안된 이름표 검토')(p);
      await expect(p.getByRole('group', { name: '현장_001.jpg' })).toBeVisible();
    },
  },
  {
    dir: 'field',
    name: 'field-compare',
    path: field(),
    ready: h1('현장에서 배운 것'),
    prep: async (p) => {
      await open('고정한 사진으로 모델 비교')(p);
      await expect(p.locator('details[open] .body p').first()).toBeVisible();
    },
  },
  {
    dir: 'field',
    name: 'field-loading',
    path: field('loading'),
    ready: (p) => expect(p.locator('.state-block')).toBeVisible(),
  },
  {
    dir: 'field',
    name: 'field-error',
    path: field('error'),
    ready: (p) => expect(p.getByRole('alert')).toBeVisible(),
  },
  { dir: 'field', name: 'drift-7', path: drift(), ready: h1('날짜별 판정 변화') },
  {
    dir: 'field',
    name: 'drift-30',
    path: drift(),
    ready: h1('날짜별 판정 변화'),
    prep: async (p) => {
      await p.getByRole('radio', { name: '최근 30일' }).check({ force: true });
      await expect(p.locator('.trend-bars g[data-total]')).toHaveCount(30);
    },
  },
  { dir: 'field', name: 'drift-quiet', path: drift('quiet'), ready: h1('날짜별 판정 변화') },
  { dir: 'field', name: 'drift-short', path: drift('short'), ready: h1('날짜별 판정 변화') },
  { dir: 'field', name: 'drift-empty', path: drift('empty'), ready: h1('날짜별 판정 변화') },
  { dir: 'field', name: 'drift-none', path: drift('none'), ready: h1('날짜별 판정 변화') },
  {
    dir: 'field',
    name: 'drift-limits',
    path: drift(),
    ready: h1('날짜별 판정 변화'),
    prep: async (p) => {
      await open('허용 범위')(p);
      await p.getByLabel('재검률', { exact: true }).fill('30');
      await p.getByRole('button', { name: '허용 범위 저장' }).click();
      await expect(p.getByText(/저장됨 · /)).toBeVisible();
    },
  },
  {
    dir: 'field',
    name: 'drift-viewer',
    path: drift('', 'viewer'),
    ready: h1('날짜별 판정 변화'),
    prep: open('사진 특성'),
  },
  {
    dir: 'field',
    name: 'drift-loading',
    path: drift('loading'),
    ready: (p) => expect(p.locator('.state-block')).toBeVisible(),
  },
  {
    dir: 'field',
    name: 'drift-error',
    path: drift('error'),
    ready: (p) => expect(p.getByRole('alert')).toBeVisible(),
  },
];

test('설계 점검 캡처', async ({ page }) => {
  const metrics: Record<string, unknown[]> = { 'project-access': [], field: [] };
  for (const dir of Object.keys(metrics)) mkdirSync('docs/' + dir, { recursive: true });
  for (const width of [1280, 820])
    for (const theme of ['light', 'dark'] as const)
      for (const s of STATES) {
        await page.setViewportSize({ width, height: 900 });
        await page.emulateMedia({ colorScheme: theme });
        await page.goto(s.path);
        await s.ready(page);
        if (s.prep) await s.prep(page);
        await page.evaluate(() => window.scrollTo(0, 0));
        const m = await page.locator('#main').evaluate((el) => {
          const visible = (b: Element) => {
            const r = b.getBoundingClientRect();
            return r.width > 0 && r.height > 0;
          };
          return {
            words: (el as HTMLElement).innerText.trim().split(/\s+/).filter(Boolean).length,
            height: document.documentElement.scrollHeight,
            buttons: [...el.querySelectorAll('button, a.btn')].filter(visible).length,
            overflow: document.documentElement.scrollWidth > innerWidth,
          };
        });
        expect(m.overflow, `${s.name} ${width} 가로 넘침`).toBe(false);
        metrics[s.dir]!.push({ name: s.name, width, theme, ...m });
        await page.screenshot({
          path: `docs/${s.dir}/${s.name}-${width}-${theme}.png`,
          fullPage: true,
          animations: 'disabled',
        });
      }
  for (const [dir, rows] of Object.entries(metrics))
    writeFileSync(`docs/${dir}/measurements.json`, JSON.stringify(rows, null, 2) + '\n');
});
