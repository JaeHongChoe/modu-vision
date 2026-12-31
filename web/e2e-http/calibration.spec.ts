import { expect, test, type Page } from '@playwright/test';
import { readFile } from 'node:fs/promises';
import { join } from 'node:path';
import type { Calibration, RoutingForecast } from '../src/api/generated';
import { partImage } from './images';
import { OPENED } from './opened';
import { api, call, expectLedgerName, fixture, trainFast, upload } from './site-helpers';

// 진짜 백엔드의 첫날 기준 맞춤: 사람이 확인한 현장 사진 270장(calibration_fixture)으로 맞춘 기준을 보고,
// 사유와 함께 적용하고, 지정 이력에서 확인하고, 되돌린다. 확인 없이 불합격되는 양품은 줄고, 합격 후보가 되는 불량은 0장이다.

const seed = async (
  option?:
    | '--hold'
    | '--good'
    | '--perfect'
    | '--conflict'
    | '--deleted-review'
    | '--waiting-review'
    | '--caught'
    | '--one-pass',
  paused = false,
) =>
  JSON.parse(
    await fixture(
      'calibration_fixture',
      ...(option ? [option] : []),
      ...(paused ? ['--paused'] : []),
    ),
  ) as { project: string; model: string };

test('결정 기록에서 연결이 끊겨도 같은 순서와 쪽으로 다시 불러온다', async ({ page }) => {
  const { project } = await seed();
  await page.goto(`/p/${project}/operate/records`);
  const rows = page.locator('.decision-table tbody tr');
  await expect(page.locator('.decision-position')).toContainText('최신 기록부터');
  await expect(rows.first()).toContainText('line-0269.png');
  await page.getByRole('button', { name: '오래된 순으로 보기' }).click();
  await expect(page.locator('.decision-position')).toContainText('오래된 기록부터');
  await expect(rows.first()).toContainText('line-0000.png');
  await page.getByRole('button', { name: '최신순으로 보기' }).click();
  await expect(rows.first()).toContainText('line-0269.png');
  const next = page.getByRole('button', { name: '다음', exact: true });
  await next.click();
  await expect(rows.first()).toContainText('line-0219.png');
  const after = new RegExp(`/api/v2/projects/${project}/decisions[?].*after=`);
  await page.route(after, (route) => route.abort());
  await next.click();
  const retry = page.getByRole('button', { name: '3쪽 다시 불러오기' });
  await expect(retry).toBeFocused();
  await expect(rows).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'CSV로 내려받기' })).toBeDisabled();
  await page.unroute(after);
  await retry.click();
  await expect(rows.first()).toContainText('line-0169.png');
  await expect(page.locator('.decision-position')).toBeFocused();
  await expect(page.locator('.decision-position')).toContainText(
    '3쪽 · 이 쪽 50건 · 최신 기록부터',
  );
  const pending = page.waitForEvent('download');
  await page.getByRole('button', { name: 'CSV로 내려받기' }).click();
  const saved = await pending;
  const { name } = await api<{ name: string }>(`/projects/${project}`);
  expectLedgerName(saved.suggestedFilename(), name, 'csv');
  const csv = (await readFile(await saved.path(), 'utf8')).trim().split(/\r?\n/);
  expect(csv).toHaveLength(271);
  expect(csv[1]).toContain('line-0269.png');
  expect(csv.at(-1)).toContain('line-0000.png');
});

async function noSideScroll(page: Page) {
  const overflow = await page.evaluate(
    () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
  );
  expect(overflow).toBeLessThanOrEqual(1);
}

test('첫날 기준 맞춤: 확인한 현장 사진으로 맞춘 기준을 사유와 함께 적용하고 되돌린다', async ({
  page,
  request,
}) => {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const { project, model } = await seed();
  const shown = (await (
    await request.get(`/api/v2/projects/${project}/models/${model}/calibration`)
  ).json()) as Calibration;
  expect(shown.ready).toBe(true);
  expect(shown.proposed?.passCutoff).toBe(shown.current?.passCutoff);
  expect(shown.after?.held.goodRejected).toBeLessThan(shown.before!.held.goodRejected);
  expect(shown.after?.held.defectPassCandidates).toBe(0);

  for (const [width, theme] of [
    [1366, 'light'],
    [1920, 'dark'],
  ] as const) {
    await page.setViewportSize({ width, height: 1000 });
    await page.emulateMedia({ colorScheme: theme });
    await page.goto(`/p/${project}/operate/model`);
    // 가끔 쓰는 두 화면(기준 맞춤과 가속)은 ‘고급 설정’에 접혀 있다
    await page.locator('summary').filter({ hasText: '고급 설정' }).click();
    await page.getByRole('link', { name: '첫날 기준 맞춤' }).first().click();
    await expect(page.getByRole('heading', { level: 1, name: '첫날 기준 맞춤' })).toBeVisible();
    await expect(page.getByText('270장 / 최소 100장')).toBeVisible();
    const sample = page.getByRole('region', { name: '불합격 표본 확인' });
    await expect(sample).toContainText('100%이면 모두 확인');
    await expect(sample).not.toContainText(/마지막 기준 맞춤 뒤|이후 접수분/);
    await expect(page.getByText(/마지막으로 확정한 판정만 한 번/)).toBeVisible();
    const settings = page.locator('section[aria-labelledby="calibration-setting"]');
    await expect(settings).toContainText('판정 기준(양품 확신도)');
    await expect(settings.getByRole('row', { name: /판정 기준/ })).toContainText('98%');
    await expect(settings).toContainText('학습 때 정한 판정 기준');
    const compare = page.getByTestId('calibration-compare');
    // 자동 합격을 열지 않는 서버는 연 뒤의 수를 보내지 않으므로 그 줄이 없다
    await expect(compare).not.toContainText('자동 합격 허용');
    await expect(
      page.getByText(/기준을 맞춰도 자동 합격 보류나 중지는 해제되지 않습니다/),
    ).toBeVisible();
    await expect(compare).toContainText('확인 없이 불합격되는 양품');
    await expect(compare.getByRole('row', { name: /확인 없이 불합격되는 양품/ })).toContainText(
      `${shown.before!.held.goodRejected}장`,
    );
    await expect(compare.getByRole('row', { name: /합격 후보가 되는 불량/ })).toContainText('0장');
    const flagged = compare.getByRole('row', { name: /불합격 후보 중 양품 비율/ });
    await expect(flagged).toContainText('30장 / 70장 (42.9%)');
    await expect(flagged).toContainText('2장 / 42장 (4.8%)');
    await expect(compare.getByRole('row', { name: /전체 양품 중/ })).toContainText(
      '30장 / 230장 (13%)',
    );
    await expect(compare.getByRole('row', { name: /확인 없이 불합격되는 양품/ })).toContainText(
      '후보 30장 중 약 28.5장',
    );
    await expect(compare.locator('.defect-risk')).toHaveCount(0);
    // 재검 비율로 다시 학습을 권하는 말은 자동 합격을 연 뒤의 수에 기댄다. 열지 않는 서버는 권하지 않고 화면도 말하지 않는다
    expect(shown.suggestRetrain).toBe(false);
    await expect(page.getByText('다시 학습 권고')).toHaveCount(0);
    await noSideScroll(page);
    if (process.env.MV_CAPTURE_DIR)
      await page.screenshot({
        path: join(process.env.MV_CAPTURE_DIR, `http-calibration-${theme}-${width}.png`),
        fullPage: true,
      });
  }

  await page.getByRole('button', { name: '맞춘 기준 적용' }).click();
  await expect(page.getByText('사유를 입력하십시오.')).toBeVisible();
  await page.getByLabel('사유').first().fill('첫 묶음 270장을 모두 확인했습니다.');
  await page.getByRole('button', { name: '맞춘 기준 적용' }).click();
  await expect(page.getByText('맞춘 기준을 적용했습니다.')).toBeVisible();
  await expect(page.getByText('지금 기준이 확인한 사진에 맞습니다.')).toBeVisible();
  const history = page
    .getByRole('region', { name: '기준 맞춤 이력' })
    .or(page.locator('section', { has: page.getByRole('heading', { name: '기준 맞춤 이력' }) }));
  await expect(history.first()).toContainText('첫 묶음 270장을 모두 확인했습니다.');
  await expect(page.getByRole('region', { name: '불합격 표본 확인' })).toContainText(
    /\d\d:\d\d:\d\d 이후 접수분/,
  );

  await page.goto(`/p/${project}/operate/model`);
  await expect(page.getByRole('heading', { name: '기준 맞춤 이력' })).toBeVisible();
  await expect(page.getByText('첫 묶음 270장을 모두 확인했습니다.')).toBeVisible();

  await page.goto(`/p/${project}/operate/model/calibration`);
  await page.getByRole('button', { name: '이전 기준으로 되돌리기' }).click();
  await expect(page.getByText('사유를 입력하십시오.')).toBeVisible();
  await page.getByLabel('사유').last().fill('현장 확인 후 이전 기준으로 되돌립니다.');
  await page.getByRole('button', { name: '이전 기준으로 되돌리기' }).click();
  await expect(page.getByText('이전 기준으로 되돌렸습니다.')).toBeVisible();
  const after = (await (
    await request.get(`/api/v2/projects/${project}/models/${model}/calibration`)
  ).json()) as Calibration;
  expect(after.current).toEqual(shown.current);
  expect(after.history[0]?.after).toEqual(shown.current);
  await expect(history.first()).toContainText('→ 판정 기준 98% · 불합격 기준 60%');
  await expect(page.getByText('맞춘 기준을 적용했습니다.')).toHaveCount(0);
  await expect(page.getByText('사유를 입력하십시오.')).toHaveCount(0);
  expect(after.history.map((h) => h.action)).toEqual(['rollback', 'apply']);
  expect(errors).toEqual([]);
});

test('분류 모델에는 자동 합격 예외가 없고 기준 맞춤과 되돌리기도 예외를 만들지 않는다', async ({
  page,
}) => {
  // 불량을 놓칠 위험이 목표 이내라고 확인되지 않은 분류 모델은 담당자가 허용해도 합격시키지 않는다.
  // 저장돼 있던 예외를 기준 맞춤과 되돌리기가 해제하는 경로는 백엔드 시험이 다룬다.
  const { project, model } = await seed('--caught');
  const base = `/projects/${project}`;
  const status = async () =>
    (
      await api<{ passCriterion: { ruleRevision: number; exceptionEnabled: boolean } }>(
        base + '/operations-status',
      )
    ).passCriterion;
  const refuse = async () => {
    const current = await status();
    const refused = await call<{ code: string }>(base + '/pass-criterion', {
      method: 'PUT',
      json: {
        expectedModelId: model,
        allowException: true,
        expectedRevision: (
          await api<{ passCriterionRevision: string }>(base + '/operations-status')
        ).passCriterionRevision,
        confirmation: '자동 합격 예외 허용',
        expectedRuleRevision: current.ruleRevision,
        reason: '현재 판정 기준을 확인했습니다.',
      },
    });
    expect(refused.status).toBe(409);
    expect(refused.body.code).toBe('exception_miss_bound_exceeded');
    expect((await status()).exceptionEnabled).toBe(false);
    await page.goto(`/p/${project}/operate/model/calibration`);
    await expect(page.getByText(/기준을 바꾸면 현재 자동 합격 예외가 해제됩니다/)).toHaveCount(0);
    return current.ruleRevision;
  };
  const first = await refuse();
  await page.getByLabel('사유').first().fill('첫 묶음을 확인했습니다.');
  await page.getByRole('button', { name: '맞춘 기준 적용' }).click();
  await expect(page.getByText('맞춘 기준을 적용했습니다.')).toBeVisible();
  expect((await status()).ruleRevision).toBeGreaterThan(first);
  const second = await refuse();
  await page.getByLabel('사유').last().fill('이전 기준으로 되돌립니다.');
  await page.getByRole('button', { name: '이전 기준으로 되돌리기' }).click();
  await expect(page.getByText('이전 기준으로 되돌렸습니다.')).toBeVisible();
  const current = await status();
  expect(current.ruleRevision).toBeGreaterThan(second);
  expect(current.exceptionEnabled).toBe(false);
});

test('같은 사진의 판정을 시간순으로 가릴 수 없으면 적용을 보류하고 검사 기록으로 안내한다', async ({
  page,
}) => {
  const { project } = await seed('--conflict');
  await page.goto(`/p/${project}/operate/model/calibration`);
  await expect(page.getByText('269장 / 최소 100장')).toBeVisible();
  await expect(page.getByText(/같은 사진에서 마지막 판정을 확인할 수 없습니다/)).toBeVisible();
  await expect(page.getByText(/확인할 사진 1장 · 사진마다/)).toBeVisible();
  const rows = page.getByRole('listitem').filter({ hasText: 'repeat.png' });
  await expect(rows).toHaveCount(1);
  await expect(rows).toContainText('line-0000.png');
  await expect(rows).toContainText('불합격 확정');
  await expect(rows.getByText(/^합격 확정 · \d{4}-/)).toBeVisible();
  await expect(rows.getByText(/모델 예측 ‘OK’ · 확신도 99.00%/)).toHaveCount(2);
  const record = rows.getByRole('link', { name: '이름으로 기록 찾기' }).first();
  await expect(record).toHaveAttribute('href', `/p/${project}/operate/records?q=repeat.png`);
  await record.click();
  await expect(page).toHaveURL(/\/operate\/records\?q=repeat\.png$/);
  await expect(page.getByRole('row').filter({ hasText: 'repeat.png' })).toContainText('불합격');
  await page.goBack();
  await expect(page.getByText('269장 / 최소 100장')).toBeVisible();
  await expect(page.getByText(/기준을 맞추려면 모델이 불량으로 본 사진 0장/)).toHaveCount(0);
  await expect(page.getByRole('button', { name: '맞춘 기준 적용' })).toHaveCount(0);
  await expect(page.getByTestId('calibration-compare')).toHaveCount(0);
  await noSideScroll(page);
  await page.getByRole('link', { name: '검사 기록 열기', exact: true }).click();
  await expect(page).toHaveURL(/\/operate\/inspect$/);
});

test('자동 불합격을 중지하면 오늘과 폴더·실시간 검사에서 알리고, 기준 복원 뒤에는 알림을 지운다', async ({
  page,
}) => {
  const { project } = await seed('--hold');
  const calibration = `/p/${project}/operate/model/calibration`;
  await page.goto(calibration);
  await expect(page.getByText(/어느 기준에서도 불합격 후보 중 양품 비율/)).toBeVisible();
  await page.getByLabel('사유').first().fill('양품 과검출로 자동 불합격을 중지합니다.');
  await page.getByRole('button', { name: '맞춘 기준 적용' }).click();
  await expect(page.getByTestId('reject-safety-notice')).toContainText('자동 불합격 중지');
  await page.goto('/');
  const alert = page.locator('.held-note').filter({ hasText: '자동 불합격 중지' });
  await expect(alert).toContainText('불합격 후보도 모두 사람이 확인합니다.');
  await alert.getByRole('link', { name: '운영 현황 보기' }).click();
  await expect(page.getByTestId('reject-safety-notice')).toContainText('기준 다시 맞추기');
  await page.getByRole('link', { name: '검사', exact: true }).click();
  await expect(alert).toBeVisible();
  await page.getByRole('button', { name: '실시간 검사 시작하기' }).click();
  await expect(alert).toBeVisible();
  await page.goto(calibration);
  await page.getByLabel('사유').last().fill('이전 기준 복원 검증');
  await page.getByRole('button', { name: '이전 기준으로 되돌리기' }).click();
  await expect(page.getByText(/이전 기준으로 되돌렸습니다/)).toBeVisible();
  await page.goto(`/p/${project}/operate/inspect`);
  await expect(page.getByRole('button', { name: '실시간 검사 시작하기' })).toBeVisible();
  await expect(alert).toHaveCount(0);
});

test('재검 예상량을 기다리는 중과 연결 실패를 구별하며 같은 화면에서 다시 시도한다', async ({
  page,
}) => {
  const { project, model } = await seed();
  let modelsReady!: () => void;
  const delayedModels = new Promise<void>((resolve) => {
    modelsReady = resolve;
  });
  await page.route(/\/projects\/[^/]+\/models(?:\?|$)/, async (route) => {
    await delayedModels;
    await route.continue();
  });
  let fail!: () => void;
  const waiting = new Promise<void>((resolve) => {
    fail = resolve;
  });
  await page.route(
    '**/routing-forecast',
    async (route) => {
      await waiting;
      await route.abort('connectionreset');
    },
    { times: 1 },
  );
  await page.goto(`/p/${project}/result`);
  const capture = async (state: string) => {
    if (process.env.MV_CAPTURE_DIR)
      await page.screenshot({
        path: join(process.env.MV_CAPTURE_DIR, `http-forecast-${state}.png`),
      });
  };
  const strip = page.locator('[data-figure="review"]');
  const card = page.getByRole('region', { name: '자동 합격' });
  const details = card.getByRole('button', { name: /근거 보기/ });
  await expect(strip).toContainText('재검 예상량을 계산하는 중');
  const line = page.locator('.result-title');
  const number = '번호 ' + model.replace(/^job_browser_saved_/, '').slice(0, 6);
  await expect(line).toContainText(number);
  await expect(line).toContainText('모델의 이름을 확인하는 중');
  // 단추를 누르려고 화면을 내린 만큼은 밀린 것이 아니므로 문서에서의 자리를 잰다.
  const place = async () => {
    const { x, y } = (await details.boundingBox())!;
    return { x, y: y + (await page.evaluate(() => window.scrollY)) };
  };
  const { x: left, y: before } = await place();
  await capture('waiting');
  modelsReady();
  await expect(line).toContainText(number);
  await expect(line).not.toContainText('모델의 이름을 확인하는 중');
  await expect(line).toContainText('운영 중');
  expect(Math.abs((await place()).y - before)).toBeLessThan(8);
  fail();
  await expect(strip).toContainText('재검 예상량을 계산하지 못했습니다');
  await expect(page.getByTestId('result-region')).toContainText('검사 영역 확인 실패');
  await capture('failed');
  expect(Math.abs((await place()).x - left)).toBeLessThan(8);
  expect(Math.abs((await place()).y - before)).toBeLessThan(8);
  await card.getByRole('button', { name: '다시 시도' }).click();
  // 양품의 최고 점수도 모델 기준에 미달한다. 연결이 돌아와도 확인량 숫자로 성능을 대신하지 않는다.
  await expect(strip).toContainText('양품을 가리지 못합니다');
  await details.click();
  await expect(card.getByTestId('routing-forecast')).toContainText('양품을 가리지 못합니다');
  await expect(card).not.toContainText('하나도 놓치지 않으면 자동 합격이 열립니다');
  await capture('ready');
  expect(Math.abs((await place()).x - left)).toBeLessThan(8);
  expect(Math.abs((await place()).y - before)).toBeLessThan(8);
  const change = page.locator('#result-history-note');
  await expect(change).toContainText('학습 후 사진 12장의 학습·평가 배정만 바뀌었습니다.');
  // 변경 내역은 자동 합격 카드 바로 아래에 있고, 평가 기록은 접힌 칸을 펼쳐 보인다
  await change.getByRole('link', { name: '평가 기록 확인' }).click();
  await expect(page.locator(`#model-evaluation-${model}`)).toBeInViewport();
});

test('두 사람 확인 기록을 대조할 수 없으면 첫날 집계와 예상량에 점수를 쓰지 않는다', async ({
  page,
}) => {
  const { project, model } = await seed();
  const base = '/projects/' + project;
  const count = async () => api<Calibration>(base + '/models/' + model + '/calibration');
  const forecast = async () =>
    api<RoutingForecast>(base + '/models/' + model + '/routing-forecast');
  expect((await count()).confirmed).toBe(270);
  expect((await forecast()).fieldBatch?.photos).toBe(270);
  await fixture('second_check_fixture', project, '100');
  expect(await count()).toMatchObject({
    confirmed: 0,
    excludedByReview: 270,
    ready: false,
    canApply: false,
  });
  await page.goto('/p/' + project + '/operate/model/calibration');
  await expect(page.getByText('0장 / 최소 100장', { exact: true })).toBeVisible();
  await expect(
    page.getByText(/두 사람 확인에서 마지막 판정에 동의한 기록이 없는 사진 270장/),
  ).toBeVisible();
  await expect(page.getByTestId('calibration-compare')).toHaveCount(0);
  await expect(page.getByRole('button', { name: '맞춘 기준 적용' })).toHaveCount(0);
  const after = await forecast();
  expect(after.fieldBatch ?? null).toBeNull();
  expect(after.field).toMatchObject({ confirmed: 0, missed: 0, met: false });
});

test('결과 화면의 예측이 시험 사진의 대표성과 95% 범위, 현장 기준 숫자를 밝힌다', async ({
  page,
}) => {
  const { project, model } = await seed('--one-pass');
  expect(await api(`/projects/${project}/models/${model}/routing-forecast`)).toMatchObject({
    held: true,
    modelUse: { goodPassed: 1 },
    evaluation: { split: 'val', photos: 16, review: 9 },
  });
  await page.goto(`/p/${project}/result`);
  const card = page.getByRole('region', { name: '자동 합격' });
  await expect(card).toBeVisible();
  await card.getByRole('button', { name: /근거 보기/ }).click();
  const basis = page.getByTestId('forecast-basis');
  await expect(basis).toContainText('학습한 기간 안에서 무작위로 고른 사진');
  await expect(basis).toContainText('현장 기준: 사람이 확인한 현장 사진 270장');
  await expect(basis).toContainText('95% 범위');
});

test('검사 영역을 바꾸면 이전 영역 사진을 세지 않고 열어 둔 기준 맞춤을 거절한다', async ({
  page,
  request,
}) => {
  const { project } = await seed();
  await page.goto(`/p/${project}/operate/model/calibration`);
  await expect(page.getByText('270장 / 최소 100장')).toBeVisible();
  await page.getByLabel('사유').first().fill('검사 영역을 바꾸기 전에 확인했습니다.');
  const changed = await request.put(`/api/v2/projects/${project}/inspection-region`, {
    data: {
      expectedRevision: 0,
      exclude: [
        {
          kind: 'rect',
          points: [
            [0, 0],
            [0.1, 0.1],
          ],
          handling: 'mask',
          reason: '고정물',
        },
      ],
    },
  });
  expect(changed.status()).toBe(200);
  const apply = page.getByRole('button', { name: '맞춘 기준 적용' });
  await apply.click();
  await expect(page.getByRole('alert')).toContainText('검사 영역이 바뀌었습니다.');
  await expect(apply).toHaveCount(0);
  await page.getByRole('button', { name: '현재 기준 다시 확인' }).click();
  await expect(page.getByText('0장 / 최소 100장', { exact: true })).toBeVisible();
  await expect(page.getByText(/현재 검사 영역.*판 1/)).toContainText('270장은 제외했습니다.');
  await expect(page.getByTestId('calibration-compare')).toHaveCount(0);
  await expect(apply).toHaveCount(0);
  await expect(page.getByText(/‘검사 기록’에서 해당 검사를 열어/)).toContainText(
    '자동으로 불합격한 사진이 있으면',
  );
  await page.getByRole('link', { name: '폴더 검사 열기' }).click();
  await expect(page).toHaveURL(new RegExp(`/p/${project}/operate/inspect$`));
  await expect(page.getByRole('heading', { level: 1, name: '폴더 검사' })).toBeVisible();
});

test('양품만 확인했으면 놓칠 불량은 미측정이고 불합격 후보가 더 필요하다', async ({ page }) => {
  const { project } = await seed('--good');
  await page.goto(`/p/${project}/operate/model/calibration`);
  await expect(page.getByText('120장 / 최소 100장')).toBeVisible();
  await expect(page.getByText(/모델이 불량으로 본 사진을 10장 더/)).toBeVisible();
  await expect(
    page.getByText(
      '이 중 모델이 불량으로 본 사진(확신도 50% 이상) 0장 / 불합격 기준 맞춤에 최소 10장',
    ),
  ).toBeVisible();
  const compare = page.getByTestId('calibration-compare');
  const row = compare.getByRole('row', { name: /합격 후보가 되는 불량/ });
  await expect(row.getByText('미측정', { exact: true })).toHaveCount(2);
  await expect(compare).not.toContainText('자동 합격 허용 시');
  await expect(page.getByText('지금 기준이 확인한 사진에 맞습니다.')).toHaveCount(0);
  await expect(page.getByRole('button', { name: '맞춘 기준 적용' })).toHaveCount(0);
  await expect(page.getByRole('link', { name: '폴더 검사 열기' })).toBeVisible();
});

test('표본 확인으로 자동 불합격을 중지했으면 불합격 후보를 더 확인하기 전에 같은 값을 적용할 수 없다', async ({
  page,
}) => {
  const { project } = await seed('--good', true);
  await page.goto(`/p/${project}/operate/model/calibration`);
  await expect(page.getByText('120장 / 최소 100장')).toBeVisible();
  await expect(page.getByText(/모델이 불량으로 본 사진을 10장 더/)).toBeVisible();
  const row = page.getByRole('row', { name: /^자동 불합격 중지/ });
  await expect(
    row.getByText('중지 · 표본 확인 결과에 따라 모두 재검', { exact: true }),
  ).toHaveCount(2);
  await expect(page.getByRole('button', { name: '맞춘 기준 적용' })).toHaveCount(0);
  await expect(page.getByRole('link', { name: '폴더 검사 열기' })).toBeVisible();
});

test('첫날 기준 맞춤의 불합격 기준과 중지를 점수 분포의 장수와 사진에 반영한다', async ({
  page,
}) => {
  for (const held of [false, true]) {
    const { project } = await seed(held ? '--hold' : undefined);
    await page.goto(`/p/${project}/operate/model/calibration`);
    await page.getByLabel('사유').first().fill('현장 기준을 적용해 검증 사진을 다시 확인합니다.');
    await page.getByRole('button', { name: '맞춘 기준 적용' }).click();
    await expect(page.getByText('맞춘 기준을 적용했습니다.')).toBeVisible();
    await page.goto(`/p/${project}/result`);
    const preview = page.getByTestId('threshold-preview');
    await page.locator('[data-testid="threshold-fold"] > summary').click();
    await expect(preview.locator('[data-tile="missed"]')).toBeVisible();
    if (process.env.MV_CAPTURE_DIR)
      await preview.screenshot({
        path: join(process.env.MV_CAPTURE_DIR, `http-preview-${held ? 'held' : 'calibrated'}.png`),
      });
    // 불량 확신도 70%인 양품은 88% 기준을 넘지 않아 과검출에서 재검으로 바뀐다.
    await expect.soft(preview.locator('[data-tile="rejected"] .tp-num')).toHaveText('0장');
    await expect
      .soft(preview.locator('[data-tile="review"] .tp-num'))
      .toHaveText(held ? '16장' : '13장');
    const good = preview.locator('[data-cell="good-review"]');
    await expect(good).toHaveText('8');
    await expect(good.getByRole('button', { name: /재검/ })).toContainText('8');
    await expect.soft(preview).toContainText(held ? '자동 불합격이 중지되어' : '불합격 기준 88%');
  }
});

test('정확히 100%는 별도 합격 칸을 열고 확대 중에도 기준을 움직인다', async ({ page }) => {
  const { project } = await seed('--perfect');
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto(`/p/${project}/result`);
  const preview = page.getByTestId('threshold-preview');
  await page.locator('[data-testid="threshold-fold"] > summary').click();
  const slider = preview.getByRole('slider', { name: '판정 기준' });
  await expect(preview.getByTestId('tp-value')).toHaveText('100%');
  expect
    .soft(Number(await slider.getAttribute('min')))
    .toBeLessThan(Number(await slider.getAttribute('max')));
  const chart = preview.locator('.sh-frame');
  await chart.evaluate((el) => window.scrollBy(0, el.getBoundingClientRect().top - 78));
  const exact = chart.locator('g[data-lane="normal"] g[data-bin="exact"]');
  await expect(exact).toHaveAttribute('data-total', '7');
  await expect(exact.locator('.sh-zone-pass')).toBeVisible();
  await expect(chart.locator('g[data-lane="normal"] g[data-bin="49"]')).toHaveAttribute(
    'data-total',
    '1',
  );
  const header = await page.locator('.top').boundingBox();
  await exact.locator('.sh-hit').hover();
  const tip = preview.locator('.sh-tip');
  await expect(tip).toContainText('정확히 100%');
  expect((await tip.boundingBox())!.y).toBeGreaterThan(header!.y + header!.height);
  await exact.locator('.sh-hit').click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toContainText('정확히 100%');
  await page.keyboard.press('Escape');
  await page.mouse.move(0, 0);
  await chart.focus();
  await chart.press('Home');
  await expect(tip).toContainText('100% 미만');
  await chart.press('End');
  await expect(tip).toContainText('정확히 100%');
  await chart.press('Enter');
  await expect(dialog).toContainText('정확히 100%');
  await page.keyboard.press('Escape');
  await slider.press('Home');
  await expect(preview.getByTestId('tp-value')).toHaveText('99%');
  await expect(preview.getByRole('button', { name: '판정 기준 저장…' })).toBeDisabled();
  await slider.press('End');
  await expect(preview.getByTestId('tp-value')).toHaveText('100%');
  await noSideScroll(page);
});

test('표본 확인 중지를 복원할 때 같은 기준으로 새로 승인한 건을 예전 화면에서 취소할 수 없다', async ({
  page,
}) => {
  const { project } = await seed(undefined, true);
  const path = `/p/${project}/operate/model/calibration`;
  const apply = page.getByRole('button', { name: '맞춘 기준 적용' });
  const rollback = page.getByRole('button', { name: '이전 기준으로 되돌리기' });
  const history = page.locator('.calibration-history li');
  await page.goto(path);
  await expect(page.getByText(/같은 사진으로 불합격 기준/)).toContainText('다음 묶음');
  await expect(page.getByText(/적용하면 표본 확인 결과/)).toBeVisible();
  await page.getByLabel('사유').first().fill('첫 현장 확인');
  await apply.click();
  await expect(history.first()).toContainText('중지된 상태에서 불합격 기준을 다시 맞췄습니다.');
  await expect(history.first()).toContainText(/\d{2}:\d{2}:\d{2} · [a-f0-9]{6}/);
  await expect(page.getByText(/되돌리면 표본 확인/)).toContainText(
    '자동 불합격이 다시 중지됩니다.',
  );
  const stale = await page.context().newPage();
  await stale.setViewportSize({ width: 1366, height: 768 });
  await stale.goto(path);
  await stale.getByLabel('사유').last().fill('첫 승인 취소');
  const prior = await stale.getByText(/기준 맞춤 번호/).textContent();
  await page.getByLabel('사유').last().fill('이전 기준으로 되돌림');
  await rollback.click();
  await expect(history.first()).toContainText('자동 불합격 중지도 복원했습니다.');
  await page.getByLabel('사유').first().fill('새 승인');
  await apply.click();
  await expect(history.first()).toContainText('새 승인');
  await expect(page.getByText(/기준 맞춤 번호/)).not.toHaveText(prior!);
  const undo = stale.getByRole('button', { name: '이전 기준으로 되돌리기' });
  await undo.evaluate((el) => el.scrollIntoView({ block: 'center' }));
  await undo.click();
  await expect(stale.getByRole('alert')).toContainText('되돌릴 기준이 바뀌어');
  await expect(stale.getByRole('alert')).toBeFocused();
  await expect(stale.getByRole('alert')).toBeInViewport({ ratio: 1 });
  await expect(stale.getByRole('button', { name: '현재 기준 다시 확인' })).toBeInViewport({
    ratio: 1,
  });
  await stale.getByRole('button', { name: '현재 기준 다시 확인' }).click();
  await expect(stale.getByLabel('사유').last()).toHaveValue('');
  await expect(stale.locator('.calibration-history li').first()).toContainText('새 승인');
  await stale.close();
  await page.goto(`/p/${project}/operate/model`);
  await expect(page.getByText('표본 확인에 따른 자동 불합격 중지도 복원했습니다.')).toBeVisible();
});

test('다시 학습을 중지해도 지정한 모델로 폴더 검사와 실시간 검사 및 패키지를 준비할 수 있다', async ({
  page,
  request,
}) => {
  test.setTimeout(600_000);
  // 저장 평가만 심은 모형은 학습을 열 때 엔진의 완료 기록이 없다. 이 경로에서는 실제로 학습하고 지정한다.
  const { id: project } = await api<{ id: string }>('/projects', {
    name: '운영 모델 유지',
    task: 'classification',
    variant: 'goodbad',
  });
  await upload(
    project,
    Array.from({ length: 24 }, (_, i) => ({
      name: i + '.png',
      path: (i < 12 ? 'OK' : 'NG') + '/' + i + '.png',
      buffer: partImage(i + 40, i >= 12),
    })),
  );
  // 화면을 거치지 않고 올렸으므로 양품 역할도 실제 학습 전에 기록합니다.
  const role = await api(`/projects/${project}`, { normalLabel: 'OK' }, 'PATCH');
  expect(role).toMatchObject({ normalLabel: 'OK' });
  const model = await trainFast(project);
  await api(
    `/projects/${project}/models/${model}/active`,
    { reason: '중지 뒤 운영 모델 확인' },
    'PUT',
  );
  await fixture('calibration_fixture', '--pause-existing', project, model);
  const verifyModel = async () => {
    const state = await request.get('/api/v2/projects/' + project);
    expect(await state.json()).toMatchObject({
      activeModelId: model,
      normalLabel: 'OK',
      classificationMode: 'inspection',
    });
  };
  const readErrors: number[] = [];
  page.on('response', (response) => {
    if (new URL(response.url()).pathname === '/api/v2/projects/' + project && !response.ok())
      readErrors.push(response.status());
  });
  await verifyModel();
  const base = `/p/${project}`;
  await page.goto(base + '/train');
  await page.getByRole('button', { name: '다시 학습', exact: true }).click();
  await page.getByRole('button', { name: '학습 중지', exact: true }).click();
  await page.getByRole('button', { name: '중지', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('학습을 중지했습니다', {
    timeout: 60_000,
  });
  await verifyModel();
  expect(readErrors).toEqual([]);
  for (const [path, action] of [
    ['inspect', '폴더 선택'],
    ['inspect/watch', '실시간 검사 시작'],
    ['model/package', '패키지 만들기'],
  ] as const) {
    await page.goto(base + '/operate/' + path);
    await expect.soft(page.getByRole('button', { name: action, exact: true })).toBeVisible();
    await expect.soft(page.getByText('학습을 마친 모델이 없습니다')).toHaveCount(0);
    if (path !== 'model/package')
      await expect.soft(page.getByText('자동 불합격 중지', { exact: true })).toBeVisible();
  }
});

test('삭제한 검사의 근거가 남으면 확인할 수 없는 사진 대신 복구 방법을 안내한다', async ({
  page,
}) => {
  const { project, model } = await seed('--deleted-review');
  const forecast = await api<RoutingForecast>(
    `/projects/${project}/models/${model}/routing-forecast`,
  );
  expect(forecast.field).toMatchObject({ waiting: true, deletedReview: true, confirmed: 0 });
  expect(forecast.fastest).not.toContain('finish_pass_candidates');
  expect(forecast.fastest).not.toContain('confirm_defects');
  await page.goto(`/p/${project}/operate`);
  const todo = page.getByRole('region', { name: '지금 할 일' });
  await expect(todo).toContainText('관리자와 삭제 전 백업');
  await page.goto(`/p/${project}/result`);
  const evidence = page.locator('#pass-evidence');
  await expect(evidence).toContainText('관리자와 삭제 전 백업');
  await evidence.getByRole('button', { name: /근거 보기/ }).click();
  await expect(evidence).toContainText('관리자와 삭제 전 백업');
  await expect(evidence.getByRole('link', { name: '앞선 검사 확인' })).toHaveCount(0);
  await expect(evidence).not.toContainText('앞선 합격 후보의 재검을 끝내십시오');
});

test('앞선 사진 한 장이 사람을 기다리면 현장 수 옆에서 그 까닭과 사진을 한 번 알린다 (R728)', async ({
  page,
  request,
}) => {
  const { project } = await seed('--waiting-review');
  const { validationPolicy } = await (await request.get(`/api/v2/projects/${project}`)).json();
  const { heldCaught } = validationPolicy.fieldEvidence.waitingForReview;
  expect(heldCaught).toBeGreaterThan(0);
  await page.goto(`/p/${project}/result`);
  const evidence = page.locator('#pass-evidence');
  await evidence.getByRole('button', { name: /근거 보기/ }).click();
  await expect(evidence.getByText(/현장 확인의 집계가 멈췄으며/)).toHaveCount(1);
  await expect(evidence).toContainText(
    `이 사진을 판정하면 집계를 기다리는 불량 부품 ${heldCaught}개를 차례대로 집계합니다.`,
  );
  const link = evidence.getByRole('link', { name: '앞선 검사 확인' });
  await expect(link).toHaveCount(1);
  await expect(link).toHaveAttribute('href', `/p/${project}/operate/inspect/${'a'.repeat(32)}`);
});

// 조건마다 센 표는 자동 합격이 열린 뒤에만 있다.
test(
  '삭제한 검사의 근거가 남으면 현장 불량을 0개로 세지 않고 집계를 보류한다',
  { tag: OPENED },
  async ({ page }) => {
    const { project } = await seed('--deleted-review');
    await page.goto(`/p/${project}/result`);
    const evidence = page.locator('#pass-evidence');
    await evidence.getByRole('button', { name: /근거 보기/ }).click();
    const counted = evidence.locator('[data-condition="field_defects"]');
    await expect(counted).toContainText('집계 보류');
    await expect(counted).toContainText('삭제한 검사에 확인하지 않은 사진이 있어');
    // 셀 수 없는 수를 0개로 적지 않는다.
    await expect(counted.getByText('0개', { exact: true })).toHaveCount(0);
    await expect(evidence.getByRole('link', { name: '앞선 검사 확인' })).toHaveCount(0);
    await expect(evidence).not.toContainText('앞선 합격 후보의 재검을 끝내십시오');
  },
);
