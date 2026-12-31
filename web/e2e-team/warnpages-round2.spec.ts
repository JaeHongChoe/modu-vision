import { randomBytes } from 'node:crypto';
import { expect, test, type Locator, type Page, type Route } from '@playwright/test';
import { partImage } from '../e2e-http/images';
import { createFakeSetup } from '../src/api/fake/setup';
import { common, inspection, withdrawal } from '../src/messages';
import { receptionFailed } from '../src/messages.inputState';
import { overview } from '../src/messages.operation';
import { servedCopies, servedStatus } from '../src/testCopies';
import { upgradeComparison as M } from '../src/messages.adminSetup';
import { login, send } from './two-people';
import { COPY, NOTICE, warning } from './withdrawn';

const SIZES = [
  [1366, 768],
  [1920, 1080],
] as const;
test.use({ viewport: { width: 1366, height: 768 }, actionTimeout: 15_000 });
test.beforeEach(async ({ page }) => {
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
});

async function shot(page: Page, name: string) {
  const dir = process.env.MV_REVIEW_CAPTURES;
  if (!dir) return;
  for (const colorScheme of ['light', 'dark'] as const)
    for (const [width, height] of SIZES) {
      await page.emulateMedia({ colorScheme });
      await page.setViewportSize({ width, height });
      // 색과 사진의 자리가 바뀌는 동안은 찍지 않는다.
      await page.waitForTimeout(400);
      await page.screenshot({ path: `${dir}/${name}-${width}-${colorScheme}.png` });
    }
  await page.emulateMedia({ colorScheme: 'light' });
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.waitForTimeout(400);
}

/** 실제 로그인과 프로젝트 위에서 검사와 운영 현황의 답만 정한다. 운영 현황의 답은 `status`가 정한다. */
async function open(
  page: Page,
  {
    photos = 3,
    waiting = 0,
    warned = [] as number[],
    status,
    asked,
    run = {},
  }: {
    photos?: number;
    waiting?: number;
    warned?: number[];
    status: (route: Route, answer: (body?: object) => Promise<void>) => Promise<void>;
    asked?: (query: URLSearchParams) => void;
    /** 검사의 답에서 바꿀 값 */
    run?: object;
  },
) {
  const created = await send(page, '/projects', 'POST', {
    name: '경고 화면 ' + randomBytes(4).toString('hex'),
    task: 'classification',
  });
  expect(created.status).toBe(201);
  const project: string = created.value.id;
  const id = 'b'.repeat(32);
  const api = '**/api/v2/projects/' + project;
  const url = api + '/inspections/' + id;
  const rows = Array.from({ length: photos }, (_, i) => ({
    id: i + 1,
    name: `part-${i + 1}.png`,
    verdict: 'REVIEW',
    prediction: 'OK',
    confidence: 0.7,
    reason: 'low_confidence',
    decision: i < waiting ? 'OK' : null,
    decisionRevision: 0,
    reviewer: null,
    reviewedAt: null,
    ...(i < waiting && { secondCheck: 'pending' }),
    ...(warned.includes(i + 1) && { passCopyWarning: COPY }),
  }));
  await page.route(url, (route) =>
    route.fulfill({
      json: {
        id,
        modelId: 'm',
        mode: 'inspection',
        classes: ['OK', 'NG'],
        state: 'completed',
        total: photos,
        processed: photos,
        counts: { REVIEW: photos },
        reviewCount: photos,
        createdAt: '2026-12-20T12:00:00Z',
        folder: null,
        uploadedCount: photos,
        policyRevision: 'x',
        policy: null,
        ...(waiting && {
          secondChecks: { pending: waiting, agreed: 0, disagreed: 0, unmatched: 0 },
        }),
        ...(warned.length && { passCopyWarning: COPY }),
        ...run,
      },
    }),
  );
  await page.route(url + '/photos?*', (route) => {
    const query = new URL(route.request().url()).searchParams;
    asked?.(query);
    const after = Number(query.get('after') ?? 0);
    const items = rows.filter(
      (row) => row.id > after && (!query.has('awaitingSecond') || row.id <= waiting),
    );
    const limit = Number(query.get('limit') ?? 100);
    const shown = items.slice(0, limit);
    return route.fulfill({
      json: {
        items: shown,
        total: items.length,
        nextCursor: items.length > limit ? shown.at(-1)!.id : null,
      },
    });
  });
  const image = partImage(201, true);
  await page.route(url + '/photos/*/image*', (route) =>
    route.fulfill({ body: image, contentType: 'image/png' }),
  );
  await page.route(url + '/photos/*/view', (route) => route.fulfill({ json: null }));
  await page.route(api + '/operations-status', (route) =>
    status(route, (body = {}) =>
      route.fulfill({
        json: {
          activeModelId: null,
          watches: [],
          lineKeys: [],
          failedAlerts: [],
          ...servedStatus(body),
        },
      }),
    ),
  );
  await page.goto('/p/' + project + '/operate/inspect/' + id);
  await expect(page.locator('[data-inspection-row="1"]')).toBeVisible();
  return project;
}

const tops = (page: Page) =>
  page
    .locator('main button:visible, main img:visible, main h1, main table')
    .evaluateAll((all) =>
      all.map((el) => Math.round(el.getBoundingClientRect().top + window.scrollY)),
    );

/** 첫 답을 기다리는 한 줄과 겹치는 글자. 글꼴마다 다른 위아래 여백은 빼고 글자의 높이만 잰다. */
async function covered(page: Page) {
  const box = (await page.locator('.withdrawal-wait').boundingBox())!;
  return page.evaluate(({ x, y, width, height }) => {
    const mine = document.querySelector('.withdrawal-wait')!;
    const walk = document.createTreeWalker(document.querySelector('main')!, NodeFilter.SHOW_TEXT);
    const hit: string[] = [];
    while (walk.nextNode()) {
      if (mine.contains(walk.currentNode) || !walk.currentNode.textContent!.trim()) continue;
      const range = document.createRange();
      range.selectNodeContents(walk.currentNode);
      const half = parseFloat(getComputedStyle(walk.currentNode.parentElement!).fontSize) / 2;
      for (const r of range.getClientRects()) {
        const middle = (r.top + r.bottom) / 2;
        const level = middle - half < y + height && middle + half > y;
        if (r.width > 1 && r.left < x + width && r.right > x && level)
          hit.push(walk.currentNode.textContent!);
      }
    }
    return hit;
  }, box);
}

test('첫 답이 늦어도 사진과 단추는 바로 쓰고, 확인 중이라는 줄이 없어져도 아무것도 움직이지 않는다', async ({
  page,
}) => {
  let release = () => {};
  const wait = new Promise<void>((resolve) => {
    release = resolve;
  });
  await open(page, {
    status: async (_, answer) => {
      await wait;
      await answer();
    },
  });
  const line = page.locator('.withdrawal-wait');
  await expect(line).toHaveText(withdrawal.waiting);
  await expect(warning(page)).toHaveCount(0);
  await shot(page, 'waiting-run');
  expect(await covered(page)).toEqual([]);
  await page.locator('[data-inspection-row="1"]').getByRole('button').first().click();
  const reject = page
    .locator('.review')
    .getByRole('button', { name: '불합격으로 확정', exact: true });
  await expect(reject).toBeEnabled();
  await expect(page.locator('.review .review-image img').first()).toBeVisible();
  await expect(line).toBeVisible();
  await shot(page, 'waiting-review');
  const before = await tops(page);
  release();
  await expect(line).toHaveCount(0);
  expect(await tops(page)).toEqual(before);
});

test('첫 답을 기다리는 줄은 어느 화면에서도 다른 글자와 겹치지 않는다', async ({ page }) => {
  let hold = false;
  let release = () => {};
  const wait = new Promise<void>((resolve) => {
    release = resolve;
  });
  const project = await open(page, {
    status: async (_, answer) => {
      if (hold) await wait;
      await answer();
    },
  });
  hold = true;
  for (const path of [
    `/admin/decisions?project=${project}`,
    `/p/${project}/operate`,
    `/p/${project}/operate/records`,
    `/p/${project}/operate/model/calibration`,
    `/p/${project}/settings`,
    `/p/${project}/label-quality`,
    `/p/${project}/data`,
    `/p/${project}/train`,
  ]) {
    await page.goto(path);
    await expect(page.locator('main h1').first()).toBeVisible();
    await expect(page.locator('.withdrawal-wait')).toBeVisible();
    expect(await covered(page), path).toEqual([]);
  }
  release();
});

test('프로젝트의 경고는 서버의 개수와 운영 현황으로 가는 길을 함께 보인다', async ({ page }) => {
  const project = await open(page, {
    status: (_, answer) =>
      answer({
        passCopyWarning: COPY,
        correctionWarning: NOTICE,
        passCopyIssues: { missing: 0, waiting: 3, inPassFolder: 3, total: 3, items: [], next: 3 },
      }),
  });
  await expect(warning(page)).toHaveCount(1);
  await expect(warning(page).locator('b')).toHaveText(withdrawal.project(3));
  await expect(warning(page).locator('p')).toHaveText([COPY, NOTICE]);
  await shot(page, 'project-run');
  await page.locator('[data-inspection-row="1"]').getByRole('button').first().click();
  await expect(page.locator('.review')).toBeVisible();
  await expect(warning(page)).toHaveCount(1);
  await shot(page, 'project-review');
  await page.locator('[data-withdrawal]').getByRole('link', { name: withdrawal.toStatus }).click();
  await expect(page).toHaveURL(new RegExp(`/p/${project}/operate$`));
});

test('탭이 다시 보이면 정해진 간격을 기다리지 않고 프로젝트의 경고를 읽는다', async ({ page }) => {
  let body = {};
  let reads = 0;
  await open(page, {
    status: async (_, answer) => {
      reads++;
      await answer(body);
    },
  });
  await expect.poll(() => reads).toBeGreaterThan(0);
  const seen = (state: string) =>
    page.evaluate((value) => {
      Object.defineProperty(document, 'visibilityState', { configurable: true, value });
      document.dispatchEvent(new Event('visibilitychange', { bubbles: true }));
    }, state);
  await seen('hidden');
  body = { passCopyWarning: COPY };
  await seen('visible');
  await expect(warning(page)).toContainText(COPY, { timeout: 5_000 });
});

test('접힌 두 번째 확인 목록의 제목은 대기 목록을 읽지 않고 요청 한 번으로 경고가 있는 대기 사진만 센다', async ({
  page,
}) => {
  let counts = 0;
  let lists = 0;
  await page.clock.install();
  await open(page, {
    asked: (query) => {
      if (query.has('awaitingSecond')) lists++;
      if (query.get('limit') === '500') counts++;
    },
    photos: 130,
    waiting: 120,
    warned: [2, 115, 125],
    status: (_, answer) => answer({ passCopyWarning: COPY }),
  });
  const fold = page.locator('details.adv').filter({ hasText: inspection.secondCheckList });
  await expect(fold.locator('summary')).toContainText(withdrawal.among(2));
  await expect(fold).not.toHaveAttribute('open', '');
  await page.clock.fastForward(60_000);
  await page.waitForTimeout(500);
  expect([counts, lists]).toEqual([1, 0]);
  await fold.locator('summary').evaluate((el) => el.scrollIntoView({ block: 'center' }));
  await shot(page, 'second-check');
  await fold.locator('summary').press('Enter');
  await expect(page.locator('.second-check-table').getByText(withdrawal.mark)).toHaveCount(1);
});

test('답 하나에 들지 않는 검사의 제목은 수를 적지 않고 아무것도 묻지 않는다', async ({ page }) => {
  const asked: string[] = [];
  await open(page, {
    photos: 501,
    waiting: 120,
    warned: [2],
    asked: (query) => void asked.push(`${query.get('limit')} ${query.has('awaitingSecond')}`),
    status: (_, answer) => answer({ passCopyWarning: COPY }),
  });
  const summary = page.locator('summary').filter({ hasText: inspection.secondCheckList });
  await expect(summary).toContainText(withdrawal.amongRun);
  await page.waitForTimeout(500);
  expect(asked.filter((query) => query !== '100 false')).toEqual([]);
});

test('프로젝트의 화면을 옮기면 경고를 다시 읽고, 어느 화면에서나 한 번만 보인다', async ({
  page,
}) => {
  let reads = 0;
  const project = await open(page, {
    status: async (_, answer) => {
      reads++;
      await answer({ passCopyWarning: COPY });
    },
  });
  await expect(warning(page)).toHaveCount(1);
  for (const path of ['records', 'trends', 'model/field', 'model/calibration', 'drift']) {
    const before = reads;
    await page.evaluate((to) => {
      history.pushState({}, '', to);
      dispatchEvent(new PopStateEvent('popstate', { state: {} }));
    }, `/p/${project}/operate/${path}`);
    await expect.poll(() => reads, { message: path }).toBeGreaterThan(before);
    await expect(page.getByText(COPY)).toHaveCount(1);
    await expect(warning(page)).toBeInViewport({ ratio: 0.99 });
  }
});

test('거절된 뒤 다른 보고서가 오면 사유가 비고 바뀌었다고 말하며, 읽지 못하면 보낼 수 없다', async ({
  page,
}) => {
  const setup = createFakeSetup({
    speedUp: 1000,
    noPretrained: false,
    diskFull: false,
    team: true,
    upgradeBlocked: true,
    operating: () => [{ projectId: 'p', projectName: '검사', modelId: 'm' }],
  });
  const data = await setup.getUpgradeComparisons();
  const url = '**/api/v2/server/upgrade-comparisons';
  let fail = false;
  let sends: string[] = [];
  let release = () => {};
  let wait = Promise.resolve();
  const hold = () => {
    wait = new Promise<void>((resolve) => {
      release = resolve;
    });
  };
  await page.route(url, async (route) => {
    await wait;
    if (fail) await route.abort('failed');
    else await route.fulfill({ json: data });
  });
  await page.route(url + '/*/approval', async (route) => {
    sends.push(route.request().url().split('/').at(-2)!);
    await route.fulfill({ status: 409, json: { code: 'revision_conflict' } });
  });
  await page.goto('/admin/upgrade');
  const card = page.getByRole('region', { name: M.title });
  const reason = card.getByLabel(M.reason);
  const submit = card.getByRole('button', { name: M.submit, exact: true });
  const fill = async (text: string) => {
    await reason.fill(text);
    await card.getByLabel(M.password).fill('입력 시험');
  };
  await card.getByRole('button', { name: M.approve }).click();
  const TEXT = '바뀌는 점을 모두 확인했습니다.';
  await fill(TEXT);

  // 같은 보고서를 다시 읽지 못하면 사유는 남고 보낼 수 없다. 다시 읽으면 보낼 수 있다.
  fail = true;
  await submit.click();
  await expect(card.getByText(M.notReread)).toBeVisible();
  await fill(TEXT);
  await expect(submit).toBeDisabled();
  await submit.evaluate((el) => el.scrollIntoView({ block: 'center' }));
  await shot(page, 'approval-unread');
  fail = false;
  await card.getByRole('button', { name: '다시 시도' }).click();
  await expect(submit).toBeEnabled();
  await expect(reason).toHaveValue(TEXT);
  await expect(card.getByText(M.reportChanged)).toHaveCount(0);

  // 거절된 뒤 다른 보고서가 온다.
  hold();
  const first = data.reports[0]!;
  data.reports = [{ ...structuredClone(first), id: 'next-report' }, first];
  await submit.click();
  await expect(card.getByText(M.rereading)).toBeVisible();
  await fill(TEXT);
  await expect(submit).toBeDisabled();
  await page.keyboard.press('Enter');
  expect(sends).toEqual([first.id, first.id]);
  await shot(page, 'approval-reading');
  release();
  const changed = card.getByText(M.reportChanged);
  await expect(changed).toBeVisible();
  await expect(changed).toBeFocused();
  await expect(changed).toContainText(M.sentApproval.notRecorded);
  // 고정된 머리에 가리지 않고, 새 보고서보다 먼저 읽힌다.
  const top = (await changed.boundingBox())!.y;
  expect(top).toBeGreaterThanOrEqual((await page.locator('header').first().boundingBox())!.height);
  expect(top).toBeLessThan(
    (await card
      .getByText(M.notSwitched)
      .or(card.getByText(M.outcome.returned))
      .first()
      .boundingBox())!.y,
  );
  await expect(reason).toHaveValue('');
  await expect(submit).toBeDisabled();
  await shot(page, 'approval-changed');
  sends = [];
  await fill('새 보고서를 처음부터 확인했습니다.');
  await submit.click();
  await expect.poll(() => sends).toEqual(['next-report']);
});

test('최신과 이전 보고서의 승인 칸은 서로의 사유와 비밀번호를 나누지 않고 누른 보고서만 보낸다', async ({
  page,
}) => {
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
  const older = { ...structuredClone(newest), id: 'older-report' };
  data.reports = [newest, older];
  const gates = { read: Promise.resolve(), answer: Promise.resolve() };
  const hold = (name: keyof typeof gates) => {
    let release = () => {};
    gates[name] = new Promise<void>((resolve) => {
      release = resolve;
    });
    return () => release();
  };
  const url = '**/api/v2/server/upgrade-comparisons';
  const sends: string[] = [];
  await page.route(url, async (route) => {
    await gates.read;
    await route.fulfill({ json: data });
  });
  await page.route(url + '/*/approval', async (route) => {
    sends.push(route.request().url().split('/').at(-2)!);
    await gates.answer;
    await route.fulfill({ status: 409, json: { code: 'revision_conflict' } });
  });
  await page.goto('/admin/upgrade');
  const card = page.getByRole('region', { name: M.title });
  const fold = card.locator('details').filter({ hasText: M.newerReport });
  const part = (form: Locator) => ({
    form,
    reason: form.getByLabel(M.reason),
    submit: form.locator('button[type="submit"]'),
  });
  const a = part(card.locator('form:not(details form)'));
  const b = part(fold.locator('form'));
  const newestPassword = a.form.getByLabel(M.password);
  const olderPassword = b.form.getByLabel(M.password);
  const NEWEST = '최신 보고서의 사진을 확인했습니다.';
  const OLDER = '이전 보고서의 사진을 확인했습니다.';
  await fold.locator('summary').first().click();
  await expect(card.getByRole('button', { name: M.approve })).toHaveCount(2);
  await fold.getByRole('button', { name: M.approve }).click();
  await expect(b.form).toHaveCount(1);
  await expect(a.form).toHaveCount(0);
  await expect(card.getByText(M.reportChanged)).toHaveCount(0);
  await card.getByRole('button', { name: M.approve }).click();
  await b.reason.fill(OLDER);
  await olderPassword.fill('입력 시험');
  await expect(a.reason).toHaveValue('');
  await expect(newestPassword).toBeEmpty();
  await a.reason.fill(NEWEST);
  await expect(a.submit).toBeDisabled();
  await newestPassword.fill('입력 시험');
  await expect(b.reason).toHaveValue(OLDER);

  // 이전 보고서의 승인을 보내는 동안 최신의 칸은 기다린다.
  const answer = hold('answer');
  let read = hold('read');
  await b.submit.click();
  await expect(a.form.getByText(M.otherSending)).toBeVisible();
  await expect(a.submit).toBeDisabled();
  await a.reason.press('Control+Enter');
  await newestPassword.press('Enter');
  // 거절되면 다 읽을 때까지 두 칸이 모두 기다린다. 사유는 칸마다 남는다.
  answer();
  for (const { form, submit } of [a, b]) {
    await expect(form.getByText(M.rereading)).toBeVisible();
    await expect(submit).toBeDisabled();
  }
  await newestPassword.press('Enter');
  expect(sends).toEqual([older.id]);
  read();
  await expect(a.submit).toBeEnabled();
  await expect(card.getByText(M.reportChanged)).toHaveCount(0);
  await expect(a.reason).toHaveValue(NEWEST);
  await expect(b.reason).toHaveValue(OLDER);
  await expect(olderPassword).toBeEmpty();
  await expect(b.submit).toBeDisabled();
  // 결과는 칸이 아니라 카드에 한 줄로 있고, 아래의 칸에서 보냈어도 보인다.
  const outcome = card.getByText(M.sentApproval.notRecorded);
  await expect(outcome).toHaveCount(1);
  await expect(outcome).toBeInViewport({ ratio: 0.99 });
  for (const { form } of [a, b]) await expect(form.getByRole('alert')).toHaveCount(0);

  // 최신의 승인이 거절되고 새 보고서가 오면 최신의 자리만 바뀐다.
  read = hold('read');
  const next = { ...structuredClone(newest), id: 'next-report' };
  data.reports = [next, newest, older];
  await a.submit.click();
  await expect(b.form.getByText(M.rereading)).toBeVisible();
  read();
  const changed = card.getByText(M.reportChanged);
  await expect(changed).toBeFocused();
  await expect(changed).toHaveCount(1);
  await expect(changed).toContainText(M.sentApproval.notRecorded);
  await expect(a.reason).toHaveValue('');
  await expect(newestPassword).toBeEmpty();
  await expect(b.form).toHaveCount(1);
  await expect(b.reason).toHaveValue(OLDER);
  await olderPassword.fill('입력 시험');
  await b.submit.click();
  await expect.poll(() => sends).toEqual([older.id, newest.id, older.id]);
  // 이전의 칸을 써도 최신이 바뀌었다는 말은 남는다.
  await expect(changed).toHaveCount(1);
  await a.reason.fill(NEWEST);
  await newestPassword.fill('입력 시험');
  await a.submit.click();
  await expect.poll(() => sends).toEqual([older.id, newest.id, older.id, next.id]);

  // 그사이 다른 사람이 이전 보고서를 승인했으면 그 칸만 없어지고 그 승인이 보인다.
  await expect(a.reason).toHaveValue(NEWEST);
  await olderPassword.fill('입력 시험');
  await expect(b.submit).toBeEnabled();
  Object.assign(older, { approval: { at: older.at, by: '다른 관리자', reason: OLDER } });
  await b.submit.click();
  await expect(b.form).toHaveCount(0);
  await expect(fold).toContainText('승인 다른 관리자');
  await expect(a.form).toHaveCount(1);
  await expect(a.reason).toHaveValue(NEWEST);
  await expect(card.getByText(M.reportChanged)).toHaveCount(0);
});

test('접힌 제목의 수는 센 시각과 함께 있고 펼칠 때, 탭이 돌아올 때, 5분마다 다시 센다', async ({
  page,
}) => {
  const counts: string[] = [];
  const warned = [2, 3];
  await page.clock.install();
  await open(page, {
    photos: 130,
    waiting: 120,
    warned,
    asked: (query) => void (query.get('limit') === '500' && counts.push('')),
    status: (_, answer) => answer({ passCopyWarning: COPY }),
  });
  const summary = page.locator('summary').filter({ hasText: inspection.secondCheckList });
  const time = /\d{2}:\d{2} 기준/;
  await expect(summary).toContainText(withdrawal.among(2));
  await expect(summary).toContainText(time);
  expect(counts).toHaveLength(1);
  await page.clock.fastForward(290_000);
  await page.waitForTimeout(300);
  expect(counts).toHaveLength(1);
  const first = await summary.innerText();
  await page.clock.fastForward(11_000);
  await expect.poll(() => counts.length).toBe(2);
  await expect(summary).not.toHaveText(first);
  await summary.press('Enter');
  await expect.poll(() => counts.length).toBe(3);
  await summary.press('Enter');
  await page.waitForTimeout(300);
  expect(counts).toHaveLength(3);
  for (const state of ['hidden', 'visible'])
    await page.evaluate((value) => {
      Object.defineProperty(document, 'visibilityState', { configurable: true, value });
      document.dispatchEvent(new Event('visibilitychange', { bubbles: true }));
    }, state);
  await expect.poll(() => counts.length).toBe(4);
  await expect(summary).toContainText(time);
});

test('답이 모두 61초 걸려도 언제 생긴 경고든 답 두 번 안에 보이고, 열린 요청은 둘을 넘지 않는다', async ({
  page,
}) => {
  test.setTimeout(180_000);
  const SLOW = 61_000;
  const STEP = 1_000;
  // 화면의 시계로 5분. 경고는 묻기 직전, 물은 직후, 묻는 사이에 하나씩 생긴다.
  const born = [
    { at: 29_000, text: '사본 경고 가' },
    { at: 91_000, text: '사본 경고 나' },
    { at: 165_000, text: '사본 경고 다' },
  ];
  let now = 0;
  let live = false;
  let most = 0;
  const waits: { asked: number; send: () => Promise<void> }[] = [];
  const asked: number[] = [];
  await page.clock.install();
  await open(page, {
    status: async (_, answer) => {
      if (!live) return answer();
      const at = now;
      asked.push(at);
      const text = born.filter((one) => one.at <= at).at(-1)?.text;
      await new Promise<void>((done) => {
        waits.push({
          asked: at,
          send: async () => {
            await answer(text ? { passCopyWarning: text } : {});
            done();
          },
        });
        most = Math.max(most, waits.length);
      });
    },
  });
  await expect(page.locator('.withdrawal-wait')).toHaveCount(0);
  live = true;
  const shown = new Map<string, number>();
  while (now < 300_000) {
    now += STEP;
    const due = waits.filter((one) => now - one.asked >= SLOW);
    for (const one of due) {
      waits.splice(waits.indexOf(one), 1);
      await one.send();
    }
    if (due.length) {
      const text = born.filter((one) => one.at <= now - SLOW).at(-1)?.text;
      if (text) await expect(warning(page)).toContainText(text);
    }
    const count = asked.length;
    await page.clock.runFor(STEP);
    const next = (asked.at(-1) ?? 0) + 30_000;
    if (now >= next + STEP) await expect.poll(() => asked.length).toBeGreaterThan(count);
    for (const { text } of born)
      if (!shown.has(text) && (await page.getByText(text).count())) shown.set(text, now);
  }
  for (const { at, text } of born) {
    expect(shown.get(text)! - at, text).toBeGreaterThan(0);
    // 시계를 1초씩 돌리므로 한 걸음까지 늦게 잰다.
    expect(shown.get(text)! - at, text).toBeLessThanOrEqual(2 * SLOW + 2 * STEP);
  }
  expect(most).toBe(2);
  expect(asked.length).toBeGreaterThanOrEqual(9);
  expect(asked.length).toBeLessThanOrEqual(11);
});

test('조회 둘이 이미 열려 있을 때 탭으로 돌아오면 자리가 나는 대로 묻고 답 두 번 안에 경고가 보인다', async ({
  page,
}) => {
  const SLOW = 61_000;
  const waits: ((body?: object) => Promise<void>)[] = [];
  let hold = false;
  await page.clock.install();
  await open(page, {
    status: async (_, answer) => {
      if (!hold) return answer();
      await new Promise<void>((done) => {
        waits.push(async (body) => {
          await answer(body);
          done();
        });
      });
    },
  });
  await expect(page.locator('.withdrawal-wait')).toHaveCount(0);
  hold = true;
  const show = (value: string) =>
    page.evaluate((state) => {
      Object.defineProperty(document, 'visibilityState', { value: state, configurable: true });
      document.dispatchEvent(new Event('visibilitychange', { bubbles: true }));
    }, value);
  // 0초와 1초에 돌아와 둘이 열린다. 2초에 가려진 사이 경고가 생기고 3초에 돌아온다.
  await show('hidden');
  await show('visible');
  await expect.poll(() => waits.length).toBe(1);
  await page.clock.runFor(1_000);
  await show('hidden');
  await show('visible');
  await expect.poll(() => waits.length).toBe(2);
  await page.clock.runFor(1_000);
  await show('hidden');
  await page.clock.runFor(1_000);
  await show('visible');
  await page.clock.runFor(SLOW - 3_000);
  expect(waits).toHaveLength(2);
  // 61초: 첫 답이 오면 돌아온 때의 물음을 바로 보낸다. 시계의 다음 때를 기다리지 않는다.
  await waits[0]!();
  await expect.poll(() => waits.length).toBe(3);
  await page.clock.runFor(1_000);
  await waits[1]!();
  await page.clock.runFor(SLOW - 1_000);
  await expect(warning(page)).toHaveCount(0);
  // 122초: 돌아온 때(3초)부터 답 두 번(122초)이 지나기 전이다.
  await waits[2]!({ passCopyWarning: COPY });
  await expect(warning(page)).toContainText(COPY);
});

test('같은 검사에서 합격이 취소된 사진에만 표시하고, 게시가 확인되지 않은 사본에는 표시하지 않는다', async ({
  page,
}) => {
  const copy = {
    name: 'part.png',
    folder: 'out',
    at: '2026-12-20T12:00:00Z',
    run: 'b'.repeat(32),
    place: '합격',
    state: 'waiting',
    folderChanged: false,
  };
  const items = [
    { ...copy, photoId: 1, target: '불합격', inPassFolder: true },
    { ...copy, photoId: 2, target: null, inPassFolder: false },
  ];
  let release = () => {};
  const wait = new Promise<void>((resolve) => {
    release = resolve;
  });
  const project = await open(page, {
    status: async (_, answer) => {
      await wait;
      await answer({
        passCopyWarning: COPY,
        passCopyIssues: { missing: 0, waiting: 2, inPassFolder: 1, items, next: null },
      });
    },
  });
  // 검사와 사진을 다시 읽은 답이 표시를 바꾸기 전에 프로젝트의 답만으로 붙은 표시를 본다.
  await page.route(`**/projects/${project}/inspections/**`, () => new Promise(() => {}));
  release();
  const row = (n: number) => page.locator(`[data-inspection-row="${n}"]`);
  await expect(warning(page).locator('b')).toHaveText(withdrawal.project(1));
  await expect(row(1).getByText(withdrawal.mark)).toHaveCount(1);
  await expect(row(2).getByText(withdrawal.mark)).toHaveCount(0);
  await expect(row(3).getByText(withdrawal.mark)).toHaveCount(0);
  await expect(page.getByText(withdrawal.ofRun([]))).toHaveCount(1);
});

test('사본의 수를 다시 세는 동안의 제목은 한 줄에 다 보이고 아래의 사진과 단추를 옮기지 않는다', async ({
  page,
}) => {
  let release = () => {};
  const wait = new Promise<void>((resolve) => {
    release = resolve;
  });
  let reads = 0;
  // 첫 답은 이 검사의 사진을 모른다. 다시 물은 답은 붙들어 둔다.
  await open(page, {
    warned: [1],
    status: async (_, answer) => {
      const first = ++reads === 1;
      if (!first) await wait;
      await answer({
        passCopyWarning: COPY,
        passCopyIssues: { missing: 0, waiting: 12, inPassFolder: 12, items: [], next: 12 },
      });
    },
  });
  const title = warning(page).locator('b');
  await expect(title).toHaveText(withdrawal.project(null));
  const look = async (scheme: 'light' | 'dark', width: number, height: number) => {
    await page.emulateMedia({ colorScheme: scheme });
    await page.setViewportSize({ width, height });
    await page.waitForTimeout(400);
    const seen = await title.evaluate((el) => {
      const range = document.createRange();
      range.selectNodeContents(el);
      const box = el.closest('.warn')!;
      const text = range.getBoundingClientRect();
      const frame = box.getBoundingClientRect();
      return {
        lines: new Set([...range.getClientRects()].map((r) => Math.round(r.top))).size,
        cut:
          box.scrollWidth > box.clientWidth ||
          text.right > frame.right ||
          text.left < frame.left ||
          document.documentElement.scrollWidth > document.documentElement.clientWidth,
        room: Math.round(frame.right - text.right),
      };
    });
    return { ...seen, tops: await tops(page) };
  };
  const sizes = [...SIZES, [1024, 768], [683, 384]] as const;
  const every = async () => {
    const all = [];
    for (const scheme of ['light', 'dark'] as const)
      for (const [width, height] of sizes)
        all.push({ scheme, width, ...(await look(scheme, width, height)) });
    return all;
  };
  const counting = await every();
  release();
  await expect(title).toHaveText(withdrawal.project(12));
  const counted = await every();
  for (const [i, one] of counting.entries()) {
    const { tops: at, ...seen } = one;
    console.log('title', JSON.stringify(seen));
    expect(seen).toMatchObject({ lines: 1, cut: false });
    expect(at).toEqual(counted[i]!.tops);
  }
});

test('보낸 승인의 결과는 서버의 답만으로 말하고, 칸이 닫혀도 닫을 때까지 보이는 곳에 있다', async ({
  page,
}) => {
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
  const older = { ...structuredClone(newest), id: 'older-report' };
  data.reports = [newest, older];
  const REASON = '이전 보고서의 사진을 확인했습니다.';
  const url = '**/api/v2/server/upgrade-comparisons';
  let reply: 'lost' | 'password' | 'record' = 'lost';
  await page.route(url, (route) => route.fulfill({ json: data }));
  await page.route(url + '/*/approval', async (route) => {
    if (reply === 'password')
      return route.fulfill({
        status: 403,
        json: { code: 'reauthentication_failed', message: '비밀번호가 맞지 않습니다.' },
      });
    // 기록했지만 답은 오지 않는다. 목록에는 이 사람의 승인이 있다.
    Object.assign(reply === 'lost' ? newest : older, {
      approval: { at: older.at, by: '관리자', reason: REASON },
    });
    return reply === 'lost' ? route.abort('failed') : route.fulfill({ json: data });
  });
  await page.goto('/admin/upgrade');
  const card = page.getByRole('region', { name: M.title });
  const line = card.locator('.approval-notice p');
  const fold = card.locator('details').filter({ hasText: M.newerReport });
  const submit = async (part: Locator) => {
    await part.getByLabel(M.reason).fill(REASON);
    await part.getByLabel(M.password).fill('입력 시험');
    await part.getByRole('button', { name: M.submit, exact: true }).click();
  };
  await card.getByRole('button', { name: M.approve }).first().click();
  await submit(card.locator('form:not(details form)'));
  await expect(line).toContainText(M.sentApproval.unknown);
  await expect(card.getByText(M.approved)).toBeVisible();
  await expect(card.getByText(M.sentApproval.recorded)).toHaveCount(0);
  await shot(page, 'outcome-unknown');

  await fold.locator('summary').first().click();
  await fold.getByRole('button', { name: M.approve }).click();
  const form = fold.locator('form');
  reply = 'password';
  await submit(form);
  await expect(line).toHaveText(`${M.sentApproval.notRecorded} 비밀번호가 맞지 않습니다.`);
  await expect(line).toBeInViewport({ ratio: 0.99 });
  await expect(form.getByLabel(M.reason)).toHaveValue(REASON);
  // 칸을 적는 동안 결과의 줄이 적는 곳을 가리지 않는다.
  await form.getByLabel(M.password).scrollIntoViewIfNeeded();
  const [said, field] = [
    (await line.boundingBox())!,
    (await form.getByLabel(M.password).boundingBox())!,
  ];
  expect(said.y + said.height).toBeLessThanOrEqual(field.y);
  await shot(page, 'outcome-refused');

  reply = 'record';
  await submit(form);
  await expect(line).toHaveText(M.sentApproval.recorded);
  await expect(line).toHaveRole('status');
  await expect(form).toHaveCount(0);
  await expect(line).toBeInViewport({ ratio: 0.99 });
  await shot(page, 'outcome-recorded');
  await card.getByRole('button', { name: '닫기', exact: true }).click();
  await expect(line).toHaveCount(0);
});

test('실시간 검사의 화면이 같은 조회의 실패를 말하면 문장과 다시 읽는 단추는 하나이다', async ({
  page,
}) => {
  let down = true;
  const project = await open(page, {
    status: (route, answer) => (down ? route.abort('failed') : answer({ passCopyWarning: COPY })),
    run: {
      state: 'running',
      watch: { folder: 'line-a', publication: 'atomic', copyTo: null },
      queueLength: 0,
    },
  });
  const said = page.getByText(withdrawal.readFailed);
  const retry = page.getByRole('button', { name: common.retry, exact: true });
  await expect(page.getByRole('alert').filter({ hasText: receptionFailed })).toContainText(
    withdrawal.readFailed,
  );
  await expect(said).toHaveCount(1);
  await expect(retry).toHaveCount(1);
  // 그 안내가 없는 화면에서는 틀이 말한다.
  await page.goto('/p/' + project + '/model/package');
  await expect(page.locator('[data-withdrawal]').getByText(withdrawal.readFailed)).toBeVisible();
  await expect(said).toHaveCount(1);
  await page.goBack();
  await expect(page.getByRole('alert').filter({ hasText: receptionFailed })).toBeVisible();
  await expect(said).toHaveCount(1);
  down = false;
  await retry.click();
  await expect(said).toHaveCount(0);
  await expect(retry).toHaveCount(0);
  await expect(warning(page)).toContainText(COPY);
});

const RUN = 'b'.repeat(32);
const left = (photoId: number) => ({
  name: `part-${photoId}.png`,
  folder: 'out',
  at: '2026-12-20T12:00:00Z',
  run: RUN,
  photoId,
  place: '합격',
  target: '불합격',
  state: 'waiting',
  folderChanged: false,
  inPassFolder: true,
});
const counted = (count: number, ...photos: number[]) => ({
  passCopyWarning: COPY,
  passCopyIssues: {
    missing: 0,
    waiting: photos.length,
    inPassFolder: count,
    items: photos.map(left),
    next: null,
  },
});

test('답이 61초 걸리는 동안 목록이 같은 두 경고를 거듭 확인해도 제목의 수는 답 두 번 안에 나오고 내려가지 않는다', async ({
  page,
}) => {
  test.setTimeout(180_000);
  const SLOW = 61_000;
  const waits: { asked: number; send: () => Promise<void> }[] = [];
  let now = 0;
  let live = false;
  let version = 0;
  let lists = 0;
  let most = 0;
  await page.clock.install();
  await open(page, {
    warned: [1, 2],
    asked: () => void lists++,
    // 검사의 요약을 읽을 때마다 기록 번호가 올라 사진 목록도 다시 읽는다.
    run: {
      get decisionVersion() {
        return ++version;
      },
    },
    status: async (_, answer) => {
      // 첫 답은 한 장만 남았던 때의 것이다.
      if (!live) return answer(counted(1, 1));
      await new Promise<void>((done) => {
        waits.push({
          asked: now,
          send: async () => {
            await answer(counted(2, 1, 2));
            done();
          },
        });
        most = Math.max(most, waits.length);
      });
    },
  });
  live = true;
  const title = warning(page).locator('b');
  // 목록을 먼저 읽고 물은 첫 답이면 한 개가 맞다. 목록이 두 장을 다시 말한 때부터 잰다.
  await expect(async () => {
    await page.clock.runFor(1_000);
    now += 1_000;
    await expect(title).toHaveText(withdrawal.project(null), { timeout: 200 });
  }).toPass({ timeout: 30_000 });
  const start = now;
  const before = lists;
  let since: number | null = null;
  while (now < 300_000) {
    now += 1_000;
    for (const one of waits.filter((w) => now - w.asked >= SLOW)) {
      waits.splice(waits.indexOf(one), 1);
      await one.send();
      await expect(title).toHaveText(withdrawal.project(2));
    }
    await page.clock.runFor(1_000);
    const text = await title.innerText();
    expect(text).not.toBe(withdrawal.project(1));
    if (text === withdrawal.project(2)) since ??= now;
    if (since !== null) expect(text, `${now / 1000}초`).toBe(withdrawal.project(2));
  }
  expect(since! - start).toBeLessThanOrEqual(2 * SLOW + 2_000);
  expect(lists - before).toBeGreaterThan(20);
  expect(most).toBeLessThanOrEqual(2);
  console.log(
    'title number',
    JSON.stringify({ took: since! - start, lists: lists - before, most }),
  );
});

test('수와 목록이 맞지 않는 답이 이어지면 표시를 모두 남기고 한 번만 바로 다시 물으며, 맞는 답이 바로잡는다', async ({
  page,
}) => {
  let body: object = { ...counted(2, 1, 2), correctionWarning: NOTICE };
  let reads = 0;
  await page.clock.install();
  const project = await open(page, {
    warned: [1, 2],
    status: async (_, answer) => {
      reads++;
      await answer(body);
    },
  });
  const title = warning(page).locator('b');
  const mark = (n: number) =>
    page.locator(`[data-inspection-row="${n}"]`).getByText(withdrawal.mark);
  await expect(title).toHaveText(withdrawal.project(2));
  await expect(mark(2)).toHaveCount(1);
  // 이 뒤로는 운영 현황의 답만 표시를 바꾼다.
  await page.route(`**/projects/${project}/inspections/**`, () => new Promise(() => {}));
  const before = reads;
  body = counted(1, 1, 2);
  await page.clock.runFor(30_000);
  // 시계의 답이 맞지 않아 바로 한 번 더 묻고, 그 답도 맞지 않는다.
  await expect.poll(() => reads).toBe(before + 2);
  await expect(page.getByText(withdrawal.unsettled)).toBeVisible();
  await expect(title).toHaveText(withdrawal.project(null));
  await expect(page.getByText(withdrawal.readFailed)).toHaveCount(0);
  await page.clock.runFor(20_000);
  await page.waitForTimeout(500);
  expect(reads).toBe(before + 2);
  // 그다음은 시계만 묻는다.
  await page.clock.runFor(10_000);
  await expect.poll(() => reads).toBe(before + 3);
  await page.waitForTimeout(500);
  expect(reads).toBe(before + 3);
  await expect(mark(1)).toHaveCount(1);
  await expect(mark(2)).toHaveCount(1);
  await expect(warning(page)).toContainText(COPY);
  body = counted(1, 1);
  await page.clock.runFor(30_000);
  await expect(title).toHaveText(withdrawal.project(1));
  await expect(page.getByText(withdrawal.unsettled)).toHaveCount(0);
  await expect(mark(1)).toHaveCount(1);
  await expect(mark(2)).toHaveCount(0);
  expect(reads).toBe(before + 4);
});

/** 합격 폴더에 남아 있을 수 있는 사본의 수를 적는 알림의 문장 */
const ENDED = '합격이 아니게 된 사진의 사본';

test('사본의 수는 틀의 제목이나 운영 현황의 알림 가운데 한 곳이 말하고, 다음 쪽을 읽거나 읽지 못해도 지난 수를 말하지 않는다', async ({
  page,
}) => {
  const answers = {
    // 두 행이 합격 폴더에 있다면서 하나라고 한다.
    wrong: counted(1, 1, 2),
    right: counted(2, 1, 2),
    mixed: {
      passCopyWarning: COPY,
      passCopyIssues: {
        ...counted(1, 1).passCopyIssues,
        waiting: 2,
        missing: 1,
        passFolderMissing: 0,
        items: [
          { ...left(1), place: null },
          { ...left(2), state: 'missing', passFolderMissing: false, inPassFolder: false },
        ],
        next: 2,
      },
    },
    // 이전 서버는 어느 사본이 사진에 경고를 띄우는지 말하지 않는다. 수와 목록이 맞는지 견줄 수 없다.
    old: {
      passCopyWarning: COPY,
      passCopyIssues: {
        ...counted(1, 1).passCopyIssues,
        warnsPhoto: undefined,
        items: [{ ...left(1), inPassFolder: undefined }],
      },
    },
  };
  let now: keyof typeof answers | 'failed' = 'wrong';
  const project = await open(page, {
    status: (route, answer) =>
      now === 'failed' ? route.fulfill({ status: 500, json: {} }) : answer(answers[now]),
  });
  await page.route(`**/api/v2/projects/${project}/operations-status/pass-copies?*`, (route) =>
    route.fulfill({
      json: servedCopies({
        ...answers.mixed.passCopyIssues,
        items: [{ ...left(3), place: '재검', inPassFolder: false }],
        next: null,
      }),
    }),
  );
  await page.goto(`/p/${project}/operate`);
  const title = warning(page).locator('b');
  const notice = page.getByRole('group', { name: /사본/ });
  const collapsed = page.locator('.op-notice-toggle[aria-expanded=false]').filter({
    hasText: /사본/,
  });
  await expect(title).toHaveText(withdrawal.project(null));
  if (await collapsed.count()) await collapsed.click();
  // 수를 모른다는 말은 틀이 한 번 한다.
  await expect(notice).toBeVisible();
  await expect(notice).not.toContainText(ENDED);
  await expect(notice).not.toContainText(withdrawal.counting);
  await expect(page.getByText(withdrawal.unsettled)).toBeVisible();
  await shot(page, 'notice-counting');
  const again = async (next: typeof now) => {
    now = next;
    for (const state of ['hidden', 'visible'])
      await page.evaluate((value) => {
        Object.defineProperty(document, 'visibilityState', { configurable: true, value });
        document.dispatchEvent(new Event('visibilitychange', { bubbles: true }));
      }, state);
  };
  await again('right');
  await expect(title).toHaveText(withdrawal.project(2));
  await expect(notice).not.toContainText(ENDED);
  await shot(page, 'notice-title');
  // 찾지 못한 사본이 함께 있으면 제목에는 수가 없고 알림이 종류마다 말한다.
  await again('mixed');
  await expect(title).toHaveText(withdrawal.project(0));
  await expect(notice).toContainText(ENDED + ' 1개는');
  await expect(notice).toContainText(overview.passCopy.missing(1));
  await expect(notice.getByRole('listitem').filter({ hasText: 'part-1.png' })).toContainText(
    overview.passCopy.placeUnknown('불합격'),
  );
  await shot(page, 'notice-mixed');
  await again('old');
  await expect(title).toHaveText(withdrawal.project(null));
  await expect(notice).not.toContainText(ENDED);
  await again('mixed');
  await expect(notice).toContainText(ENDED + ' 1개는');
  // 다음 목록을 이어 읽어도 합격 폴더의 수는 그대로이다.
  await notice.getByRole('button', { name: '다음 목록 보기' }).click();
  await expect(notice).toContainText('part-3.png');
  await expect(notice).toContainText(ENDED + ' 1개는');
  await again('failed');
  await expect(notice).toHaveCount(0);
  await expect(title).toHaveText(withdrawal.project(0));
});

test('합격 폴더의 수가 제목에 없으면 알림을 접어도 보이고, 다음 목록 단추는 두 크기에서 온전히 보인다', async ({
  page,
}) => {
  let folded = true;
  const rows = Array.from({ length: 19 }, (_, i) => left(i + 2));
  const project = await open(page, {
    status: (_, answer) =>
      answer({
        passCopyWarning: COPY,
        ...(folded && { omittedInspectionCount: 1, pendingInheritedReturns: 1 }),
        passCopyIssues: {
          ...counted(30, 1).passCopyIssues,
          waiting: 30,
          missing: 1,
          passFolderMissing: 0,
          items: [
            { ...left(1), state: 'missing', passFolderMissing: false, inPassFolder: false },
            ...rows,
          ],
          next: 20,
        },
      }),
  });
  const line = page.getByText(ENDED + ' 30개는');
  const box = page.locator('.op-notices');
  const button = page.getByRole('button', { name: '다음 목록 보기' });
  /** 단추가 화면과 알림 칸 안에 온전히 있고 다른 것에 가리지 않는다. */
  const whole = async () => {
    const [b, at, view] = [
      (await box.boundingBox())!,
      (await button.boundingBox())!,
      page.viewportSize()!,
    ];
    expect(at.y).toBeGreaterThanOrEqual(b.y);
    expect(at.y + at.height).toBeLessThanOrEqual(Math.min(b.y + b.height, view.height) + 0.5);
    await button.click({ trial: true });
  };
  for (folded of [true, false]) {
    await page.goto(`/p/${project}/operate`);
    await expect(line).toBeVisible();
    await expect(line).toHaveCount(1);
    const toggle = page.locator('.op-notice-toggle').filter({ hasText: /사본/ });
    await expect(toggle).toHaveCount(folded ? 1 : 0);
    if (folded) {
      await expect(toggle).toHaveAttribute('aria-expanded', 'false');
      await expect(line).toBeInViewport({ ratio: 1 });
      await shot(page, 'line-folded');
      await toggle.click();
      await expect(line).toHaveCount(1);
    }
    // 경고의 글자는 본문의 크기와 색이다.
    expect(
      await line.evaluate((el) => {
        const [own, body] = [getComputedStyle(el), getComputedStyle(document.body)];
        return own.fontSize === body.fontSize && own.color === body.color;
      }),
    ).toBe(true);
    for (const [width, height] of SIZES) {
      await page.setViewportSize({ width, height });
      await page.waitForTimeout(400);
      for (const part of [0, 0.5, 1]) {
        await box.evaluate((el, to) => el.scrollTo(0, to * el.scrollHeight), part);
        // 여러 알림이 함께 있으면 사본의 알림이 칸에 보이는 동안만 있다.
        if (!folded || part === 0.5) await whole();
      }
      await box.evaluate((el) => el.scrollTo(0, 0));
    }
    await page.setViewportSize({ width: 1366, height: 768 });
    await shot(page, folded ? 'next-open' : 'next-single');
  }
});

test('첫 목록에 다 실리지 않아 수를 정할 수 없으면 확인 중이라고 하지 않고 할 일을 말한다', async ({
  page,
}) => {
  let count = 22;
  let reads = 0;
  await page.clock.install();
  const project = await open(page, {
    warned: [1, 2],
    status: async (_, answer) => {
      reads++;
      await answer({
        passCopyWarning: COPY,
        passCopyIssues: {
          ...counted(count).passCopyIssues,
          waiting: count,
          items: Array.from({ length: 20 }, (_, i) => left(i + 100)),
          next: 20,
        },
      });
    },
  });
  const title = warning(page).locator('b');
  const line = page.getByRole('status').filter({ hasText: withdrawal.firstList });
  await expect(title).toHaveText(withdrawal.project(22));
  await page.route(`**/projects/${project}/inspections/**`, () => new Promise(() => {}));
  const before = reads;
  count = 21;
  await page.clock.runFor(30_000);
  await expect.poll(() => reads).toBe(before + 2);
  await expect(line).toBeVisible();
  await expect(title).toHaveText(withdrawal.project(0));
  await expect(page.getByText('확인 중')).toHaveCount(0);
  await expect(page.getByRole('link', { name: withdrawal.toStatus, exact: true })).toBeVisible();
  await shot(page, 'first-list');
  count = 23;
  await page.clock.runFor(30_000);
  await expect(title).toHaveText(withdrawal.project(23));
  await expect(line).toHaveCount(0);
});

test('사람이 펼친 알림의 머리와 첫 줄은 단추에 가리지 않고, 화면과 초점과 정기 조회는 칸을 움직이지 않는다', async ({
  page,
}) => {
  test.slow();
  let kinds = 1;
  let reads = 0;
  const project = await open(page, {
    status: async (_, answer) => {
      reads++;
      await answer({
        passCopyWarning: COPY,
        ...(kinds >= 2 && { pendingInheritedReturns: 1 }),
        ...(kinds >= 3 && { omittedInspectionCount: 1 }),
        passCopyIssues: {
          ...counted(30, 1).passCopyIssues,
          waiting: 30,
          missing: 1,
          passFolderMissing: 0,
          items: [
            { ...left(1), state: 'missing', passFolderMissing: false, inPassFolder: false },
            ...Array.from({ length: 19 }, (_, i) => left(i + 2)),
          ],
          next: 20,
        },
      });
    },
  });
  const box = page.locator('.op-notices');
  const toggle = page.locator('.op-notice-toggle').filter({ hasText: /사본/ });
  const gaps: Record<string, number> = {};
  const scroll = () => box.evaluate((el) => [el.scrollTop, window.scrollY]);
  for (const [width, height] of SIZES)
    for (kinds of [1, 2, 3]) {
      await page.setViewportSize({ width, height });
      await page.goto(`/p/${project}/operate`);
      await expect(page.getByText(ENDED + ' 30개는')).toBeVisible();
      if (kinds === 3) {
        await expect(toggle).toHaveAccessibleDescription(overview.passCopy.inPassFolder(30));
        await toggle.focus();
        const [, before] = await scroll();
        await page.keyboard.press('Enter');
        await expect(toggle).toHaveAttribute('aria-expanded', 'true');
        await expect(toggle).toBeFocused();
        expect((await scroll())[1]).toBe(before);
      }
      await page.waitForTimeout(400);
      const seen = await box.evaluate((el) => {
        const top = el.getBoundingClientRect().top + el.clientTop;
        const text = document.createRange();
        text.selectNodeContents(el.querySelector('.pass-copies > p:not(.op-notice-lead)')!);
        const heads = [...el.querySelectorAll('.op-notice-toggle')];
        const at = heads.findIndex((head) => head.getAttribute('aria-expanded') === 'true');
        const line = heads[at - 1]?.children[1]?.getBoundingClientRect().top;
        return {
          gap:
            el.querySelector('.op-notice-next')!.getBoundingClientRect().top -
            text.getClientRects()[0]!.bottom,
          head: at < 0 ? 0 : heads[at]!.getBoundingClientRect().top - top,
          before: line === undefined ? 0 : line - top,
        };
      });
      gaps[`${width} ${kinds}`] = Math.round(seen.gap * 10) / 10;
      expect(seen.gap).toBeGreaterThanOrEqual(0);
      expect(seen.head).toBeGreaterThanOrEqual(0);
      expect(seen.before).toBeGreaterThanOrEqual(-0.5);
      if (kinds < 3) continue;
      // 사람이 옮긴 자리는 정기 조회가 바꾸지 않는다.
      for (const to of [0, 60]) {
        await box.evaluate((el, y) => el.scrollTo(0, y), to);
        const place = await scroll();
        const count = reads;
        for (const state of ['hidden', 'visible'])
          await page.evaluate((value) => {
            Object.defineProperty(document, 'visibilityState', { configurable: true, value });
            document.dispatchEvent(new Event('visibilitychange', { bubbles: true }));
          }, state);
        await expect.poll(() => reads).toBeGreaterThan(count);
        await page.waitForTimeout(400);
        expect(await scroll()).toEqual(place);
      }
      await shot(page, `opened-${width}`);
      await page.setViewportSize({ width, height });
    }
  console.log('first line above the band', JSON.stringify(gaps));
});

test('이어 읽은 목록이 첫 목록과 맞지 않으면 첫 목록이 올 때까지 남은 수와 단추가 없고, 제목이 수를 말하면 접는 단추에 설명이 없다', async ({
  page,
}) => {
  let count = 21;
  let hold: Promise<void> | null = null;
  let release = () => {};
  const list = (n: number, next: number | null) => ({
    ...counted(n).passCopyIssues,
    waiting: n,
    items: Array.from({ length: Math.min(n, 20) }, (_, i) => left(i + 1)),
    next,
  });
  const project = await open(page, {
    status: async (_, answer) => {
      const body = list(count, count > 20 ? 20 : null);
      if (hold) await hold;
      await answer({
        passCopyWarning: COPY,
        omittedInspectionCount: 1,
        pendingInheritedReturns: 1,
        passCopyIssues: body,
      });
    },
  });
  await page.route(`**/api/v2/projects/${project}/operations-status/pass-copies?*`, (route) => {
    count = 20;
    hold = new Promise((resolve) => {
      release = resolve;
    });
    return route.fulfill({ json: servedCopies({ ...list(20, null), items: [] }) });
  });
  await page.goto(`/p/${project}/operate`);
  const title = warning(page).locator('b');
  await expect(title).toHaveText(withdrawal.project(21));
  const toggle = page.locator('.op-notice-toggle').filter({ hasText: /사본/ });
  expect(await toggle.getAttribute('aria-describedby')).toBeNull();
  await toggle.click();
  const next = page.getByRole('button', { name: '다음 목록 보기' });
  const rest = page.getByText(/^그 밖에 .*더 있습니다/);
  await expect(rest).toHaveText(overview.passCopy.more(1));
  await next.click();
  await expect(title).toHaveText(withdrawal.project(null));
  await expect(next).toHaveCount(0);
  await expect(rest).toHaveCount(0);
  await expect(page.locator('.pass-copies li')).toHaveCount(20);
  release();
  await expect(title).toHaveText(withdrawal.project(20));
  await expect(next).toHaveCount(0);
  await expect(rest).toHaveCount(0);
});
