import { partImage } from '../e2e-http/images';
import { randomBytes } from 'node:crypto';
import { expect, test, type Page } from '@playwright/test';
import { createFakeSetup } from '../src/api/fake/setup';
import { inspection, withdrawal as W } from '../src/messages';
import { upgradeComparison as M } from '../src/messages.adminSetup';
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

test('운영 모델 내보내기에서 첫 답과 두 탭의 경고를 나누고 3분간 실패해도 경고를 유지한다', async ({
  page,
}) => {
  const p = await project(page),
    q = await project(page);
  const other = await page.context().newPage();
  const first = gate();
  let reads = 0;
  await page.clock.install();
  await page.route(api(p) + '/operations-status', async (route) => {
    reads++;
    await first.wait;
    if (reads > 1 && reads <= 7) return route.abort('failed');
    await route.fulfill({ json: reads === 1 ? { ...status, passCopyWarning: COPY } : status });
  });
  await other.route(api(q) + '/operations-status', (route) =>
    route.fulfill({ json: { ...status, correctionWarning: NOTICE } }),
  );
  await page.goto(path(p) + 'model/package');
  await expect(page.getByText(W.waiting)).toHaveCount(1);
  await expect(page.locator('[data-withdrawal]')).toHaveCount(0);
  first.release();
  await expect(page.getByText(COPY)).toBeVisible();
  await other.goto(path(q) + 'records');
  await expect(other.getByText(NOTICE)).toBeVisible();
  await expect(other.getByText(COPY)).toHaveCount(0);
  await expect(page.getByText(NOTICE)).toHaveCount(0);
  for (let n = 2; n <= 7; n++) {
    await page.clock.fastForward(30000);
    await expect.poll(() => reads).toBe(n);
    await expect(page.getByText(W.readFailed)).toBeVisible();
    await expect(page.getByText(COPY)).toHaveCount(1);
  }
  await page.clock.fastForward(30000);
  await expect(page.locator('[data-withdrawal]')).toHaveCount(0);
  await expect(other.getByText(NOTICE)).toHaveCount(1);
  await other.close();
});

test('관리 기록에서 주소에 프로젝트가 없으면 자동 선택한 프로젝트의 경고만 한 번 읽는다', async ({
  page,
}) => {
  const p = await project(page);
  const ids: string[] = [];
  await page.route('**/api/v2/projects/*/operations-status', (route) => {
    ids.push(route.request().url().split('/').at(-2)!);
    return route.fulfill({ json: { ...status, passCopyWarning: COPY } });
  });
  for (const tail of ['', '?project=' + p]) {
    ids.length = 0;
    await page.goto('/admin/decisions' + tail);
    await expect(page.getByText(COPY)).toHaveCount(1);
    expect(ids).toEqual([new URL(page.url()).searchParams.get('project')]);
  }
});

test('운영 현황의 15초 조회와 틀은 한 번만 경고하고 복귀 뒤 늦은 빈 답도 경고를 지우지 않는다', async ({
  page,
}) => {
  const p = await project(page);
  await page.clock.install();
  const slow = gate();
  let reads = 0;
  await page.route(api(p) + '/operations-status', async (route) => {
    const at = ++reads;
    if (at === 2) await slow.wait;
    await route.fulfill({ json: at >= 3 ? { ...status, passCopyWarning: COPY } : status });
  });
  await page.goto(path(p));
  await expect.poll(() => reads).toBe(1);
  await expect(page.locator('.withdrawal-wait')).toHaveCount(0);
  await page.clock.fastForward(15000);
  await expect.poll(() => reads).toBe(2);
  await visibility(page, 'hidden');
  await visibility(page, 'visible');
  await expect(page.getByText(COPY)).toHaveCount(1);
  slow.release();
  await page.clock.fastForward(15000);
  await expect.poll(() => reads).toBe(4);
  await expect(page.getByText(COPY)).toHaveCount(1);
});

test('W18 같은 프로젝트의 다른 화면을 열 때 진행 중인 옛 답과 별개로 다시 읽는다', async ({
  page,
}) => {
  const p = await project(page);
  const slow = gate();
  let reads = 0;
  await page.route(api(p) + '/operations-status', async (route) => {
    const at = ++reads;
    if (at === 1) await slow.wait;
    await route.fulfill({ json: at === 1 ? status : { ...status, passCopyWarning: COPY } });
  });
  await page.goto(path(p) + 'records');
  await expect(page.getByText(W.waiting)).toBeVisible();
  await page.evaluate(
    (to) => {
      history.pushState({}, '', to);
      dispatchEvent(new PopStateEvent('popstate'));
    },
    path(p) + 'model/package',
  );
  await expect(page).toHaveURL(/model\/package/);
  slow.release();
  await expect(page.getByText(W.waiting)).toHaveCount(0);
  await page.waitForTimeout(500);
  test.fail(true, 'W18 화면 전환 때 먼저 보낸 운영 현황 조회와 합쳐진다');
  expect(reads).toBeGreaterThan(1);
});

async function inspected(page: Page, total: number, live = false) {
  const p = await project(page);
  const id = 'c'.repeat(32);
  const url = api(p) + '/inspections/' + id;
  const state = {
    version: 1,
    pending: [1, total],
    warned: [1, total],
    counts: 0,
    lists: 0,
    reads: 0,
    details: 0,
    partial: false,
    hold: Promise.resolve(),
  };
  await page.clock.install();
  await page.route(api(p) + '/operations-status', (route) => {
    state.reads++;
    return route.fulfill({ json: { ...status, correctionWarning: NOTICE } });
  });
  await page.route(url, (route) => {
    state.details++;
    return route.fulfill({
      json: {
        id,
        modelId: 'm',
        mode: 'inspection',
        classes: ['OK', 'NG'],
        state: live ? 'running' : 'completed',
        ...(live && {
          watch: {
            folder: 'input',
            publication: 'settled',
            quietSeconds: 1,
            maxAttempts: 3,
            temporaryPattern: '',
            copyTo: null,
          },
        }),
        total,
        processed: total,
        counts: { REVIEW: total },
        reviewCount: total,
        createdAt: '2026-12-20T12:00:00Z',
        folder: null,
        uploadedCount: total,
        policyRevision: 'x',
        policy: null,
        correctionWarning: NOTICE,
        secondCheckVersion: state.version,
        secondChecks: { pending: state.pending.length, agreed: 0, disagreed: 0, unmatched: 0 },
      },
    });
  });
  await page.route(url + '/photos?*', async (route) => {
    const query = new URL(route.request().url()).searchParams;
    const limit = Number(query.get('limit') ?? 100),
      after = Number(query.get('after') ?? 0);
    if (query.has('awaitingSecond')) state.lists++;
    const n = Math.min(total - after, limit === 500 && state.partial ? 100 : limit);
    const items = Array.from({ length: n }, (_, i) => {
      const no = after + i + 1;
      return {
        id: no,
        name: 'sample-' + no + '.png',
        verdict: 'REVIEW',
        prediction: 'OK',
        confidence: 0.7,
        reason: 'low_confidence',
        decision: state.pending.includes(no) ? 'OK' : null,
        decisionRevision: 0,
        reviewer: null,
        reviewedAt: null,
        secondCheck: state.pending.includes(no) ? 'pending' : null,
        correctionWarning: state.warned.includes(no) ? NOTICE : null,
      };
    });
    if (limit === 500) {
      state.counts++;
      await state.hold;
    }
    await route.fulfill({
      json: { items, total, nextCursor: after + n < total ? after + n : null },
    });
  });
  const summary = page.locator('summary').filter({ hasText: inspection.secondCheckList });
  return { state, summary, open: () => page.goto(path(p) + 'inspect/' + id) };
}

test('500장은 한 번만 세고 버전이 바뀐 뒤에 도착한 이전 목록은 쓰지 않는다', async ({ page }) => {
  const { state, summary, open } = await inspected(page, 500);
  const slow = gate();
  state.hold = slow.wait;
  await open();
  await expect(summary).toContainText(W.amongCounting);
  await expect(summary).not.toContainText(/\d+장/);
  expect(state.counts).toBe(1);
  state.version++;
  state.pending = [1];
  state.hold = Promise.resolve();
  await page.clock.fastForward(10000);
  await expect(summary).toContainText(W.among(1));
  slow.release();
  await page.clock.fastForward(30000);
  await expect(summary).toContainText(W.among(1));
  expect([state.counts, state.lists]).toEqual([2, 0]);
});

for (const total of [500, 501]) {
  test(
    total + '장 중 대기에 없는 경고만 알고 전체 목록이 없으면 검사 표시만 남는다',
    async ({ page }) => {
      const { state, summary, open } = await inspected(page, total);
      state.pending = [total];
      state.warned = [1];
      state.partial = true;
      await open();
      await expect(summary).toContainText('이 검사에 합격 취소 미완료 사진 있음');
      await expect(summary).not.toContainText(/미완료\s*\d+장/);
      await page.clock.fastForward(30000);
      expect([state.counts, state.lists]).toEqual([total === 500 ? 1 : 0, 0]);
    },
  );
}

test('실시간 검사도 15초에 틀과 같은 답을 한 번만 읽고 한 줄만 보인다', async ({ page }) => {
  const { open, state } = await inspected(page, 501, true);
  await open();
  await expect(page.getByText(NOTICE)).toHaveCount(1);
  await expect(page.locator('.watch-panel')).toBeVisible();
  const before = state.reads;
  await page.clock.fastForward(15000);
  await expect.poll(() => state.reads).toBe(before + 1);
  await expect(page.getByText(NOTICE)).toHaveCount(1);
});

test('W14 확인 통보 하나가 끝나면 다른 통보가 남아도 접힌 제목에 지난 합계를 단정하지 않는다', async ({
  page,
}) => {
  const { state, summary, open } = await inspected(page, 500);
  await open();
  await expect(summary).toContainText(W.among(2));
  state.warned = [1];
  const before = state.details;
  await page.clock.fastForward(30000);
  await expect.poll(() => state.details).toBeGreaterThan(before);
  await expect.poll(() => state.reads).toBeGreaterThan(1);
  await expect(page.getByText(NOTICE)).toHaveCount(1);
  await page.waitForTimeout(400);
  const text = await summary.innerText();
  test.fail(true, 'W14 같은 검사에 다른 통보가 남아 있으면 예전 대기 사진 수가 그대로 있다');
  expect(text).not.toContain(W.among(2));
});

async function forms(page: Page) {
  const setup = createFakeSetup({
    speedUp: 1000,
    noPretrained: false,
    diskFull: false,
    team: true,
    upgradeBlocked: true,
    operating: () => [{ projectId: 'p', projectName: '검사', modelId: 'm' }],
  });
  const data = await setup.getUpgradeComparisons();
  const newest = data.reports[0]!;
  const older = { ...structuredClone(newest), id: '20261219T010000000000Z-4f1c2ab09d3e' };
  const next = {
    ...structuredClone(newest),
    id: '20261221T010000000000Z-4f1c2ab09d3e',
    notices: ['교체된 대조 결과입니다.'],
  };
  data.reports.push(older);
  const url = '**/api/v2/server/upgrade-comparisons';
  const sends: string[] = [];
  const post = gate(),
    read = gate();
  let reads = 0;
  await page.route(url, async (route) => {
    if (++reads > 1) await read.wait;
    await route.fulfill({ json: data });
  });
  await page.route(url + '/*/approval', async (route) => {
    sends.push(route.request().url().split('/').at(-2)!);
    await post.wait;
    const message = data.reports.some((r) => r.approval)
      ? '이미 승인한 보고서입니다.'
      : '해당 보고서가 없습니다. 보고서 번호를 확인하십시오.';
    await route.fulfill({
      status: 409,
      json: { code: 'upgrade_comparison_not_approvable', message },
    });
  });
  await page.goto('/admin/upgrade');
  const card = page.getByRole('region', { name: M.title });
  const fold = card.locator('details').filter({ hasText: M.newerReport });
  await fold.locator('summary').first().click();
  await fold.getByRole('button', { name: M.approve }).click();
  await card.getByRole('button', { name: M.approve }).click();
  const a = card.locator('form:not(details form)'),
    b = fold.locator('form');
  const reason = '이전 보고서의 근거를 확인했습니다.';
  await a.getByLabel(M.reason).fill('최신 보고서의 근거를 확인했습니다.');
  await a.getByLabel(M.password).fill('시험 갑');
  await b.getByLabel(M.reason).fill(reason);
  await b.getByLabel(M.password).fill('시험 을');
  const submit = (which: typeof a) => which.locator('button[type="submit"]');
  const deny = async (previous = false) => {
    const target = previous ? b : a,
      other = previous ? a : b;
    await submit(target).click();
    await expect(other.getByText(M.otherSending)).toBeVisible();
    await expect(submit(other)).toBeDisabled();
    await other.getByLabel(M.password).press('Enter');
    post.release();
    await expect(card.getByText(M.rereading)).toHaveCount(2);
    await expect(submit(other)).toBeDisabled();
    await other.getByLabel(M.password).press('Enter');
    expect(sends).toEqual([previous ? older.id : newest.id]);
    read.release();
    await expect(card.getByText(M.rereading)).toHaveCount(0);
  };
  const external = { at: newest.at, by: '다른 관리자', reason: '별도의 승인 근거를 적었습니다.' };
  return {
    data,
    newest,
    older,
    next,
    external,
    deny,
    card,
    a,
    b,
    reason,
    changed: card.locator('.report-changed'),
  };
}

test('두 칸 중 최신 칸의 거절 뒤 교체된 보고서 앞에 한 번만 알리고 이전 칸의 사유는 유지한다', async ({
  page,
}) => {
  const { data, next, deny, card, a, b, reason, changed } = await forms(page);
  data.reports.unshift(next);
  await deny();
  await expect(changed).toHaveCount(1);
  await expect(changed).toBeFocused();
  await expect(changed).toContainText(M.sentApproval.notRecorded);
  await expect(a.getByLabel(M.reason)).toHaveValue('');
  await expect(b.getByLabel(M.reason)).toHaveValue(reason);
  await expect(card.getByText('교체된 대조 결과입니다.')).toBeVisible();
  await b.getByLabel(M.reason).fill('이전 보고서의 근거를 보완했습니다.');
  await expect(changed).toHaveCount(1);
});

test('W15 거절된 승인을 다른 사람이 기록한 승인과 구별한다', async ({ page }) => {
  const { data, next, newest, external, deny, changed, card } = await forms(page);
  Object.assign(newest, { approval: external });
  data.reports.unshift(next);
  await deny();
  await expect(changed).toHaveCount(1);
  await expect(card).toContainText(external.reason);
  const text = await changed.innerText();
  test.fail(true, 'W15 다른 관리자가 승인한 앞 보고서에 내 승인이 기록됐다고 한다');
  expect(text).not.toContain(M.sentApproval.recorded);
});

test('W16 이전 보고서를 다른 사람이 먼저 승인해도 내 요청이 거절되었다는 안내가 남는다', async ({
  page,
}) => {
  const { older, external, deny, card, b, changed } = await forms(page);
  Object.assign(older, { approval: external });
  await deny(true);
  await expect(b).toHaveCount(0);
  await expect(card).toContainText(external.reason);
  await expect(changed).toHaveCount(0);
  const text = await card.innerText();
  test.fail(true, 'W16 이전 칸이 사라지며 본인의 승인 거절도 사라진다');
  expect(text).toMatch(
    /이미 승인한 보고서입니다|승인하지 못했습니다|보낸 승인은 기록되지 않았습니다/,
  );
});

test('W17 거절 뒤 모든 보고서를 읽지 못하면 보낸 승인의 결과를 잃지 않는다', async ({ page }) => {
  const { data, deny, card } = await forms(page);
  data.reports = [];
  data.unreadable = 2;
  await deny();
  await expect(card.getByText(M.unreadable(2))).toBeVisible();
  await expect(card.locator('form')).toHaveCount(0);
  const text = await card.innerText();
  test.fail(true, 'W17 빈 보고서 목록이 오면 거절된 승인에 대한 안내가 없다');
  expect(text).toMatch(/해당 보고서가 없습니다|승인하지 못했습니다|방금 보낸 승인/);
});

test('W19 보이는 탭에서 경고가 생기기 전의 느린 답 뒤에도 30초와 새 답 한 번 안에 경고가 온다', async ({
  page,
}) => {
  const p = await project(page);
  const old = gate();
  let reads = 0;
  await page.clock.install();
  await page.route(api(p) + '/operations-status', async (route) => {
    const at = ++reads;
    if (at === 1) await old.wait;
    await route.fulfill({ json: at === 1 ? status : { ...status, passCopyWarning: COPY } });
  });
  await page.goto(path(p) + 'records');
  await expect(page.getByText(W.waiting)).toBeVisible();
  await page.clock.fastForward(9000);
  old.release();
  await expect(page.getByText(W.waiting)).toHaveCount(0);
  await page.clock.fastForward(23000);
  await page.waitForTimeout(500);
  const early = await page.getByText(COPY).isVisible();
  await page.clock.fastForward(8000);
  await expect(page.getByText(COPY)).toHaveCount(1);
  test.fail(true, 'W19 경고 전의 조회가 끝난 때부터 다시 30초를 기다린다');
  expect(early).toBe(true);
});

test('경고 전용 조회는 27초 동안 없고 30초에 한 번, 60초에 한 번 더 온다', async ({ page }) => {
  const p = await project(page);
  let reads = 0;
  await page.clock.install();
  await page.route(api(p) + '/operations-status', (route) => {
    reads++;
    return route.fulfill({ json: reads === 2 ? { ...status, passCopyWarning: COPY } : status });
  });
  await page.goto(path(p) + 'records');
  await expect.poll(() => reads).toBe(1);
  await expect(page.getByText(W.waiting)).toHaveCount(0);
  await page.clock.fastForward(27000);
  await page.waitForTimeout(250);
  expect(reads).toBe(1);
  await page.clock.fastForward(3000);
  await expect(page.getByText(COPY)).toHaveCount(1);
  expect(reads).toBe(2);
  await page.clock.fastForward(30000);
  await expect(page.getByText(COPY)).toHaveCount(0);
  expect(reads).toBe(3);
});

test('W20 최신 보고서가 그대로인데 목록에서 빠진 이전 보고서 때문에 새 보고서를 읽으라고 하지 않는다', async ({
  page,
}) => {
  const { data, newest, deny, a, changed } = await forms(page);
  data.reports = [newest];
  data.unreadable = 1;
  await deny(true);
  await expect(a.getByLabel(M.reason)).toHaveValue('최신 보고서의 근거를 확인했습니다.');
  const text = await changed.allTextContents();
  test.fail(true, 'W20 이전 보고서만 읽을 수 없을 때도 최신 보고서 앞에 교체 안내가 붙는다');
  expect(text.join(' ')).not.toContain(M.readChanged);
});

test('W21 다른 검사에만 사본이 남았다는 전체 답 뒤에는 이 검사 안에 남았다고 하지 않는다', async ({
  page,
}) => {
  const p = await project(page);
  const id = 'd'.repeat(32);
  const url = api(p) + '/inspections/' + id;
  const image = partImage(201, true);
  let done = false,
    reads = 0;
  const row = () => ({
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
    route.fulfill({ json: { items: [row()], total: 1, nextCursor: null } }),
  );
  await page.route(url + '/photos/1/image*', (route) =>
    route.fulfill({ body: image, contentType: 'image/png' }),
  );
  await page.route(url + '/photos/1/view', (route) => route.fulfill({ json: null }));
  await page.route(url + '/photos/1/decision', (route) => {
    done = true;
    return route.fulfill({ json: { ...row(), passCopyWarning: COPY } });
  });
  await page.route(api(p) + '/operations-status', (route) => {
    if (done) reads++;
    return route.fulfill({
      json: done
        ? {
            ...status,
            passCopyWarning: COPY,
            passCopyIssues: {
              missing: 0,
              waiting: 1,
              inPassFolder: 1,
              next: null,
              items: [
                {
                  run: 'e'.repeat(32),
                  photoId: 2,
                  state: 'waiting',
                  place: '합격',
                  target: '재검',
                  folderChanged: false,
                },
              ],
            },
          }
        : status,
    });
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
  const before = reads;
  await visibility(page, 'hidden');
  await visibility(page, 'visible');
  await expect.poll(() => reads).toBeGreaterThan(before);
  await expect(page.getByText(W.project(1))).toBeVisible();
  const text = await page.locator('[data-withdrawal-here]').allTextContents();
  test.fail(true, 'W21 다른 검사에만 사본이 남아도 이 검사에 미완료 사진이 있다고 한다');
  expect(text.join(' ')).not.toContain(W.ofRun([]));
});
