import { partImage } from '../e2e-http/images';
import { randomBytes } from 'node:crypto';
import { expect, test, type Page } from '@playwright/test';
import { common, withdrawal as W } from '../src/messages';
import { overview } from '../src/messages.operation';
import { login, send } from './two-people';
import { COPY, NOTICE } from './withdrawn';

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

test('W22 복귀 직후 다른 화면을 열어도 복귀 조회의 답 한 번 안에 경고가 보인다', async ({
  page,
}) => {
  const p = await project(page);
  const old = gate(),
    back = gate(),
    next = gate(),
    answered = gate();
  let reads = 0;
  await page.clock.install();
  await page.route(api(p) + '/operations-status', async (route) => {
    const n = ++reads;
    await (n === 1 ? old : n === 2 ? back : next).wait;
    await route.fulfill({ json: n === 1 ? status : { ...status, correctionWarning: NOTICE } });
    if (n === 2) answered.release();
  });
  await page.goto(path(p) + 'records');
  await expect(page.getByText(W.waiting)).toBeVisible();
  await expect.poll(() => reads).toBe(1);
  await visibility(page, 'hidden');
  await page.clock.fastForward(1000);
  await visibility(page, 'visible');
  await expect.poll(() => reads).toBe(2);
  await page.clock.fastForward(2000);
  await page.evaluate(
    (to) => {
      history.pushState({}, '', to);
      dispatchEvent(new PopStateEvent('popstate'));
    },
    path(p) + 'model/package',
  );
  // 3에서 바꿈: 열린 조회는 둘까지라는 규칙을 따릅니다 (조정자, 2026-12-31).
  await expect.poll(() => reads).toBe(2);
  await page.clock.fastForward(6000);
  back.release();
  await answered.wait;
  await page.waitForTimeout(500);
  const onReturn = await page.getByText(NOTICE).isVisible();
  await page.clock.fastForward(2000);
  next.release();
  await expect(page.getByText(NOTICE)).toBeVisible();
  old.release();
  expect(onReturn).toBe(true);
});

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
  inPassFolder: true,
  warnsPhoto: true,
};
const image = partImage(201, true);

test('W23 합격 취소와 함께 온 게시 미확인 사본을 다른 검사의 합격 취소로 표시하지 않는다', async ({
  page,
}) => {
  const p = await project(page);
  const url = api(p) + '/inspections/' + id;
  const first = gate(),
    refresh = gate();
  let hold = false;
  await page.route(url, async (route) => {
    if (hold) await refresh.wait;
    return route.fulfill({ json: run });
  });
  await page.route(url + '/photos?*', async (route) => {
    if (hold) await refresh.wait;
    return route.fulfill({ json: { items: rows, total: 2, nextCursor: null } });
  });
  await page.route(url + '/photos/*/image*', (route) =>
    route.fulfill({ body: image, contentType: 'image/png' }),
  );
  await page.route(api(p) + '/operations-status', async (route) => {
    await first.wait;
    // 게시 도중 멈춘 계획은 대기 중이지만 합격 취소가 아니다.
    const planned = { ...issue, run: id, target: null, inPassFolder: false, warnsPhoto: false };
    await route.fulfill({
      json: {
        ...status,
        passCopyWarning: COPY,
        passCopyIssues: {
          missing: 0,
          waiting: 2,
          inPassFolder: 1,
          warnsPhoto: 1,
          items: [issue, planned],
          next: null,
        },
      },
    });
  });
  await page.goto(path(p) + 'inspect/' + id);
  const photo = page.locator('[data-inspection-row="1"]');
  await expect(photo).toBeVisible();
  await expect(page.locator('[data-withdrawal-here]')).toHaveCount(0);
  hold = true;
  first.release();
  await expect(page.getByText(W.project(1))).toBeVisible();
  await expect(page.getByText(COPY)).toHaveCount(1);
  const here = await page.locator('[data-withdrawal-here]').allTextContents();
  const marked = await photo.getByText(W.mark).count();
  hold = false;
  refresh.release();
  expect({ here, marked }).toEqual({ here: [], marked: 0 });
});

test('검사 목록에서 운영 현황을 읽지 못하면 새 사진과 합격 취소를 한 번에 안내하고 다시 읽는다', async ({
  page,
}) => {
  const p = await project(page);
  const live = {
    ...run,
    state: 'running',
    watch: { folder: 'input', publication: 'atomic', copyTo: null },
    queueLength: 0,
  };
  let failed = true;
  await page.route(api(p) + '/inspections?*', (route) =>
    route.fulfill({ json: { items: [live], unreadable: [], nextCursor: null } }),
  );
  await page.route(api(p) + '/operations-status', (route) =>
    failed
      ? route.abort('failed')
      : route.fulfill({ json: { ...status, correctionWarning: NOTICE } }),
  );
  await page.goto(path(p) + 'inspect');
  const said = page.getByText(W.readFailed);
  const retry = page.getByRole('button', { name: common.retry, exact: true });
  await expect(page.locator('.table-scroll').getByText(W.readFailed)).toBeVisible();
  await expect(said).toHaveCount(1);
  await expect(retry).toHaveCount(1);
  failed = false;
  await retry.click();
  await expect(page.getByText(NOTICE)).toBeVisible();
  await expect(said).toHaveCount(0);
  await expect(retry).toHaveCount(0);
});

test('W25 한 답에 사본 경고가 두 사진에 있으면 프로젝트 전체를 사본 한 개로 단정하지 않는다', async ({
  page,
}) => {
  const p = await project(page);
  const url = api(p) + '/inspections/' + id;
  const inspect = gate();
  let newer = false;
  await page.route(api(p) + '/operations-status', (route) => {
    const items = newer
      ? [issue, ...rows.map((r) => ({ ...issue, run: id, photoId: r.id }))]
      : [issue];
    return route.fulfill({
      json: {
        ...status,
        passCopyWarning: COPY,
        passCopyIssues: {
          missing: 0,
          waiting: items.length,
          inPassFolder: items.length,
          warnsPhoto: items.length,
          items,
          next: null,
        },
      },
    });
  });
  await page.route(url, async (route) => {
    await inspect.wait;
    return route.fulfill({ json: { ...run, counts: { NG: 2 }, passCopyWarning: COPY } });
  });
  await page.route(url + '/photos?*', (route) =>
    route.fulfill({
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
    }),
  );
  await page.route(url + '/photos/*/image*', (route) =>
    route.fulfill({ body: image, contentType: 'image/png' }),
  );
  await page.goto(path(p) + 'inspect/' + id);
  await expect(page.getByText(W.project(1))).toBeVisible();
  newer = true;
  inspect.release();
  await expect(page.locator('[data-inspection-row]').getByText(W.mark)).toHaveCount(2);
  await expect(page.getByText(COPY)).toHaveCount(1);
  const title = await page.locator('.project-warnings [role="alert"] b').innerText();
  await visibility(page, 'hidden');
  await visibility(page, 'visible');
  await expect(page.getByText(W.project(3))).toBeVisible();
  expect(title).not.toBe(W.project(1));
});

test('운영 현황의 실패는 틀이 아닌 운영 알림에 한 번만 보이고 이전 경고는 남는다', async ({
  page,
}) => {
  const p = await project(page);
  let failed = false;
  await page.route(api(p) + '/operations-status', (route) =>
    failed
      ? route.abort('failed')
      : route.fulfill({ json: { ...status, correctionWarning: NOTICE } }),
  );
  await page.goto(path(p));
  await expect(page.getByText(NOTICE)).toBeVisible();
  failed = true;
  await visibility(page, 'hidden');
  await visibility(page, 'visible');
  await expect(page.getByText(overview.statusFailed)).toBeVisible();
  await expect(page.getByText(W.readFailed)).toHaveCount(0);
  await expect(page.getByText(NOTICE)).toHaveCount(1);
  const retry = page.getByRole('button', { name: overview.reloadStatus, exact: true });
  await expect(retry).toHaveCount(1);
  failed = false;
  await retry.click();
  await expect(page.getByText(overview.statusFailed)).toHaveCount(0);
  await expect(page.getByText(NOTICE)).toHaveCount(1);
});

test('W22 화면을 옮기지 않아도 61초 걸리는 조회 한 번과 30초 안에 경고가 보인다', async ({
  page,
}) => {
  const p = await project(page);
  const old = gate(),
    second = gate(),
    later = gate(),
    answered = gate();
  let reads = 0;
  await page.clock.install();
  await page.route(api(p) + '/operations-status', async (route) => {
    const n = ++reads;
    await (n === 1 ? old : n === 2 ? second : later).wait;
    await route.fulfill({ json: n === 1 ? status : { ...status, passCopyWarning: COPY } });
    if (n === 2) answered.release();
  });
  await page.goto(path(p) + 'records');
  await expect(page.getByText(W.waiting)).toBeVisible();
  await expect.poll(() => reads).toBe(1);
  // 첫 조회 직후 경고가 생기고 두 번째 조회부터 경고가 있다.
  await page.clock.fastForward(30000);
  await expect.poll(() => reads).toBe(2);
  await page.clock.fastForward(30000);
  // 3에서 바꿈: 열린 조회는 둘까지라는 규칙을 따릅니다 (조정자, 2026-12-31).
  await expect.poll(() => reads).toBe(2);
  await page.clock.fastForward(1000);
  old.release();
  await expect(page.getByText(W.waiting)).toHaveCount(0);
  await page.clock.fastForward(30000);
  // 4에서 바꿈: 열린 조회는 둘까지라는 규칙을 따릅니다 (조정자, 2026-12-31).
  await expect.poll(() => reads).toBe(3);
  second.release();
  await answered.wait;
  await page.waitForTimeout(500);
  const early = await page.getByText(COPY).isVisible();
  later.release();
  await expect(page.getByText(COPY)).toHaveCount(1);
  expect(early).toBe(true);
});

test('WP21 현황 조회가 실패해도 검사 목록이 알린 경고는 틀과 그 검사 행에만 보인다', async ({
  page,
}) => {
  const p = await project(page);
  await page.route(api(p) + '/inspections?*', (route) =>
    route.fulfill({
      json: {
        items: [
          { ...run, passCopyWarning: COPY },
          { ...run, id: 'a'.repeat(32) },
        ],
        unreadable: [],
        nextCursor: null,
      },
    }),
  );
  await page.route(api(p) + '/operations-status', (route) => route.abort('failed'));
  await page.goto(path(p) + 'inspect');
  await expect(page.getByText(W.readFailed)).toBeVisible();
  await expect(page.locator('.project-warnings')).toContainText(COPY);
  const table = page.locator('.inspector-runs');
  await expect(table.getByText(W.mark)).toHaveCount(1);
  await expect(
    table.locator('tr').filter({ has: page.locator('a[href$="/' + id + '"]') }),
  ).toContainText(W.mark);
});

test('WP24 같은 검사 목록과 현황의 답 열 번에 틀의 문장과 높이가 그대로다', async ({ page }) => {
  await page.clock.install();
  const p = await project(page);
  const urgent = '사본을 직접 꺼내십시오.';
  const other = 'a'.repeat(32);
  const answer = {
    ...status,
    passCopyWarning: urgent,
    passCopyIssues: {
      missing: 0,
      waiting: 2,
      warnsPhoto: 2,
      inPassFolder: 2,
      next: null,
      items: [id, other].map((run, i) => ({
        run,
        photoId: i + 1,
        state: 'waiting',
        inPassFolder: true,
        warnsPhoto: true,
        target: '불합격',
      })),
    },
  };
  const list = {
    items: [
      { ...run, passCopyWarning: COPY },
      { ...run, id: other, passCopyWarning: urgent },
    ],
    unreadable: [],
    nextCursor: null,
  };
  const requests = { list: 0, status: 0 };
  let next = gate();
  await page.route(api(p) + '/inspections?*', async (route) => {
    await route.fulfill({ json: list });
    requests.list++;
  });
  await page.route(api(p) + '/operations-status', async (route) => {
    await next.wait;
    await route.fulfill({ json: answer });
    requests.status++;
  });
  await page.goto(path(p) + 'inspect');
  const frame = page.locator('.project-warnings');
  await expect(frame).toContainText(urgent);
  next.release();
  await expect.poll(() => requests.status).toBe(1);
  await expect(frame.locator('b')).toContainText('2');
  const measure = async () => {
    await page.clock.runFor(100);
    return frame.evaluate((element) => ({
      sentences: [...element.querySelectorAll('.warn p')].map((p) => p.textContent),
      height: element.getBoundingClientRect().height,
    }));
  };
  const initial = await measure();
  expect(initial.sentences).toContain(urgent);
  const seen = [];
  for (let i = 2; i <= 6; i++) {
    next = gate();
    await page.clock.fastForward(31_000);
    await expect.poll(() => requests.list).toBe(i);
    seen.push(await measure());
    next.release();
    await expect.poll(() => requests.status).toBe(i);
    seen.push(await measure());
  }
  console.log(
    'WP24 열 번의 문장 수와 높이',
    JSON.stringify(seen.map((x) => [x.sentences.length, x.height])),
  );
  expect(seen).toEqual(Array(10).fill(initial));
});
