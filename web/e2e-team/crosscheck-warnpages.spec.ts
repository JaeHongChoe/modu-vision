import { randomBytes } from 'node:crypto';
import { expect, test, type Page } from '@playwright/test';
import { OPENED } from '../e2e-http/opened';
import { partImage } from '../e2e-http/images';
import { createFakeSetup } from '../src/api/fake/setup';
import { inspection, withdrawal } from '../src/messages';
import { upgradeComparison as M } from '../src/messages.adminSetup';
import { login, secondPerson, send } from './two-people';
import { COPY, MARK, NOTICE, warning } from './withdrawn';

test.use({ viewport: { width: 1366, height: 768 }, actionTimeout: 15_000 });
test.beforeEach(async ({ page }) => {
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
});

async function visibleBox(page: Page, lines: string[]) {
  const alert = warning(page).filter({ hasText: MARK });
  await expect(alert).toBeVisible();
  await expect(alert.locator('p')).toHaveText(lines);
  expect(await alert.locator('p').allTextContents()).toEqual(lines);
  await expect(alert.locator('a,button,summary,[tabindex],[role="button"]')).toHaveCount(0);
  expect(await alert.evaluate((el) => !!el.closest('details:not([open]),[hidden]'))).toBe(false);
  await alert.scrollIntoViewIfNeeded();
  await expect(alert).toBeInViewport({ ratio: 0.99 });
}

// 실제 로그인과 프로젝트 권한 위에서 검사와 운영 현황의 답 순서만 정한다.
async function inspectionPage(page: Page) {
  const created = await send(page, '/projects', 'POST', {
    name: '취소 확인 ' + randomBytes(4).toString('hex'),
    task: 'classification',
  });
  expect(created.status).toBe(201);
  const project: string = created.value.id;
  const id = 'a'.repeat(32);
  const api = '**/api/v2/projects/' + project;
  const url = api + '/inspections/' + id;
  const path = '/p/' + project + '/operate/inspect/' + id;
  const row = '[data-inspection-row="1"]';
  const state = {
    pending: false,
    missing: false,
    written: false,
    warned: false,
    failures: 0,
    reads: 0,
    hold: null as Promise<void> | null,
    waiting: [] as number[],
    flagged: [] as number[],
    requests: [] as number[],
    failCount: false,
    pauseCount: null as Promise<void> | null,
    revision: 0,
    status: { passCopyWarning: COPY } as object,
  };
  const both = { passCopyWarning: COPY, correctionWarning: NOTICE };
  const photo = () => ({
    id: 1,
    name: 'sample.png',
    verdict: state.written ? 'NG' : 'REVIEW',
    prediction: 'OK',
    confidence: 0.7,
    reason: 'low_confidence',
    decision: state.written ? 'NG' : null,
    decisionRevision: Number(state.written),
    reviewer: null,
    reviewedAt: null,
    ...(state.pending && { secondCheck: 'pending' }),
    ...(state.warned && both),
  });
  const image = partImage(201, true);
  const attach = async (tab: Page, linked = false) => {
    await tab.route(url, (route) =>
      state.missing
        ? route.fulfill({ status: 404, json: { code: 'not_found' } })
        : route.fulfill({
            json: {
              id,
              modelId: 'm',
              mode: 'inspection',
              classes: ['OK', 'NG'],
              state: 'completed',
              total: state.waiting.length ? 1001 : 1,
              processed: state.waiting.length ? 1001 : 1,
              secondCheckVersion: state.revision,
              counts: state.waiting.length
                ? { REVIEW: 1001 }
                : state.written
                  ? { NG: 1 }
                  : { REVIEW: 1 },
              reviewCount: state.waiting.length ? 1001 : state.written ? 0 : 1,
              createdAt: '2026-12-20T12:00:00Z',
              folder: null,
              uploadedCount: 1,
              policyRevision: 'x',
              policy: null,
              ...(state.pending && {
                secondChecks: {
                  pending: state.waiting.length || 1,
                  agreed: 0,
                  disagreed: 0,
                  unmatched: 0,
                },
              }),
              ...(state.warned && (state.waiting.length ? { passCopyWarning: COPY } : both)),
            },
          }),
    );
    await tab.route(url + '/photos?*', async (route) => {
      if (!state.waiting.length)
        return route.fulfill({ json: { items: [photo()], total: 1, nextCursor: null } });
      const params = new URL(route.request().url()).searchParams;
      const after = Number(params.get('after'));
      const pending = params.has('awaitingSecond');
      const limit = Number(params.get('limit') ?? 100);
      const ids = pending ? state.waiting : Array.from({ length: 1001 }, (_, i) => i + 1);
      if (pending) {
        state.requests.push(after);
        if (state.failCount) return route.abort('failed');
        if (state.pauseCount && after > 0) await state.pauseCount;
      }
      const rest = ids.filter((id) => id > after);
      const items = rest.slice(0, limit).map((id) => ({
        ...photo(),
        id,
        name: 'sample-' + id + '.png',
        decision: state.waiting.includes(id) ? 'OK' : null,
        secondCheck: state.waiting.includes(id) ? 'pending' : null,
        passCopyWarning: state.flagged.includes(id) ? COPY : null,
        correctionWarning: null,
      }));
      return route.fulfill({
        json: {
          items,
          total: ids.length,
          nextCursor: rest.length > limit ? items.at(-1)!.id : null,
        },
      });
    });
    await tab.route(url + '/photos/1/image*', (route) =>
      route.fulfill({ body: image, contentType: 'image/png' }),
    );
    await tab.route(url + '/photos/1/view', (route) => route.fulfill({ json: null }));
    await tab.route(url + '/photos/1/decision', (route) => {
      state.written = true;
      return route.fulfill({ json: { ...photo(), passCopyWarning: COPY } });
    });
    await tab.route(api + '/operations-status', async (route) => {
      const status = state.status;
      state.reads++;
      if (state.failures > 0) {
        state.failures--;
        return route.abort('failed');
      }
      if (state.hold) await state.hold;
      return route.fulfill({
        json: { activeModelId: null, watches: [], lineKeys: [], failedAlerts: [], ...status },
      });
    });
    if (linked)
      await tab.addInitScript(() =>
        history.replaceState({ usr: { review: true, photoId: '1' }, idx: 0, key: 'link' }, ''),
      );
    await tab.goto(path);
    if (linked) return;
    await expect(tab.locator(row)).toBeVisible();
  };
  const write = async () => {
    await page.locator(row).getByRole('button').first().click();
    await page
      .locator('.review')
      .getByRole('button', { name: '불합격으로 확정', exact: true })
      .click();
    await visibleBox(page, [COPY]);
    await expect.poll(() => state.reads).toBeGreaterThan(0);
    await page.keyboard.press('Escape');
    await expect(page.locator(row)).toBeVisible();
    await visibleBox(page, [COPY]);
  };
  return { project, row, state, attach, write, api, path };
}

test('다른 검사의 사본 경고는 화면 이동과 두 차례의 통신 실패, 유실을 지나 전체 확인까지 남는다', async ({
  page,
}) => {
  const { attach, state, write } = await inspectionPage(page);
  await attach(page);
  await write();
  state.failures = 100;
  const start = state.reads;
  await expect.poll(() => state.reads, { timeout: 45_000 }).toBeGreaterThanOrEqual(start + 2);
  await expect(page.getByText(withdrawal.readFailed)).toBeVisible();
  await visibleBox(page, [COPY]);
  state.failures = 0;
  state.status = { ledgerLoss: { hadAddress: true } };
  const next = state.reads;
  await expect.poll(() => state.reads, { timeout: 25_000 }).toBeGreaterThan(next);
  await visibleBox(page, [COPY]);
  state.status = {};
  await expect(warning(page)).toHaveCount(0, { timeout: 25_000 });
});

test('W3 다른 검사에 사본을 남긴 판정 뒤 새로 고쳐도 전체 확인 전에는 경고가 남는다', async ({
  page,
}) => {
  const { row, attach, state, write } = await inspectionPage(page);
  await attach(page);
  await write();
  state.reads = 0;
  await page.reload();
  await expect(page.locator(row)).toBeVisible();
  await expect(page.locator(row)).toContainText('불합격');
  await expect(warning(page)).toContainText(COPY);
  const seen = await warning(page).allTextContents();
  console.info('W3', { reads: state.reads, alerts: seen.length });
  expect(seen.join(''), '전체 조회 횟수 ' + state.reads).toContain(COPY);
});

test('W4 같은 검사를 보던 다른 탭에도 다른 검사의 사본 경고가 전해진다', async ({ page }) => {
  const { attach, write, row, state } = await inspectionPage(page);
  state.status = {};
  const other = await page.context().newPage();
  await attach(other);
  await attach(page);
  await expect(warning(other)).toHaveCount(0);
  state.status = { passCopyWarning: COPY };
  await write();
  await other.bringToFront();
  await other.waitForResponse((r) => r.url().endsWith('/inspections/' + 'a'.repeat(32)), {
    timeout: 25_000,
  });
  await expect(other.locator(row)).toContainText('불합격');
  await visibleBox(page, [COPY]);
  await expect(warning(other)).toContainText(COPY, { timeout: 20_000 });
  const seen = await warning(other).allTextContents();
  console.info('W4', { alerts: seen.length });
  expect(seen.join('')).toContain(COPY);
});

test('W5 두 번째 확인 안내에 대기 사진의 경고가 접히지 않는다', async ({ page }) => {
  const { attach, state } = await inspectionPage(page);
  state.warned = state.pending = true;
  await attach(page);
  await visibleBox(page, [COPY, NOTICE]);
  const toggle = page.locator('summary').filter({ hasText: inspection.secondCheckList });
  await expect(toggle).toBeVisible();
  const mark = page.locator('.second-check-table').getByText(MARK);
  await expect(toggle).toContainText(withdrawal.among(1));
  await expect(mark).toHaveCount(0);
  await toggle.click();
  await expect(mark).toBeVisible();
  await visibleBox(page, [COPY, NOTICE]);
});

test('읽던 검사를 찾을 수 없어도 경고 두 줄은 그대로 남는다', async ({ page }) => {
  const { attach, state } = await inspectionPage(page);
  state.warned = true;
  await attach(page);
  await visibleBox(page, [COPY, NOTICE]);
  state.missing = true;
  await expect(page.getByText(inspection.runNotFound)).toBeVisible({ timeout: 25_000 });
  await visibleBox(page, [COPY, NOTICE]);
});

for (const role of ['inspector', 'viewer'])
  test(role + ' 권한의 검사와 사진에 경고 두 줄이 펼쳐져 있다', async ({ page, browser }) => {
    const { attach, state, row, project } = await inspectionPage(page);
    const { second, context, userId } = await secondPerson(page, browser);
    try {
      const granted = await send(page, '/projects/' + project + '/access/assignment', 'PUT', {
        role,
        userId,
      });
      expect(granted.status).toBe(200);
      state.warned = true;
      const live = await send(second, '/projects/' + project + '/operations-status');
      expect(live.status).toBe(200);
      expect(live.value.passCopyWarning ?? null).toBeNull();
      state.status = { ...live.value, ...{ passCopyWarning: COPY, correctionWarning: NOTICE } };
      await attach(second);
      await expect(second.getByText(withdrawal.waiting)).toHaveCount(0);
      await visibleBox(second, [COPY, NOTICE]);
      await expect(second.locator(row).getByText(MARK)).toBeVisible();
      await second.locator(row).getByRole('button').first().click();
      await expect(second.locator(row)).toHaveCount(0);
      await visibleBox(second, [COPY, NOTICE]);
      await expect(second.locator('.pill', { hasText: MARK })).toBeVisible();
    } finally {
      await context.close();
    }
  });

function gate() {
  let release!: () => void;
  const wait = new Promise<void>((resolve) => {
    release = resolve;
  });
  return { wait, release };
}

const failRead = new WeakSet<Page>();
async function upgrade(page: Page, count: number | null | undefined, retry = false) {
  const setup = createFakeSetup({
    speedUp: 1000,
    noPretrained: false,
    diskFull: false,
    team: true,
    upgradeBlocked: true,
    operating: () => [{ projectId: 'p', projectName: '검사', modelId: 'm' }],
  });
  const data = await setup.getUpgradeComparisons();
  const latest = data.reports[0]!;
  const model = latest.models[0]!;
  const notices = Array.from({ length: count ?? 0 }, (_, i) =>
    [String(i + 1), '변경 사항을 확인하십시오. '.repeat(9), '가'.repeat(90), '끝'].join(' '),
  );
  if (count === undefined) delete latest.notices;
  else Object.assign(latest, { notices: count === null ? null : notices });
  if (count === null) model.heldCandidates = null;
  else delete model.heldCandidates;
  const first = gate();
  const again = gate();
  let reads = 0;
  let sends = 0;
  const url = '**/api/v2/server/upgrade-comparisons';
  await page.route(url, async (route) => {
    await (++reads === 1 ? first : again).wait;
    if (failRead.has(page)) return route.abort('failed');
    await route.fulfill({ json: data });
  });
  await page.route(url + '/*/approval', async (route) => {
    if (++sends === 1 && retry) {
      await route.fulfill({ status: 409, json: { code: 'revision_conflict' } });
      return;
    }
    const { reason, password } = route.request().postDataJSON();
    await route.fulfill({
      json: await setup.approveUpgradeComparison(latest.id, reason, password),
    });
  });
  const card = page.getByRole('region', { name: M.title });
  const open = card.getByRole('button', { name: M.approve });
  const submit = card.getByRole('button', { name: M.submit, exact: true });
  await page.goto('/admin/upgrade');
  await expect.poll(() => reads).toBe(1);
  await expect(card.getByText(M.loading)).toBeVisible();
  await expect(open.or(submit)).toHaveCount(0);
  first.release();
  await expect(open).toBeVisible();
  return { card, open, submit, again, notices, data, reads: () => reads, sends: () => sends };
}

for (const count of [undefined, null, 0, 3, 30, 120])
  test(
    '업데이트 점검 안내 ' + String(count) + '줄과 합격 후보 기록, 승인까지 확인한다',
    async ({ page }) => {
      const { card, open, submit, notices } = await upgrade(page, count);
      await expect(card.getByRole('heading', { name: M.noticesTitle })).toHaveCount(count ? 1 : 0);
      await expect(card).toContainText('그중 합격 후보 기록 없음');
      await expect(card).not.toContainText('그중 합격 후보 0장');
      const list = card.locator('.upgrade-notices');
      expect(await list.locator('li').allTextContents()).toEqual(notices);
      if (count) {
        const last = (await list.locator('li').last().boundingBox())!;
        expect(last.y + last.height).toBeLessThanOrEqual((await open.boundingBox())!.y);
        expect(
          await list.evaluate((ul) => {
            const all = [ul, ...ul.querySelectorAll('li')];
            return all.every((el) => {
              const css = getComputedStyle(el);
              return (
                el.clientHeight > 0 &&
                css.visibility === 'visible' &&
                el.scrollHeight <= el.clientHeight &&
                el.scrollWidth <= el.clientWidth &&
                css.overflowY === 'visible'
              );
            });
          }),
        ).toBe(true);
      }
      await open.click();
      for (const [label, value] of [
        [M.reason, '바뀌는 점을 모두 확인했습니다.'],
        [M.password, '입력 시험'],
      ] as const) {
        const field = card.getByLabel(label);
        await field.fill(value);
        await expect(field).toBeInViewport();
      }
      await submit.evaluate((button) => button.scrollIntoView({ block: 'center' }));
      await expect(submit).toBeInViewport({ ratio: 0.99 });
      await submit.click();
      await expect(card.getByText(M.approved)).toBeVisible();
    },
  );

test('W6 승인이 거절되어 보고서를 다시 읽는 동안에는 승인 요청을 보낼 수 없다', async ({
  page,
}) => {
  const { card, open, submit, again, reads, sends } = await upgrade(page, 3, true);
  await open.click();
  await card.getByLabel(M.reason).fill('바뀌는 점을 모두 확인했습니다.');
  await card.getByLabel(M.password).fill('첫 입력');
  await submit.click();
  await expect.poll(reads).toBe(2);
  expect(sends()).toBe(1);
  const password = card.getByLabel(M.password);
  if ((await password.isVisible()) && (await password.isEditable()))
    await password.fill('다시 입력');
  if ((await submit.isVisible()) && (await submit.isEnabled())) {
    await submit.click();
    await expect(card.getByText(M.approved)).toBeVisible();
  }
  const sent = sends();
  console.info('W6', { sent });
  again.release();
  expect(sent).toBe(1);
});

const visibility = (page: Page, value: string) =>
  page.evaluate((state) => {
    Object.defineProperty(document, 'visibilityState', { configurable: true, value: state });
    document.dispatchEvent(new Event('visibilitychange', { bubbles: true }));
  }, value);

test('사진 한 장으로 연결하면 프로젝트의 첫 답 전에 사진과 단추가 보이고 실패 뒤 복구된다', async ({
  page,
}) => {
  const { state, attach } = await inspectionPage(page);
  const paused = gate();
  state.hold = paused.wait;
  await attach(page, true);
  await expect(page.getByText(withdrawal.waiting)).toHaveCount(1);
  await expect(page.locator('.review .review-image img').first()).toBeVisible();
  await expect(page.getByRole('button', { name: '불합격으로 확정', exact: true })).toBeEnabled();
  await expect(warning(page)).toHaveCount(0);
  paused.release();
  await visibleBox(page, [COPY]);
  state.failures = 1;
  await visibility(page, 'hidden');
  await visibility(page, 'visible');
  await expect(page.getByText(withdrawal.readFailed)).toHaveCount(1);
  await visibleBox(page, [COPY]);
  state.status = {};
  await page.locator('[data-withdrawal]').getByRole('button', { name: '다시 시도' }).click();
  await expect(page.locator('[data-withdrawal]')).toHaveCount(0);
});

test('삭제한 프로젝트의 주소에서는 판정과 확인 중 안내를 보이지 않는다', async ({ page }) => {
  const { path, api } = await inspectionPage(page);
  await page.route(api, (route) =>
    route.fulfill({
      status: 404,
      json: { code: 'not_found', message: '프로젝트를 찾을 수 없습니다.' },
    }),
  );
  await page.goto(path);
  await expect(page.getByText('프로젝트를 찾을 수 없습니다.').first()).toBeVisible();
  await expect(page.locator('[data-inspection-row],.withdrawal-wait,.review')).toHaveCount(0);
});

test('W7 운영 기록과 관리자 기록에서 판정을 읽을 때 프로젝트의 취소 경고도 보인다', async ({
  page,
}) => {
  const { project, api } = await inspectionPage(page);
  const saved = {
    decisionId: 'a'.repeat(32) + '-1',
    source: 'run',
    project,
    name: 'sample.png',
    time: '2026-12-20T12:00:00Z',
    verdict: '불합격',
    reasons: [],
    regions: [],
    overrideHistory: [],
  };
  await page.route(api + '/decisions?*', (route) =>
    route.fulfill({ json: { items: [saved], nextCursor: null } }),
  );
  let reads = 0;
  await page.route(api + '/operations-status', (route) => {
    reads++;
    return route.fulfill({
      json: {
        activeModelId: null,
        watches: [],
        lineKeys: [],
        failedAlerts: [],
        passCopyWarning: COPY,
      },
    });
  });
  const seen = [];
  for (const path of [
    '/p/' + project + '/operate/records',
    '/admin/decisions?project=' + project,
  ]) {
    await page.goto(path);
    await expect(page.locator('.decision-table tbody')).toContainText('불합격');
    await page.waitForTimeout(300);
    seen.push(await page.getByText(COPY).isVisible());
  }
  test.fail(true, 'W7 결정 기록의 두 경로 모두 프로젝트의 경고를 읽지 않는다');
  expect(seen, '전체 조회 횟수 ' + reads).toEqual([true, true]);
});

test('보이는 탭은 15초에, 가려진 탭은 다시 보일 때 전체를 읽는다', async ({ page }) => {
  const { state, attach } = await inspectionPage(page);
  state.status = {};
  await page.clock.install();
  await attach(page);
  await expect(page.locator('.withdrawal-wait')).toHaveCount(0);
  expect(state.reads).toBe(1);
  state.status = { passCopyWarning: COPY };
  await page.clock.fastForward(15_000);
  await visibleBox(page, [COPY]);
  expect(state.reads).toBe(2);
  await visibility(page, 'hidden');
  for (let i = 0; i < 4; i++) await page.clock.fastForward(15_000);
  expect(state.reads).toBe(2);
  state.status = {};
  await visibility(page, 'visible');
  await expect(warning(page)).toHaveCount(0);
  expect(state.reads).toBe(3);
});

test('W8 가려지기 전 조회가 아직 끝나지 않았어도 다시 보인 뒤의 답을 확인한다', async ({
  page,
}) => {
  const { state, attach } = await inspectionPage(page);
  const paused = gate();
  state.status = {};
  state.hold = paused.wait;
  await page.clock.install();
  await attach(page);
  await expect(page.getByText(withdrawal.waiting)).toBeVisible();
  await visibility(page, 'hidden');
  await page.clock.fastForward(30_000);
  state.status = { passCopyWarning: COPY };
  state.hold = null;
  await visibility(page, 'visible');
  paused.release();
  await expect(page.locator('.withdrawal-wait')).toHaveCount(0);
  await page.waitForTimeout(500);
  const early = await page.getByText(COPY).isVisible();
  await page.clock.fastForward(15_000);
  await visibleBox(page, [COPY]);
  test.fail(true, 'W8 다시 보일 때 오래된 요청과 합쳐져 새 조회가 다음 간격까지 없다');
  expect(early).toBe(true);
});

const heading = (page: Page) =>
  page.locator('summary').filter({ hasText: inspection.secondCheckList });

test('W9 대기 사진 천 장을 셀 때 첫 15초 안에 대기 목록은 한 쪽만 읽는다', async ({ page }) => {
  const { state, attach } = await inspectionPage(page);
  state.pending = state.warned = true;
  state.waiting = Array.from({ length: 1000 }, (_, i) => i + 1);
  state.flagged = [1, 1000, 1001];
  const pause = gate();
  state.pauseCount = pause.wait;
  await attach(page);
  const summary = heading(page);
  await expect(summary).toBeVisible();
  await expect.poll(() => state.requests.length).toBeGreaterThan(0);
  await expect(summary).not.toContainText(MARK);
  pause.release();
  await page.waitForTimeout(2800);
  const pages = [...state.requests];
  if (pages.length > 1) {
    await expect(summary).toContainText(withdrawal.among(2));
    expect(state.requests).toEqual(Array.from({ length: 10 }, (_, i) => i * 100));
  }
  test.fail(true, 'W9 100장씩 열 쪽을 한 주기에 모두 요청한다');
  expect(pages).toEqual([0]);
});

test('W10 대기 사진이 늘어 새로 세는 중에 이전의 작은 수를 완료된 수처럼 보이지 않는다', async ({
  page,
}) => {
  const { state, attach } = await inspectionPage(page);
  state.pending = state.warned = true;
  state.waiting = Array.from({ length: 100 }, (_, i) => i + 1);
  state.flagged = [1, 101];
  await page.clock.install();
  await attach(page);
  const summary = heading(page);
  await expect(summary).toContainText(withdrawal.among(1));
  const pause = gate();
  state.pauseCount = pause.wait;
  state.waiting.push(101);
  state.revision++;
  await page.clock.fastForward(10_000);
  await expect.poll(() => state.requests.includes(100)).toBe(true);
  const during = await summary.innerText();
  pause.release();
  await expect(summary).toContainText(withdrawal.among(2));
  state.waiting.shift();
  state.revision++;
  await page.clock.fastForward(10_000);
  await expect(summary).toContainText(withdrawal.among(1));
  state.failCount = true;
  await page.clock.fastForward(15_000);
  await expect(summary).toContainText(withdrawal.amongFailed);
  await expect(summary).not.toContainText(withdrawal.among(1));
  state.failCount = false;
  state.waiting.pop();
  state.revision++;
  await page.clock.fastForward(10_000);
  await expect(summary).not.toContainText(withdrawal.amongFailed);
  await expect(summary).not.toContainText(MARK);
  await visibleBox(page, [COPY]);
  test.fail(true, 'W10 새 대기 목록을 받기 전에 이전 1장을 그대로 표시한다');
  expect(during.includes(withdrawal.among(1)) && !/확인 중|세는 중|있습니다/.test(during)).toBe(
    false,
  );
});

test(
  'W11 경고 없는 라인 사진에서는 대기열보다 빨리 운영 현황을 반복 조회하지 않는다',
  { tag: OPENED },
  async ({ page }) => {
    const { project, api } = await inspectionPage(page);
    let reads = 0;
    let queue = 0;
    await page.clock.install();
    await page.route(api + '/operations-status', (route) => {
      reads++;
      return route.fulfill({
        json: { activeModelId: null, watches: [], lineKeys: [], failedAlerts: [] },
      });
    });
    page.on('request', (r) => {
      if (r.url().includes('/review?') && r.url().includes('kind=line')) queue++;
    });
    await page.goto('/p/' + project + '/operate/inspect/line/d');
    await expect.poll(() => reads).toBe(1);
    await expect.poll(() => queue).toBeGreaterThan(0);
    await expect(page.locator('.withdrawal-wait')).toHaveCount(0);
    const before = queue;
    await page.clock.fastForward(16_000);
    await page.waitForTimeout(300);
    expect(queue).toBe(before);
    test.fail(true, 'W11 30초 간격인 라인 대기열보다 운영 현황을 두 배 자주 읽는다');
    expect(reads).toBe(1);
  },
);

for (const outcome of ['같은 보고서', '다른 보고서', '조회 실패', '승인된 다른 보고서']) {
  test(
    (outcome === '승인된 다른 보고서' ? 'W12 ' : '') + '승인 두 번 누름과 거절 뒤 ' + outcome,
    async ({ page }) => {
      const { card, open, submit, again, data, reads, sends } = await upgrade(page, 3, true);
      const reason = card.getByLabel(M.reason);
      const password = card.getByLabel(M.password);
      const text = '판정 변화를 모두 확인했습니다.';
      await open.click();
      await reason.fill(text);
      await password.fill('시험');
      await submit.dblclick();
      await expect.poll(reads).toBe(2);
      await expect(card.getByText(M.rereading)).toHaveCount(1);
      expect(sends()).toBe(1);
      await password.fill('재입력');
      await expect(submit).toBeDisabled();
      if (outcome.includes('다른')) {
        const next = {
          ...structuredClone(data.reports[0]!),
          id: 'later',
          notices: ['새 비교 결과입니다.'],
        };
        if (outcome === '승인된 다른 보고서')
          Object.assign(next, { approval: { at: next.at, by: '관리자', reason: text } });
        data.reports.unshift(next);
      }
      if (outcome === '조회 실패') failRead.add(page);
      again.release();
      if (outcome === '조회 실패') {
        await expect(card.getByText(M.notReread)).toHaveCount(1);
        await expect(reason).toHaveValue(text);
        await expect(submit).toBeDisabled();
      } else if (outcome === '같은 보고서') {
        await expect(submit).toBeEnabled();
        await expect(reason).toHaveValue(text);
        await expect(card.getByText(M.reportChanged)).toHaveCount(0);
      } else {
        await expect(card.getByText('새 비교 결과입니다.')).toBeVisible();
        if (outcome === '승인된 다른 보고서') {
          await expect(submit).toHaveCount(0);
          await expect(card.getByText(M.approved)).toBeVisible();
          const changed = await card.getByText(M.reportChanged).count();
          test.fail(true, 'W12 새 보고서가 이미 승인되었으면 보고서 교체를 알리지 않는다');
          expect(changed).toBe(1);
        } else {
          await expect(card.getByText(M.reportChanged)).toBeFocused();
          await expect(reason).toHaveValue('');
          await expect(password).toBeEmpty();
          await expect(submit).toBeDisabled();
        }
      }
    },
  );
}
