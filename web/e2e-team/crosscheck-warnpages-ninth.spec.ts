import { randomBytes } from 'node:crypto';
import { expect, test, type Page } from '@playwright/test';
import { withdrawal as W } from '../src/messages';
import { overview } from '../src/messages.operation';
import { login, send } from './two-people';
import { COPY } from './withdrawn';

const M = overview.passCopy;
const REMOVE =
  '이 사진은 합격이 아닙니다. 사본이 합격 폴더에 남아 있을 수 있으나 서버에서 옮길 수 없습니다. 출하에 사용하지 마십시오. 운영 현황에서 사본을 확인하고 조치 내용을 기록하십시오.';
const row = (photoId: number) => ({
  run: 'b'.repeat(32),
  photoId,
  name: 'sample-' + photoId + '.png',
  folder: 'input',
  at: '2026-12-20T12:00:00Z',
  state: 'waiting',
  place: '합격',
  target: '불합격',
  inPassFolder: true,
  warnsPhoto: true,
});
const items = Array.from({ length: 20 }, (_, i) => row(i + 1));
const first = { items, waiting: 21, missing: 0, next: 20, inPassFolder: 21, warnsPhoto: 21 };
const next = (page: Page) => page.getByRole('button', { name: M.next });
const title = (page: Page) => page.locator('.project-warnings b');
const notice = (page: Page) => page.locator('.pass-copies');
const toggle = (page: Page) => page.locator('.op-notice-toggle').filter({ hasText: '사본' });
async function open(page: Page, status: () => object | Promise<object>, later?: () => object) {
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  const p = await send(page, '/projects', 'POST', {
    name: '사본 경고 ' + randomBytes(4).toString('hex'),
    task: 'classification',
  });
  expect(p.status).toBe(201);
  const id = p.value.id as string;
  const at = '**/api/v2/projects/' + id + '/operations-status';
  await page.route(at, async (r) =>
    r.fulfill({
      json: {
        activeModelId: null,
        watches: [],
        lineKeys: [],
        failedAlerts: [],
        passCopyWarning: COPY,
        ...(await status()),
      },
    }),
  );
  if (later) await page.route(at + '/pass-copies?*', (r) => r.fulfill({ json: later() }));
  await page.goto('/p/' + id + '/operate');
  await expect(notice(page)).toHaveCount(1);
}

test('WP18 다음 목록이 다른 총수를 보내면 새 첫 목록을 기다리면서 옛 대기 수를 단정하지 않는다', async ({
  page,
}) => {
  await page.clock.install();
  let reads = 0,
    follows = 0;
  let release = () => {};
  await open(
    page,
    async () => {
      reads++;
      if (follows && reads === follows + 1)
        await new Promise<void>((r) => {
          release = r;
        });
      return { passCopyIssues: first };
    },
    () => {
      follows++;
      return { ...first, waiting: 20, inPassFolder: 20, warnsPhoto: 20, items: [], next: null };
    },
  );
  await expect(title(page)).toHaveText(W.project(21));
  const during = [];
  for (let i = 1; i <= 3; i++) {
    await next(page).click();
    await expect.poll(() => reads).toBe(i + 1);
    await expect(title(page)).toHaveText(W.project(null));
    await expect(next(page)).toHaveCount(0);
    await expect(page.getByText(M.more(1))).toHaveCount(0);
    during.push((await notice(page).innerText()).includes(M.waiting(21)));
    release();
    await expect(next(page)).toBeVisible();
    await expect(title(page)).toHaveText(W.project(21));
  }
  await page.clock.runFor(31000);
  await expect.poll(() => reads).toBe(5);
  expect(follows).toBe(3);
  console.log('repeat-check', reads, follows, during);
  expect(during).toEqual([false, false, false]);
});

test('WP19 첫 목록과 합계가 같아도 뒤쪽 사본의 바뀐 사유를 다시 확인할 수 있다', async ({
  page,
}) => {
  await page.clock.install();
  let reads = 0,
    cause = 'name_taken';
  const base = { ...first, inPassFolder: 20, warnsPhoto: 20 };
  await open(
    page,
    () => {
      reads++;
      return { passCopyIssues: base };
    },
    () => ({
      ...base,
      items: [
        {
          ...row(21),
          inPassFolder: false,
          warnsPhoto: false,
          place: '재검',
          target: '합격',
          cause,
        },
      ],
      next: null,
    }),
  );
  await next(page).click();
  await expect(notice(page)).toContainText(M.cause.name_taken);
  cause = 'not_comparable';
  // 다른 상태 조회도 있을 수 있으므로 세 주기 각각의 새 답을 직접 기다린다.
  for (let i = 0; i < 3; i++) {
    const before = reads;
    const response = page.waitForResponse((r) => r.url().endsWith('/operations-status'), {
      timeout: 10000,
    });
    await page.clock.runFor(31000);
    await (await response).finished();
    expect(reads).toBeGreaterThan(before);
  }
  await page.waitForTimeout(350);
  console.log('tail-check', reads);
  const visible = await notice(page).innerText();
  const canRead = await next(page).isVisible();
  await page.reload();
  await next(page).click();
  await expect(notice(page)).toContainText(M.cause.not_comparable);
  expect(canRead || !visible.includes(M.cause.name_taken)).toBe(true);
});

test('WP20 합격 폴더 자체가 사라져 위치를 모를 때 본문도 사본이 없다고 단정하지 않는다', async ({
  page,
}) => {
  await open(page, () => ({
    passCopyWarning: REMOVE,
    passCopyIssues: {
      passFolderMissing: 1,
      missing: 1,
      waiting: 0,
      inPassFolder: 0,
      warnsPhoto: 1,
      next: null,
      items: [
        {
          ...row(1),
          passFolderMissing: true,
          state: 'missing',
          place: null,
          target: null,
          inPassFolder: false,
        },
      ],
    },
  }));
  await expect(page.getByText(REMOVE)).toBeVisible();
  await expect(title(page)).toHaveText(W.project(0));
  const text = await notice(page).innerText();
  expect(text).not.toContain('합격 폴더에 없습니다.');
});

test('폴더 변경 한 건은 제목에 한 번만 세고 원래 폴더를 다시 연결하도록 안내한다', async ({
  page,
}) => {
  await open(page, () => ({
    omittedInspectionCount: 1,
    pendingInheritedReturns: 1,
    passCopyIssues: {
      waiting: 1,
      missing: 0,
      inPassFolder: 1,
      warnsPhoto: 1,
      next: null,
      folderChanged: 1,
      items: [{ ...row(1), folderChanged: true, place: null, reason: 'folder_changed' }],
    },
  }));
  await expect(title(page)).toHaveText(W.project(1));
  await expect(page.locator('.op-notice-lead')).toHaveCount(0);
  await expect(toggle(page)).not.toHaveAttribute('aria-describedby', /.+/);
  await toggle(page).click();
  await expect(notice(page)).toContainText('원래의 판정별 복사 폴더를 다시 연결하십시오.');
  await expect(notice(page)).toContainText(M.placeUnknown('불합격'));
  await expect(page.getByText(M.inPassFolder(1))).toHaveCount(0);
});

test('세 알림의 첫 조치와 단추 및 접힌 줄의 설명을 두 창 크기와 두 색에서 확인한다', async ({
  page,
}) => {
  const missing = { ...row(22), state: 'missing', place: null, target: null, inPassFolder: false };
  await open(
    page,
    () => ({
      omittedInspectionCount: 1,
      pendingInheritedReturns: 1,
      passCopyWarning:
        '합격 폴더에 사본이 없었습니다. 부품이 다음 공정으로 넘어갔을 수 있습니다. 부품을 확인하고 운영 현황에 조치 내용을 기록하십시오.',
      passCopyIssues: { ...first, waiting: 20, missing: 1, inPassFolder: 20 },
    }),
    () => ({ ...first, items: [missing], waiting: 20, missing: 1, inPassFolder: 20, next: null }),
  );
  for (const colorScheme of ['light', 'dark'] as const)
    for (const [width, height] of [
      [1366, 768],
      [1920, 1080],
    ] as const) {
      await page.setViewportSize({ width, height });
      await page.emulateMedia({ colorScheme });
      await page.reload();
      const head = toggle(page);
      await expect(head).toHaveAccessibleDescription(M.inPassFolder(20));
      await expect(page.getByText(M.inPassFolder(20))).toHaveCount(1);
      await page.waitForTimeout(400);
      await head.click();
      await expect(head).toBeFocused();
      await expect(next(page)).toBeVisible();
      await page.waitForTimeout(350);
      const info = await page.locator('.op-notices').evaluate((box) => {
        const frame = box.getBoundingClientRect();
        const lead = box.querySelector('.op-notice-lead')!;
        const style = getComputedStyle(lead);
        const bar = box.querySelector('.op-notice-next')!.getBoundingClientRect();
        const button = box.querySelector('.op-notice-next button')!.getBoundingClientRect();
        const p = box.querySelector('.pass-copies > p')!;
        const range = document.createRange();
        range.selectNodeContents(p);
        const first = range.getClientRects()[0]!;
        const middle = document.elementFromPoint(first.left + 5, first.bottom - 1);
        return {
          gap: Math.floor(bar.top - first.bottom),
          whole: button.bottom <= frame.bottom + 1 && button.top >= frame.top,
          visible: middle === p,
          color: style.color,
          background: style.backgroundColor,
          lead: lead.getBoundingClientRect().top >= frame.top,
        };
      });
      console.log('notice-check', width, colorScheme, JSON.stringify(info));
      expect(info.gap).toBeGreaterThanOrEqual(0);
      expect(info).toMatchObject({ whole: true, visible: true, lead: true });
    }
});

test('WP20 이전 서버에서 미발견 사유를 구분하지 않으면 연결과 부품을 조건부로 안내한다', async ({
  page,
}) => {
  await open(page, () => ({
    passCopyWarning: REMOVE,
    passCopyIssues: {
      missing: 1,
      waiting: 0,
      inPassFolder: 0,
      warnsPhoto: 1,
      next: null,
      items: [{ ...row(1), state: 'missing', place: null, target: null, inPassFolder: false }],
    },
  }));
  const group = notice(page);
  await expect(group).toHaveAccessibleName(M.titleMissingUnknown);
  await expect(group).toContainText('폴더가 연결되지 않았다면 다시 연결해 확인');
  await expect(group).toContainText(
    '폴더가 연결되어 있었다면 다음 공정에서 이미 가져갔을 수 있으니 해당 부품을 확인하십시오.',
  );
  await expect(group.locator('li')).toContainText(M.stateMissingUnknown);
  await expect(group).not.toContainText('합격 폴더에 없');
});

test('WP20 합격 폴더를 찾지 못한 사본과 읽은 폴더에 없는 사본을 따로 센다', async ({ page }) => {
  await open(page, () => ({
    passCopyWarning: REMOVE,
    passCopyIssues: {
      missing: 3,
      passFolderMissing: 1,
      waiting: 0,
      inPassFolder: 0,
      warnsPhoto: 3,
      next: null,
      items: [1, 2, 3].map((id) => ({
        ...row(id),
        state: 'missing',
        place: null,
        target: null,
        inPassFolder: false,
        passFolderMissing: id === 1,
      })),
    },
  }));
  const group = notice(page);
  await expect(group).toHaveAccessibleName(M.titleMissingFolder);
  await expect(group).toContainText(M.missingFolder(1));
  await expect(group).toContainText(M.missing(2));
  await expect(group).toContainText('사본이 있으면 직접 꺼내고');
  await expect(group.locator('li').filter({ hasText: M.stateMissingFolder })).toHaveCount(1);
  await expect(group.locator('li').filter({ hasText: M.stateMissing })).toHaveCount(2);
});

test('WP19 WP25 뒤 두 쪽 중 두 번째 조회가 실패해도 시각과 두 쪽을 남기고 다음 주기에 모두 다시 읽는다', async ({
  page,
}) => {
  await page.clock.install();
  const base = { ...first, waiting: 61, inPassFolder: 61, warnsPhoto: 61 };
  await open(page, () => ({ passCopyIssues: base }));
  const requests: number[] = [];
  let fail = false;
  await page.route('**/operations-status/pass-copies?*', async (route) => {
    const offset = Number(new URL(route.request().url()).searchParams.get('offset'));
    requests.push(offset);
    if (fail && offset === 40) return route.abort();
    return route.fulfill({
      json: { ...base, items: items.map((item) => row(offset + item.photoId)), next: offset + 20 },
    });
  });
  await next(page).click();
  await expect(notice(page).locator('li')).toHaveCount(40);
  await next(page).click();
  await expect(notice(page).locator('li')).toHaveCount(60);
  fail = true;
  await page.clock.runFor(16_000);
  await expect.poll(() => requests).toEqual([20, 40, 20, 40]);
  const failed = notice(page).getByText(
    /뒤 목록을 다시 읽지 못해 .*\d\d:\d\d:\d\d에 읽은 사본 목록/,
  );
  await expect(failed).toBeVisible();
  await expect(notice(page).locator('li')).toHaveCount(60);
  fail = false;
  await page.clock.runFor(16_000);
  await expect.poll(() => requests).toEqual([20, 40, 20, 40, 20, 40]);
  await expect(failed).toHaveCount(0);
  await expect(notice(page).locator('li')).toHaveCount(60);
});

test('WP25 뒤 목록을 다시 읽는 중 새 현황이 오면 새 범위만 한꺼번에 바꾸고 세 주기 동안 초점을 둔다', async ({
  page,
}) => {
  await page.clock.install();
  const base = { ...first, waiting: 61, inPassFolder: 61, warnsPhoto: 61 };
  let changed = false;
  await open(page, () => ({
    passCopyIssues: changed
      ? { ...base, items: items.map((item) => ({ ...item, name: 'new-' + item.name })) }
      : base,
  }));
  let release = () => {};
  const hold = new Promise<void>((done) => {
    release = done;
  });
  let series = 0;
  const asked: number[] = [];
  await page.route('**/operations-status/pass-copies?*', async (route) => {
    const offset = Number(new URL(route.request().url()).searchParams.get('offset'));
    if (offset === 20) series++;
    const turn = series;
    asked.push(offset);
    if (turn === 2 && offset === 40) await hold;
    await route.fulfill({
      json: {
        ...base,
        items: items.map((item) => ({
          ...row(offset + item.photoId),
          name: 'sample-' + (offset + item.photoId) + '-' + turn + '.png',
        })),
        next: offset + 20,
      },
    });
  });
  const rows = notice(page).locator('li');
  for (const count of [40, 60]) {
    await next(page).click();
    await expect(rows).toHaveCount(count);
  }
  const focused = rows.filter({ hasText: 'sample-45-' }).getByRole('link', { name: M.link });
  await focused.focus();
  for (const expected of [1, 3, 4]) {
    await page.clock.fastForward(16_000);
    await expect.poll(() => asked.length).toBe(expected === 1 ? 4 : expected * 2);
    await expect(rows.filter({ hasText: 'sample-21-' + expected + '.png' })).toHaveCount(1);
    await expect(rows.filter({ hasText: 'sample-45-' + expected + '.png' })).toHaveCount(1);
    await expect(focused).toBeFocused();
    if (expected === 1) changed = true;
    if (expected === 3) release();
  }
  expect(asked).toEqual([20, 40, 20, 40, 20, 40, 20, 40]);
});
