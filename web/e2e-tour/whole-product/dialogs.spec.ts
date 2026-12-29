import { test, type Page } from '@playwright/test';
import { join } from 'node:path';
import {
  PAIR,
  button,
  calm,
  open,
  photos,
  scene,
  signIn,
  size,
  snap,
  state,
  type Look,
  type Who,
} from './kit';

/** 단추를 눌러야 나오는 창과 상태. 저장하거나 지우는 마지막 단추는 누르지 않는다. */
const main = `/p/${state.main}`;
const pick = async (p: Page, label: string, files: string | string[]) => {
  const chooser = p.waitForEvent('filechooser');
  await button(p, label).click();
  await (await chooser).setFiles(files);
};
const review = async (p: Page) => {
  await button(p, /^확인 시작|^이어서 확인|^재검 확인/).click();
  await p.locator('.review').waitFor();
};

const scenes: [string, Who, string, (p: Page) => Promise<unknown>][] = [
  ['guide', 'quality', '/', async (p) => p.waitForTimeout(300)],
  [
    'new-sort',
    'quality',
    '/',
    async (p) => p.getByText('양품/불량 분류', { exact: true }).first().click(),
  ],
  ['shortcuts', 'quality', `${main}/data`, async (p) => button(p, /단축키/).click()],
  ['account-menu', 'admin', '/', async (p) => p.getByText('최관리').first().click()],
  [
    'photo-selected',
    'quality',
    `${main}/data`,
    async (p) => p.locator('button.thumb').nth(3).click(),
  ],
  [
    'photo-large',
    'quality',
    `${main}/data`,
    async (p) => p.locator('button.thumb').nth(3).dblclick(),
  ],
  [
    'result-photo',
    'quality',
    `${main}/result`,
    async (p) => p.locator('#main button:has(img)').first().click(),
  ],
  [
    'result-report',
    'quality',
    `${main}/result`,
    async (p) => {
      await button(p, '모델 결과 보고서').click();
      await p.waitForTimeout(8000);
    },
  ],
  [
    'result-single',
    'quality',
    `${main}/result`,
    async (p) => {
      await pick(p, '사진 선택', join(photos, 'feed', 'line-001.jpg'));
      await p.waitForTimeout(4000);
    },
  ],
  [
    'models-compare',
    'quality',
    `${main}/operate/model`,
    async (p) => {
      const boxes = p.getByRole('checkbox', { name: /비교에 넣기/ });
      await boxes.first().check();
      await boxes.nth(1).check();
      await button(p, '선택한 모델 비교').click();
    },
  ],
  [
    'designate',
    'quality',
    `${main}/operate/model`,
    async (p) => {
      await button(p, '운영 모델로 지정…').click();
      await p.getByRole('alertdialog').waitFor();
      await p.waitForTimeout(3000);
    },
  ],
  [
    'designate-details',
    'quality',
    `${main}/operate/model`,
    async (p) => {
      await button(p, '운영 모델로 지정…').click();
      const dialog = p.getByRole('alertdialog');
      await dialog.getByText('자세히: 바뀌는 것과 판정 기준').click();
      await p.waitForTimeout(2500);
      await dialog.getByTestId('routing-forecast').scrollIntoViewIfNeeded();
    },
  ],
  [
    'rollback',
    'quality',
    `${main}/operate/model`,
    async (p) => {
      await button(p, '이전 모델로 되돌리기…').click();
      await p.getByRole('alertdialog').waitFor();
      await p.waitForTimeout(2500);
    },
  ],
  [
    'sheet-limits',
    'quality',
    `${main}/operate/model/evaluation`,
    async (p) => p.getByRole('link', { name: '한도 정하기' }).first().click(),
  ],
  ['review-first', 'inspector', `${main}/operate/inspect/${state.runs.main!.at(-1)}`, review],
  [
    'review-keys',
    'inspector',
    `${main}/operate/inspect/${state.runs.main!.at(-1)}`,
    async (p) => {
      await review(p);
      await p.keyboard.press('?');
    },
  ],
  [
    'review-boxes',
    'inspector',
    `/p/${state.boxes}/operate/inspect/${state.runs.boxes?.at(-1)}`,
    review,
  ],
  [
    'review-good',
    'inspector',
    `/p/${state.good}/operate/inspect/${state.runs.good?.at(-1)}`,
    review,
  ],
  [
    'run-all',
    'quality',
    `${main}/operate/inspect/${state.runs.main![2]}`,
    async (p) => p.getByRole('radio', { name: /^전체/ }).first().check({ force: true }),
  ],
  [
    'run-files',
    'quality',
    `${main}/operate/inspect/${state.runs.main![2]}`,
    async (p) => p.getByText('판정별 폴더로 복사 · 보관').click(),
  ],
  [
    'run-report',
    'quality',
    `${main}/operate/inspect/${state.runs.main![2]}`,
    async (p) => button(p, /현장 검사 보고서/).click(),
  ],
  ['live', 'quality', `${main}/operate/inspect/${state.live}`, async (p) => p.waitForTimeout(1500)],
  [
    'inspect-chosen',
    'quality',
    `${main}/operate/inspect`,
    async (p) => {
      await pick(p, '폴더 선택', join(photos, 'days', '1'));
      await p.waitForTimeout(800);
    },
  ],
  [
    'folder-add',
    'admin',
    '/admin/folders',
    async (p) => {
      // 허용하지 않은 경로를 넣었을 때의 안내를 본다
      await p.getByLabel('이름', { exact: true }).last().fill('2라인 입고');
      await p.getByLabel('입력 폴더 경로').first().fill('/srv/other');
      await button(p, /등록$/)
        .click({ timeout: 3000 })
        .catch(() => {});
      await p.waitForTimeout(1000);
    },
  ],
  [
    'records-search',
    'quality',
    `${main}/operate/records`,
    async (p) => {
      await p.getByLabel('검색어', { exact: true }).fill('D6-004.jpg');
      await button(p, '조회').click();
      await p.waitForTimeout(1200);
    },
  ],
];

for (const [name, ...rest] of scenes) test(name, ({ browser }) => scene(browser, name, ...rest));

/** 휴대전화 너비에서 폴더를 고르고 한 장을 연다 */
test('phone', async ({ browser }) => {
  const page = await open(browser, 'quality', '420-light');
  await page.goto(`${main}/operate/inspect`);
  await calm(page);
  await page.getByRole('radio', { name: '서버 폴더' }).click({ force: true });
  await calm(page);
  await snap(page, 'phone-folder', '420-light');
  await page.goto(`${main}/operate/inspect/${state.runs.main!.at(-1)}`);
  await calm(page);
  await review(page);
  await calm(page);
  await snap(page, 'phone-review', '420-light', true);
  await page.context().close();
});

/** 저장하지 못한 판정: 서버가 판정을 받지 않을 때 한 장을 확정하고 목록으로 나온다 */
test('unsaved', async ({ browser }) => {
  const page = await open(browser, 'inspector');
  await page.goto(`${main}/operate/inspect/${state.runs.main!.at(-1)}`);
  await calm(page);
  await review(page);
  await page.route(/\/api\/v2\/projects\//, (route) =>
    route.request().method() === 'GET'
      ? route.fallback()
      : route.fulfill({
          status: 500,
          contentType: 'application/json',
          body: '{"code":"internal_error","message":"요청을 처리하지 못했습니다."}',
        }),
  );
  await page.locator('.review[data-confirm-photo]').waitFor();
  await page.keyboard.press('f');
  await page.waitForTimeout(1500);
  await snap(page, 'unsaved-review', '1366-light');
  await button(page, '목록으로').click();
  await page.waitForTimeout(1500);
  for (const look of PAIR) {
    await page.emulateMedia({ colorScheme: look.endsWith('dark') ? 'dark' : 'light' });
    await page.setViewportSize(size(look));
    await page.waitForTimeout(300);
    await snap(page, 'unsaved-list', look);
  }
  await page.context().close();
});

test('sign-in', async ({ browser }) => {
  for (const look of ['1366-light', '1920-dark'] as Look[]) {
    const context = await browser.newContext({
      viewport: size(look),
      colorScheme: look.endsWith('dark') ? 'dark' : 'light',
    });
    const page = await context.newPage();
    await page.goto('/');
    await page.getByLabel('로그인 아이디').waitFor();
    await calm(page);
    await snap(page, 'signin', look);
    if (look === '1366-light') {
      await page.getByLabel('로그인 아이디').fill('nobody.here');
      await page.getByLabel('비밀번호', { exact: true }).fill('not-the-password');
      await button(page, '로그인').click();
      await page.waitForTimeout(1500);
      await snap(page, 'signin-refused', look);
      await signIn(page, 'viewer');
    }
    await context.close();
  }
});
