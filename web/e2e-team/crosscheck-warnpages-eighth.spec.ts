import { randomBytes } from 'node:crypto';
import { expect, test, type Page } from '@playwright/test';
import { withdrawal } from '../src/messages';
import { overview } from '../src/messages.operation';
import { servedCopies, servedStatus } from '../src/testCopies';
import { login, send } from './two-people';
import { COPY } from './withdrawn';

const M = overview.passCopy;
const title = (page: Page) => page.locator('.project-warnings b');
const next = (page: Page) => page.getByRole('button', { name: '다음 목록 보기' });
const toggle = (page: Page) => page.locator('.op-notice-toggle').filter({ hasText: '사본' });
const rows = (first: number, n: number) =>
  Array.from({ length: n }, (_, i) => ({
    run: 'b'.repeat(32),
    photoId: first + i,
    name: 'sample-' + (first + i) + '.png',
    folder: 'input',
    at: '2026-12-20T12:00:00Z',
    state: 'waiting',
    place: '합격',
    target: '불합격',
    inPassFolder: true,
  }));
function mixed(kinds: number) {
  return {
    ...(kinds >= 2 && { pendingInheritedReturns: 1 }),
    ...(kinds >= 3 && { omittedInspectionCount: 1 }),
    passCopyWarning: COPY,
    passCopyIssues: {
      waiting: 30,
      inPassFolder: 30,
      missing: 1,
      passFolderMissing: 0,
      next: 20,
      items: [
        {
          ...rows(1, 1)[0],
          state: 'missing',
          passFolderMissing: false,
          inPassFolder: false,
          place: null,
          target: null,
        },
        ...rows(2, 19),
      ],
    },
  };
}

test.use({ viewport: { width: 1366, height: 768 } });
async function open(page: Page, body: () => object, later?: () => object) {
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  const result = await send(page, '/projects', 'POST', {
    name: '알림 검토 ' + randomBytes(4).toString('hex'),
    task: 'classification',
  });
  expect(result.status).toBe(201);
  const project = result.value.id as string;
  const api = '**/api/v2/projects/' + project + '/operations-status';
  await page.route(api, (route) =>
    route.fulfill({
      json: {
        activeModelId: null,
        watches: [],
        lineKeys: [],
        failedAlerts: [],
        ...servedStatus(body()),
      },
    }),
  );
  if (later)
    await page.route(api + '/pass-copies?*', (route) =>
      route.fulfill({ json: servedCopies(later()) }),
    );
  await page.goto('/p/' + project + '/operate');
  await expect(page.locator('.pass-copies')).toHaveCount(1);
}

test('WP11 마지막 목록까지 열었으면 사라진 다음 목록 단추를 누르라고 하지 않는다', async ({
  page,
}) => {
  let first = 1;
  const issues = () => ({
    waiting: 21,
    missing: 0,
    inPassFolder: 21,
    items: rows(first, 20),
    next: 20,
  });
  await open(
    page,
    () => ({ passCopyWarning: COPY, passCopyIssues: issues() }),
    () => ({ ...issues(), items: rows(2, 1), next: null }),
  );
  await expect(title(page)).toHaveText(withdrawal.project(21));
  // 첫 목록에서 1, 2번이 빠지고 21, 22번이 들어왔다. 뒤에는 2번만 남았다.
  first = 3;
  await page.evaluate(() => {
    for (const visibilityState of ['hidden', 'visible']) {
      Object.defineProperty(document, 'visibilityState', {
        value: visibilityState,
        configurable: true,
      });
      document.dispatchEvent(new Event('visibilitychange', { bubbles: true }));
    }
  });
  await expect(page.getByText(withdrawal.firstList)).toHaveCount(1);
  await next(page).click();
  await expect(page.getByText(/sample-2\.png/)).toBeVisible();
  await expect(next(page)).toHaveCount(0);
  await expect(page.locator('.pass-copies li')).toHaveCount(21);
  expect(await page.locator('body').innerText()).not.toContain('‘다음 목록 보기’로');
});

test('WP12 접힌 사본 단추에서 유일한 합격 폴더 수를 함께 읽을 수 있다', async ({ page }) => {
  await open(page, () => mixed(3));
  const head = toggle(page);
  await expect(head).toHaveAttribute('aria-expanded', 'false');
  await expect(page.getByText(M.inPassFolder(30))).toBeVisible();
  await head.focus();
  await page.keyboard.press('Tab');
  await expect(page.locator('.op-notice-toggle').last()).toBeFocused();
  await page.keyboard.press('Shift+Tab');
  await expect(head).toBeFocused();
  const tree = await head.ariaSnapshot();
  const description = await head.evaluate((el) =>
    (el.getAttribute('aria-describedby') ?? '')
      .split(' ')
      .map((id) => document.getElementById(id)?.textContent)
      .join(' '),
  );
  expect(tree + description).toContain(M.inPassFolder(30));
});

test('WP13 알림 세 종류에서 사본을 펼친 직후 첫 조치 한 줄이 다음 목록 단추 위로 보인다', async ({
  page,
}) => {
  let kinds = 1;
  await open(page, () => mixed(kinds));
  const box = page.locator('.op-notices');
  const lead = page.getByText(M.inPassFolder(30));
  const dir = process.env.MV_COUNT_VIEWS;
  const visible: number[] = [];
  for (kinds of [1, 2, 3]) {
    for (const [width, height] of [
      [1366, 768],
      [1920, 1080],
    ] as const) {
      const colorScheme = width === 1366 ? 'light' : 'dark';
      await page.emulateMedia({ colorScheme });
      await page.setViewportSize({ width, height });
      await page.reload();
      await expect(title(page)).toHaveText(withdrawal.project(0));
      await expect(lead).toHaveCount(1);
      await expect(lead).toBeVisible();
      const shot = async (name: string) => {
        if (!dir) return;
        const clip = (await box.boundingBox())!;
        await page.screenshot({
          path: dir + '/' + name + '-' + kinds + '-' + width + '.png',
          clip,
        });
      };
      if (kinds === 3) {
        await expect(toggle(page)).toHaveAttribute('aria-expanded', 'false');
        await page.waitForTimeout(400);
        await shot('folded');
        await toggle(page).click();
      }
      await expect(lead).toHaveCount(1);
      await expect(next(page)).toBeVisible();
      await page.waitForTimeout(400);
      await shot('open');
      const info = await box.evaluate((el) => {
        const bounds = el.getBoundingClientRect();
        const button = el.querySelector('.op-notice-next button')!.getBoundingClientRect();
        const bar = el.querySelector('.op-notice-next')!.getBoundingClientRect();
        const text = el.querySelector('.pass-copies > p:not(.op-notice-lead)')!;
        const r = document.createRange();
        r.selectNodeContents(text);
        const first = r.getClientRects()[0]!;
        const lead = getComputedStyle(el.querySelector('.op-notice-lead')!);
        return {
          gap: Math.floor(bar.top - first.bottom),
          fits: button.top >= bounds.top && button.bottom <= bounds.bottom + 1,
          color: [lead.color, lead.backgroundColor, lead.fontSize],
          count: el.querySelectorAll('.op-notice-toggle').length || el.children.length,
        };
      });
      if (dir) console.log('notice', kinds, width, JSON.stringify(info));
      expect(info.fits).toBe(true);
      visible.push(info.gap);
    }
  }
  expect(Math.min(...visible)).toBeGreaterThanOrEqual(0);
});

test('WP14 다음 목록을 읽는 동안 남은 사본이 이동하면 더 없는 행을 있다고 말하지 않는다', async ({
  page,
}) => {
  const first = mixed(1);
  const left = { ...first.passCopyIssues, waiting: 19, inPassFolder: 19, next: null };
  let moved = false;
  await open(
    page,
    () =>
      moved ? { ...first, passCopyIssues: { ...left, items: first.passCopyIssues.items } } : first,
    () => {
      moved = true;
      return { ...left, items: [] };
    },
  );
  const extra = page.getByText(M.more(11));
  await expect(extra).toBeVisible();
  await next(page).click();
  await expect(next(page)).toHaveCount(0);
  expect(await extra.count()).toBe(0);
});

test('제목의 수와 펼치기 전후의 수는 한 곳에만 있다. 모순이나 0이면 수를 찍지 않는다', async ({
  page,
}) => {
  let state: object = {};
  for (const kinds of [1, 2, 3]) {
    const { passCopyIssues, ...rest } = mixed(kinds);
    for (const mode of ['title', 'lead', 'zero', 'bad'] as const) {
      const count = mode === 'zero' ? 0 : 1;
      const item = {
        ...rows(1, 1)[0],
        inPassFolder: mode === 'title',
        target: count ? '재검' : '합격',
      };
      const showLead = mode === 'lead';
      state = {
        ...rest,
        passCopyWarning: count ? COPY : null,
        passCopyIssues: {
          missing: showLead ? 1 : 0,
          passFolderMissing: 0,
          waiting: 1,
          inPassFolder: count,
          next: null,
          items: showLead ? [passCopyIssues.items[0], ...rows(2, 1)] : [item],
        },
      };
      if (kinds === 1 && mode === 'title') await open(page, () => state);
      else await page.reload();
      const notice = page.locator('.pass-copies');
      await expect(notice).toHaveCount(1);
      if (mode === 'zero') await expect(title(page)).toHaveCount(0);
      else
        await expect(title(page)).toHaveText(
          withdrawal.project(mode === 'bad' ? null : showLead ? 0 : 1),
        );
      if (mode === 'bad') await expect(page.getByText(withdrawal.unsettled)).toBeVisible();
      const line = page.getByText(M.inPassFolder(1));
      await expect(line).toHaveCount(Number(showLead));
      if (kinds === 3) {
        await expect(toggle(page)).toHaveAttribute('aria-expanded', 'false');
        if (showLead) await expect(line).toBeVisible();
        await toggle(page).click();
      }
      await expect(notice).toBeVisible();
      await expect(line).toHaveCount(Number(showLead));
      if (showLead) await expect(line).toBeVisible();
    }
  }
});

test('WP15 사본이 아닌 파일의 확인 양식이 사진의 사본이라고 하지 않는다', async ({ page }) => {
  const item = {
    ...rows(1, 1)[0],
    state: 'foreign',
    finding: 1,
    file: '합격/sample-1.png',
    inPassFolder: false,
    target: null,
  };
  await open(page, () => ({
    passCopyIssues: {
      missing: 0,
      waiting: 0,
      foreign: 1,
      inPassFolder: 0,
      items: [item],
      next: null,
    },
  }));
  const group = page.locator('.pass-copies');
  await expect(group).toContainText('서버가 만든 사본이 아니어서 그대로 두었습니다.');
  await group.getByRole('button', { name: M.acknowledge, exact: true }).click();
  const text = await group.getByRole('form').innerText();
  expect(text).not.toContain('sample-1.png의 사본');
});

test('같은 사진의 미발견 두 건을 함께 기록할 때 사진과 사본을 구별한다', async ({ page }) => {
  const items = ['', 'c'.repeat(32)].map((publication) => ({
    ...rows(1, 1)[0],
    state: 'missing',
    passFolderMissing: false,
    publication,
    place: null,
    target: null,
    inPassFolder: false,
  }));
  await open(page, () => ({
    passCopyIssues: {
      passFolderMissing: 0,
      missing: 2,
      waiting: 0,
      inPassFolder: 0,
      items,
      next: null,
    },
  }));
  const group = page.locator('.pass-copies');
  await expect(group).toContainText('합격 판정을 거둔 사진의 사본 2개가');
  await group.getByRole('button', { name: '합격 폴더에 없는 사본 2개 한꺼번에 기록' }).click();
  await expect(group.getByRole('form')).toContainText('sample-1.png, sample-1.png의 사본 2개');
});
