import { partImage } from '../e2e-http/images';
import { randomBytes } from 'node:crypto';
import { expect, test, type Page } from '@playwright/test';
import { withdrawal as W } from '../src/messages';
import { login, send } from './two-people';
import { COPY } from './withdrawn';

test.use({ viewport: { width: 1366, height: 768 } });
test.beforeEach(async ({ page }) => {
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
});
function gate() {
  let release = () => {};
  const wait = new Promise<void>((resolve) => {
    release = resolve;
  });
  return { wait, release };
}
const visibility = (page: Page, value: string) =>
  page.evaluate((state) => {
    Object.defineProperty(document, 'visibilityState', { value: state, configurable: true });
    document.dispatchEvent(new Event('visibilitychange', { bubbles: true }));
  }, value);
const path = (id: string) => '/p/' + id + '/operate/';
const api = (id: string) => '**/api/v2/projects/' + id;
const status = { activeModelId: null, watches: [], lineKeys: [], failedAlerts: [] };
async function project(page: Page) {
  const result = await send(page, '/projects', 'POST', {
    name: '경고 검토 ' + randomBytes(4).toString('hex'),
    task: 'classification',
  });
  expect(result.status).toBe(201);
  return result.value.id as string;
}

const id = 'd'.repeat(32);
const row = (photoId: number) => ({
  run: id,
  photoId,
  name: 'sample-' + photoId + '.png',
  folder: 'input',
  at: '2026-12-20T12:00:00Z',
  state: 'waiting',
  place: '합격',
  target: '불합격',
  folderChanged: false,
});
const answer = (items: ReturnType<typeof row>[], inPassFolder: number) => ({
  ...status,
  passCopyWarning: COPY,
  passCopyIssues: { items, missing: 0, waiting: items.length, inPassFolder, next: null },
});
const bad = answer([row(1), row(2)], 1);
const title = (page: Page) => page.locator('.project-warnings b');

test('모순이 10분간 이어져도 같은 안내 한 줄과 링크가 남고 전체 답에서 사라진다', async ({
  page,
}) => {
  const p = await project(page);
  let reads = 0,
    open = 0,
    peak = 0,
    body = bad;
  const again = gate();
  await page.clock.install();
  await page.route(api(p) + '/operations-status', async (route) => {
    peak = Math.max(peak, ++open);
    if (++reads === 2) await again.wait;
    await route.fulfill({ json: body });
    open--;
  });
  await page.goto(path(p) + 'records');
  const line = page.getByRole('status').filter({ hasText: W.unsettled });
  await expect.poll(() => reads).toBe(2);
  await expect(title(page)).toHaveText(W.project(null));
  await expect(line).toHaveCount(0);
  again.release();
  await expect(line).toBeVisible();
  const link = page.getByRole('link', { name: W.toStatus, exact: true });
  await expect(link).toHaveAttribute('href', '/p/' + p + '/operate');
  const node = await line.elementHandle();
  await line.evaluate((el) => {
    const observer = new MutationObserver(() => el.setAttribute('data-repeat', 'yes'));
    observer.observe(el, { childList: true, subtree: true, characterData: true });
  });
  for (const colorScheme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme });
    for (const [width, height] of [
      [1366, 768],
      [1920, 1080],
    ] as const) {
      await page.setViewportSize({ width, height });
      await page.waitForTimeout(250);
      const parent = line.locator('..');
      expect(
        await parent.evaluate((el) => {
          const range = document.createRange();
          range.selectNodeContents(el);
          const text = range.getBoundingClientRect(),
            box = el.getBoundingClientRect();
          return (
            text.height <= parseFloat(getComputedStyle(el).lineHeight) + 1 &&
            text.right <= box.right + 1 &&
            box.right <= innerWidth
          );
        }),
      ).toBe(true);
      if (process.env.MV_SIXTH_SHOTS)
        await page.screenshot({
          path: process.env.MV_SIXTH_SHOTS + '/warning-' + width + '-' + colorScheme + '.png',
        });
    }
  }
  for (let i = 1; i <= 20; i++) {
    await page.clock.runFor(30_000);
    await expect.poll(() => reads).toBe(2 + i);
    await expect.poll(() => open).toBe(0);
    await expect(title(page)).toHaveText(W.project(null));
    await expect(line).toHaveCount(1);
  }
  expect(peak).toBeLessThanOrEqual(2);
  expect(await node.evaluate((el) => el.isConnected && !el.hasAttribute('data-repeat'))).toBe(true);
  console.log('ten minutes', { reads, peak });
  body = answer([row(1)], 1);
  await page.clock.runFor(30_000);
  await expect(title(page)).toHaveText(W.project(1));
  await expect(line).toHaveCount(0);
  expect(reads).toBe(23);
});

test('두 프로젝트를 따로 열고 한 탭에서 돌아온 뒤 늦게 온 이전 합계는 쓰지 않는다', async ({
  page,
  context,
}) => {
  const p = await project(page),
    q = await project(page);
  const other = await context.newPage();
  await other.route(api(q) + '/operations-status', (route) =>
    route.fulfill({ json: answer([row(1), row(2), row(3)], 3) }),
  );
  await other.goto(path(q) + 'records');
  await expect(title(other)).toHaveText(W.project(3));
  const old = gate(),
    returned = gate();
  let n = 0;
  await page.clock.install();
  await page.route(api(p) + '/operations-status', async (route) => {
    const turn = ++n;
    if (turn === 2) await old.wait;
    if (turn === 3) await returned.wait;
    await route
      .fulfill({ json: turn <= 2 ? answer([row(1), row(2)], 2) : answer([row(1)], 1) })
      .catch(() => {});
  });
  await page.goto(path(p) + 'records');
  await expect(title(page)).toHaveText(W.project(2));
  await page.clock.runFor(30_000);
  await expect.poll(() => n).toBe(2);
  await visibility(page, 'hidden');
  await visibility(page, 'visible');
  await expect.poll(() => n).toBe(3);
  await page.clock.runFor(61_000);
  expect(n).toBe(3);
  returned.release();
  await expect(title(page)).toHaveText(W.project(1));
  old.release();
  await expect.poll(() => n).toBe(4);
  await expect(title(other)).toHaveText(W.project(3));
  await expect(title(page)).toHaveText(W.project(1));
  await other.close();
});

test('W31 합격 폴더에 실제로 남은 사본의 이동이 시간 초과로 끝나도 다른 한 개만을 전체 수로 단정하지 않는다', async ({
  page,
}) => {
  const p = await project(page);
  const url = api(p) + '/inspections/' + id;
  const image = partImage(201, true);
  let done = false,
    reads = 0;
  const photo = () => ({
    id: 1,
    name: 'sample.png',
    verdict: done ? 'NG' : 'REVIEW',
    prediction: 'OK',
    confidence: 0.7,
    reason: 'low_confidence',
    decision: done ? 'NG' : null,
    decisionRevision: Number(done),
    reviewer: null,
    reviewedAt: null,
  });
  await page.route(url, (route) =>
    route.fulfill({
      json: {
        id,
        modelId: 'm',
        mode: 'inspection',
        classes: ['OK', 'NG'],
        state: 'completed',
        total: 1,
        processed: 1,
        counts: done ? { NG: 1 } : { REVIEW: 1 },
        reviewCount: done ? 0 : 1,
        createdAt: '2026-12-20T12:00:00Z',
        folder: null,
        uploadedCount: 1,
        policyRevision: 'x',
        policy: null,
      },
    }),
  );
  await page.route(url + '/photos?*', (route) =>
    route.fulfill({ json: { items: [photo()], total: 1, nextCursor: null } }),
  );
  await page.route(url + '/photos/1/image*', (route) =>
    route.fulfill({ body: image, contentType: 'image/png' }),
  );
  await page.route(url + '/photos/1/view', (route) => route.fulfill({ json: null }));
  await page.route(url + '/photos/1/decision', (route) => {
    done = true;
    return route.fulfill({ json: { ...photo(), passCopyWarning: COPY } });
  });

  let timeout = false;
  const other = { ...row(2), run: 'e'.repeat(32) };
  await page.route(api(p) + '/operations-status', (route) => {
    if (done) reads++;
    // 장부의 위치는 첫 시도의 시간 한도가 지나면 재검으로 돌아가지만 파일은 합격 폴더에 그대로 있다.
    const moved = { ...row(1), place: timeout ? '재검' : '합격' };
    return route.fulfill({ json: answer(done ? [moved, other] : [other], 1) });
  });
  await page.goto(path(p) + 'inspect/' + id);
  const item = page.locator('[data-inspection-row="1"]');
  await item.getByRole('button').first().click();
  await page
    .locator('.review')
    .getByRole('button', { name: '불합격으로 확정', exact: true })
    .click();
  await expect(page.getByText(COPY)).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(item).toContainText('불합격');

  const mark = item.getByText(W.mark);
  await expect(mark).toBeVisible();
  await visibility(page, 'hidden');
  await visibility(page, 'visible');
  await expect(page.getByText(W.unsettled)).toBeVisible();
  await expect(title(page)).toHaveText(W.project(null));
  const before = reads;
  timeout = true;
  await visibility(page, 'hidden');
  await visibility(page, 'visible');
  await expect.poll(() => reads).toBeGreaterThan(before);
  await page.waitForTimeout(450);
  await expect(mark).toBeVisible();
  const current = await title(page).innerText();
  test.fail(
    true,
    'W31 이동 확인에 실패한 사본이 합격 폴더에 남아 있는데도 사본 한 개로 표시합니다.',
  );
  expect(current).not.toBe(W.project(1));
});

test('W32 수가 확인되지 않았다는 틀 아래 운영 현황도 같은 수를 확정하지 않는다', async ({
  page,
}) => {
  const p = await project(page);
  await page.route(api(p) + '/operations-status', (route) => route.fulfill({ json: bad }));
  await page.goto('/p/' + p + '/operate');
  await expect(page.getByText(W.unsettled)).toBeVisible();
  await expect(title(page)).toHaveText(W.project(null));
  const collapsed = page
    .locator('.op-notice-toggle[aria-expanded=false]')
    .filter({ hasText: '현재 판정의 폴더로 옮기지 못한 사본' });
  if (await collapsed.count()) await collapsed.click();
  const group = page.getByRole('group', { name: /현재 판정의 폴더로 옮기지 못한 사본/ });
  await expect(group).toBeVisible();
  const text = await group.innerText();
  test.fail(true, 'W32 운영 현황의 별도 안내는 서로 맞지 않는 답의 수를 그대로 말합니다.');
  expect(text).not.toContain('사본 1개가 아직 합격 폴더에 있습니다.');
});
