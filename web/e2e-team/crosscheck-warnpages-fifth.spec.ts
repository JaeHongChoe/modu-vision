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
const run = {
  id,
  modelId: 'm',
  mode: 'inspection',
  classes: ['OK', 'NG'],
  state: 'completed',
  total: 2,
  processed: 2,
  counts: { OK: 2 },
  reviewCount: 0,
  createdAt: '2026-12-20T12:00:00Z',
  folder: null,
  uploadedCount: 2,
  policyRevision: 'x',
  policy: null,
};
const rows = [1, 2].map((n) => ({
  id: n,
  name: 'sample-' + n + '.png',
  verdict: 'OK',
  prediction: 'OK',
  confidence: 0.96,
  reason: null,
  decision: null,
  decisionRevision: 0,
  reviewer: null,
  reviewedAt: null,
}));
const issue = {
  name: 'sample-1.png',
  folder: 'input',
  at: run.createdAt,
  run: 'e'.repeat(32),
  photoId: 1,
  place: '합격',
  target: '재검',
  state: 'waiting',
  folderChanged: false,
};
const image = partImage(201, true);

const copies = rows.map((row) => ({ ...issue, run: id, photoId: row.id }));
const summary = (items: typeof copies, count = items.length) => ({
  ...status,
  passCopyWarning: COPY,
  passCopyIssues: { waiting: items.length, missing: 0, inPassFolder: count, items, next: null },
});
const table = async (page: Page, p: string, hold = () => Promise.resolve()) => {
  const url = api(p) + '/inspections/' + id;
  await page.route(url, (route) =>
    route.fulfill({ json: { ...run, counts: { NG: 2 }, passCopyWarning: COPY } }),
  );
  await page.route(url + '/photos?*', async (route) => {
    await hold();
    return route.fulfill({
      json: {
        items: rows.map((r) => ({
          ...r,
          verdict: 'NG',
          decision: 'NG',
          decisionRevision: 1,
          passCopyWarning: COPY,
        })),
        total: 2,
        nextCursor: null,
      },
    });
  });
  await page.route(url + '/photos/*/image*', (route) =>
    route.fulfill({ body: image, contentType: 'image/png' }),
  );
};
const move = (page: Page, to: string) =>
  page.evaluate((next) => {
    history.pushState({}, '', next);
    dispatchEvent(new PopStateEvent('popstate'));
  }, to);

test('W26 먼저 물은 프로젝트 답이 늦게 오면 그사이 다시 확인된 두 사진을 한 개로 줄여 말하지 않는다', async ({
  page,
}) => {
  const p = await project(page);
  const second = gate(),
    later = gate();
  let n = 0;
  await table(page, p);
  await page.route(api(p) + '/operations-status', async (route) => {
    const at = ++n;
    if (at === 2) await second.wait;
    if (at > 2) await later.wait;
    await route.fulfill({ json: summary(at === 2 ? copies.slice(0, 1) : copies) });
  });
  await page.goto(path(p) + 'records');
  await expect(page.getByText(W.project(2))).toBeVisible();
  // 한 사본이 옮겨진 때의 답을 붙든다. 그 뒤 두 번째 사진에 다시 취소 사본이 남는다.
  await move(page, path(p) + 'inspect/' + id);
  await expect.poll(() => n).toBe(2);
  const marks = page.locator('[data-inspection-row]').getByText(W.mark);
  await expect(marks).toHaveCount(2);
  const reply = page.waitForResponse((r) => r.url().endsWith('/operations-status'));
  second.release();
  await (await reply).finished();
  await page.waitForTimeout(450);
  await expect(marks).toHaveCount(2);
  const title = await page.locator('.project-warnings b').innerText();
  later.release();
  await visibility(page, 'hidden');
  await visibility(page, 'visible');
  await expect(page.getByText(W.project(2))).toBeVisible();
  test.fail(true, 'W26 다시 확인된 사진의 첫 경고 시각만 비교해 지난 수를 보여 줍니다.');
  expect(title).not.toBe(W.project(1));
});

test('W27 한 답에서 합격 폴더의 두 행을 한 개라고 하면 그 합계를 표시하지 않는다', async ({
  page,
}) => {
  const p = await project(page);
  await page.route(api(p) + '/operations-status', (route) =>
    route.fulfill({ json: summary(copies, 1) }),
  );
  await page.goto(path(p) + 'records');
  await expect(page.getByText(COPY)).toBeVisible();
  const title = await page.locator('.project-warnings b').innerText();
  test.fail(true, 'W27 합계와 행이 맞지 않는데도 더 작은 합계를 그대로 보여 줍니다.');
  expect(title).not.toBe(W.project(1));
});

test('한 번에 두 사진의 새 경고가 오면 사본 수 확인 중을 보이고 다음 답의 합계로 바꾼다', async ({
  page,
}) => {
  const p = await project(page);
  const recount = gate();
  let n = 0;
  await table(page, p);
  await page.route(api(p) + '/operations-status', async (route) => {
    const at = ++n;
    if (at > 1) await recount.wait;
    await route.fulfill({ json: summary(at === 1 ? [issue] : [issue, ...copies]) });
  });
  await page.goto(path(p) + 'records');
  await expect(page.getByText(W.project(1))).toBeVisible();
  await move(page, path(p) + 'inspect/' + id);
  await expect(page.locator('[data-inspection-row]').getByText(W.mark)).toHaveCount(2);
  const title = page.locator('.project-warnings b');
  await expect(title).toHaveText(W.project(null));
  const capture = process.env.MV_FIFTH_SHOTS;
  for (const colorScheme of ['light', 'dark'] as const) {
    for (const [width, height] of [
      [1366, 768],
      [1920, 1080],
    ] as const) {
      await page.emulateMedia({ colorScheme });
      await page.setViewportSize({ width, height });
      await page.waitForTimeout(350);
      await expect(title).toBeInViewport({ ratio: 1 });
      await expect(title).toHaveText(W.project(null));
      if (capture)
        await page.screenshot({ path: capture + '/warning-' + width + '-' + colorScheme + '.png' });
    }
  }
  recount.release();
  await expect(title).toHaveText(W.project(3));
});

test('W28 다른 사진에 취소가 남아도 새 합격의 게시 여부만 모르는 사진의 이전 취소 표시는 거둔다', async ({
  page,
}) => {
  const p = await project(page);
  let changed = false;
  const hold = gate();
  await table(page, p, () => (changed ? hold.wait : Promise.resolve()));
  const unclear = {
    run: id,
    photoId: 2,
    publication: 'later',
    name: 'sample-2.png',
    folder: 'input',
    at: run.createdAt,
    state: 'unclear',
  };
  await page.route(api(p) + '/operations-status', (route) =>
    route.fulfill({
      json: changed
        ? {
            ...status,
            passCopyWarning: COPY,
            passCopyIssues: {
              waiting: 1,
              missing: 0,
              unclear: 1,
              inPassFolder: 1,
              next: null,
              items: [unclear, copies[0]],
            },
          }
        : summary(copies),
    }),
  );
  await page.goto(path(p) + 'inspect/' + id);
  await expect(page.getByText(W.project(2))).toBeVisible();
  const mark = (n: number) => page.locator('[data-inspection-row="' + n + '"]').getByText(W.mark);
  await expect(mark(2)).toBeVisible();
  changed = true;
  await visibility(page, 'hidden');
  await visibility(page, 'visible');
  await expect(page.getByText(W.project(1))).toBeVisible();
  await expect(mark(1)).toBeVisible();
  const marked = await mark(2).count();
  hold.release();
  test.fail(
    true,
    'W28 게시 여부가 불명인 새 합격과 다른 사진의 취소가 함께 있으면 이전 취소 표시가 남습니다.',
  );
  expect(marked).toBe(0);
});
