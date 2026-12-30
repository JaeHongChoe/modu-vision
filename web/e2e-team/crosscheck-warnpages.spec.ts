import { randomBytes } from 'node:crypto';
import { expect, test, type Page } from '@playwright/test';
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
  const attach = async (tab: Page) => {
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
              total: 1,
              processed: 1,
              counts: state.written ? { NG: 1 } : { REVIEW: 1 },
              reviewCount: state.written ? 0 : 1,
              createdAt: '2026-12-20T12:00:00Z',
              folder: null,
              uploadedCount: 1,
              policyRevision: 'x',
              policy: null,
              ...(state.pending && {
                secondChecks: { pending: 1, agreed: 0, disagreed: 0, unmatched: 0 },
              }),
              ...(state.warned && both),
            },
          }),
    );
    await tab.route(url + '/photos?*', (route) =>
      route.fulfill({ json: { items: [photo()], total: 1, nextCursor: null } }),
    );
    await tab.route(url + '/photos/1/image*', (route) =>
      route.fulfill({ body: image, contentType: 'image/png' }),
    );
    await tab.route(url + '/photos/1/view', (route) => route.fulfill({ json: null }));
    await tab.route(url + '/photos/1/decision', (route) => {
      state.written = true;
      return route.fulfill({ json: { ...photo(), passCopyWarning: COPY } });
    });
    await tab.route(api + '/operations-status', (route) => {
      state.reads++;
      if (state.failures > 0) {
        state.failures--;
        return route.abort('failed');
      }
      return route.fulfill({
        json: { activeModelId: null, watches: [], lineKeys: [], failedAlerts: [], ...state.status },
      });
    });
    await tab.goto(path);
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
  return { project, row, state, attach, write };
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
  const seen = await warning(page).allTextContents();
  console.info('W3', { reads: state.reads, alerts: seen.length });
  test.fail(true, 'W3 새로 고친 검사는 사본 경고를 잊고 전체를 묻지도 않는다');
  expect(seen.join(''), '전체 조회 횟수 ' + state.reads).toContain(COPY);
});

test('W4 같은 검사를 보던 다른 탭에도 다른 검사의 사본 경고가 전해진다', async ({ page }) => {
  const { attach, write, row } = await inspectionPage(page);
  const other = await page.context().newPage();
  await attach(other);
  await attach(page);
  await write();
  await other.bringToFront();
  await other.waitForResponse((r) => r.url().endsWith('/inspections/' + 'a'.repeat(32)), {
    timeout: 25_000,
  });
  await expect(other.locator(row)).toContainText('불합격');
  await visibleBox(page, [COPY]);
  const seen = await warning(other).allTextContents();
  console.info('W4', { alerts: seen.length });
  test.fail(true, 'W4 먼저 연 탭은 검사 상세를 다시 읽어도 쓰기의 경고를 모른다');
  expect(seen.join('')).toContain(COPY);
});

test('W5 두 번째 확인 안내에 대기 사진의 경고가 접히지 않는다', async ({ page }) => {
  const { attach, state } = await inspectionPage(page);
  state.warned = state.pending = true;
  await attach(page);
  await visibleBox(page, [COPY, NOTICE]);
  const toggle = page.getByText(inspection.secondCheckList, { exact: true });
  await expect(toggle).toBeVisible();
  const mark = page.locator('.second-check-table').getByText(MARK);
  const visible = await mark.isVisible();
  if (!visible) await toggle.click();
  await expect(mark).toBeVisible();
  await visibleBox(page, [COPY, NOTICE]);
  test.fail(true, 'W5 대기 사진을 펼쳐야 사진 옆 표시를 처음 그린다');
  expect(visible).toBe(true);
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
      await attach(second);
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
  return { card, open, submit, again, notices, reads: () => reads, sends: () => sends };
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
  test.fail(true, 'W6 새 보고서를 기다리는 중에 이전 보고서의 승인 요청을 다시 보낼 수 있다');
  expect(sent).toBe(1);
});
