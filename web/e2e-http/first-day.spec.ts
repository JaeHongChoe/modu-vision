import { mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test, type Page } from '@playwright/test';
import type { InspectionPage } from '../src/api/generated';
import type { InspectionRun } from '../src/api/inspection';
import { thresholdPercent } from '../src/domain/thresholdText';
import { emptyInspectionFolder, partImage, writeInspectionPhotos } from './images';
import { api, call, fixture, trainFast, until, upload } from './site-helpers';

// 첫날의 길을 실제 서버로 확인한다 (docs/rebuild/first-day-simplicity-2026-12-22.md).

const MODEL = 'job_browser_saved_evaluation';
const usebar = (page: Page) => page.locator('.usebar');
/** 접힌 곳을 뺀, 눈에 보이는 단추를 순서대로 */
const visibleActions = async (page: Page) =>
  (await usebar(page).locator('.model-note > .row').getByRole('button').allInnerTexts()).map((t) =>
    t.trim(),
  );

async function capture(page: Page, name: string) {
  const dir = process.env.MV_CAPTURE_DIR;
  if (!dir) return;
  mkdirSync(dir, { recursive: true });
  for (const scheme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.screenshot({ path: join(dir, `${name}-${scheme}.png`), animations: 'disabled' });
  }
  await page.emulateMedia({ colorScheme: 'light' });
}

test('결과 화면은 놓친 불량이 없으면 첫 폴더 검사를, 있으면 모델 개선을 지정보다 먼저 권한다', async ({
  page,
}) => {
  const ids = JSON.parse(await fixture('evaluation_fixture', 'binary')) as Record<string, string>;

  await page.goto(`/p/${ids.zero}/result`);
  await expect(usebar(page)).toContainText('놓친 불량 0장');
  await expect.poll(() => visibleActions(page)).toEqual(['폴더 검사 시작', '운영 모델로 지정…']);
  await usebar(page).scrollIntoViewIfNeeded();
  await capture(page, '1-result-no-miss');

  await page.goto(`/p/${ids.missed}/result`);
  await expect(usebar(page)).toContainText('놓친 불량 1장');
  // 비교한 불량 한 장을 놓쳤으므로 재학습을 먼저 권한다.
  await expect(page.getByTestId('decision-strip')).toContainText('불량 1장 중 1장을 놓쳤습니다.');
  await expect
    .poll(() => visibleActions(page))
    .toEqual(['고급 학습으로 다시 학습', '운영 모델로 지정…']);
  await usebar(page).scrollIntoViewIfNeeded();
  await capture(page, '1-result-missed');
  await page.setViewportSize({ width: 390, height: 844 });
  await usebar(page).scrollIntoViewIfNeeded();
  await capture(page, '1-result-missed-narrow');
  await page.setViewportSize({ width: 1280, height: 860 });

  // 현황에서도 결과로 돌아가지 않고 바로 첫 검사를 시작한다
  await page.goto(`/p/${ids.zero}/operate`);
  const start = page.locator('#main').getByRole('button', { name: '폴더 검사 시작' });
  await expect(start).toBeVisible();
  await expect(page.getByRole('button', { name: '결과 확인으로' })).toBeVisible();
  await capture(page, '1-overview');
  await start.click();
  await expect(page).toHaveURL(new RegExp(`/p/${ids.zero}/operate/inspect$`));

  // 이미 지정했으면 지정 단추 없이 검사만 권한다
  await api(`/projects/${ids.zero}/models/${MODEL}/active`, { reason: '첫 운영 시험' }, 'PUT');
  await page.goto(`/p/${ids.zero}/result`);
  await expect(usebar(page)).toContainText('현재 운영 모델입니다. 폴더 검사를 시작하십시오.');
  await expect.poll(() => visibleActions(page)).toEqual(['폴더 검사 시작']);
});

test('불량 위치를 찾지 못한 모델은 결과와 현황 어디에서도 폴더 검사를 권하지 않는다', async ({
  page,
}) => {
  const id = (await fixture('evaluation_fixture', 'no-location')).trim();
  await page.goto(`/p/${id}/result`);
  await expect(usebar(page)).toContainText('놓친 불량 1장');
  await expect(page.getByRole('button', { name: /검사 시작/ })).toHaveCount(0);
  await expect(
    usebar(page)
      .locator('.model-note > .row')
      .getByRole('button', { name: /운영 모델로 지정/ }),
  ).toHaveCount(0);
  await usebar(page).scrollIntoViewIfNeeded();
  await capture(page, '1-result-forbidden');

  const results = page.waitForResponse(
    (r) => r.url().includes(id) && /\/results(\?|$)/.test(r.url()),
  );
  await page.goto(`/p/${id}/operate`);
  await results;
  await expect(page.getByRole('button', { name: '결과 확인으로' })).toBeVisible();
  await expect(page.getByRole('button', { name: '폴더 검사 시작' })).toHaveCount(0);
  await capture(page, '1-overview-forbidden');
});

test('첫 모델의 결과에서 바로 시작한 폴더 검사는 비운영 검사이고 합격 후보를 모두 재검으로 둔다', async ({
  page,
}) => {
  test.setTimeout(1_200_000);
  const { id } = await api<{ id: string }>('/projects', {
    name: `첫날 검사 ${Date.now()}`,
    task: 'classification',
    variant: 'goodbad',
  });
  await upload(
    id,
    Array.from({ length: 24 }, (_, i) => ({
      name: `${i}.png`,
      path: `${i < 12 ? '양품' : '불량'}/${i}.png`,
      buffer: partImage(i + 40, i >= 12),
    })),
  );
  await api(`/projects/${id}`, { normalLabel: '양품' }, 'PATCH');
  await trainFast(id);

  await page.goto(`/p/${id}/operate`);
  await page.locator('#main').getByRole('button', { name: '폴더 검사 시작' }).click();
  await expect(page).toHaveURL(/\/operate\/inspect$/);
  const folder = process.env.MV_E2E_INSPECT_IN as string;
  emptyInspectionFolder(folder);
  writeInspectionPhotos(folder, 8, false);
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('라인 1 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await expect(page).toHaveURL(/\/operate\/inspect\/[^/]+$/);
  const runId = new URL(page.url()).pathname.split('/').pop()!;
  const run = await until(
    '첫 폴더 검사',
    () => api<InspectionRun>(`/projects/${id}/inspections/${runId}`),
    (r) => !['accepted', 'running'].includes(r.state),
    300_000,
  );
  expect(['completed', 'needs_review']).toContain(run.state);
  expect(run.trial).toBe(true);
  const rows = await api<InspectionPage>(`/projects/${id}/inspections/${runId}/rows?limit=100`);
  expect(rows.items.length).toBe(8);
  expect(rows.items.filter((row) => row.verdict === 'OK')).toEqual([]);
  await page.reload();
  await expect(page.locator('#main')).toContainText('비운영 검사');
  await capture(page, '1-first-inspection');
});

/** 이름표마다 count장씩 올린 양품/불량 분류 프로젝트 */
async function goodbadProject(labels: Record<string, number>, suffix = '') {
  const { id } = await api<{ id: string }>('/projects', {
    name: `첫날 사진 ${Date.now()}${suffix}`,
    task: 'classification',
    variant: 'goodbad',
  });
  let n = 0;
  await upload(
    id,
    Object.entries(labels).flatMap(([label, count], group) =>
      Array.from({ length: count }, () => ({
        name: `${n}.png`,
        path: `${label}/${n}.png`,
        buffer: partImage(1200 + n++, group > 0),
      })),
    ),
  );
  return id;
}
const anomalyReason = async () =>
  (await api<{ unavailableTasks: Record<string, string> }>('/capabilities')).unavailableTasks
    .anomaly;
const anomalyLink = (page: Page) =>
  page.getByRole('link', { name: '양품 사진으로 이상 영역 찾기 시작' });

test('양품만 있으면 불량 사진 추가를 먼저 권하고 합성 실험은 보조 단추로 남긴다', async ({
  page,
}) => {
  const id = await goodbadProject({ 양품: 5 });
  await page.goto(`/p/${id}/data`);
  const main = page.locator('#main');
  await expect(main.locator('.lead')).toContainText('이름표가 한 종류뿐입니다.');
  await expect(main.locator('.footbar')).toContainText('먼저 불량 사진을 추가하십시오.');
  await expect(main.getByRole('button', { name: '다음: 학습' })).toBeDisabled();
  await capture(page, '2-one-label');
  await main.getByLabel('양품 이름표', { exact: true }).selectOption({ label: '양품' });
  await expect(main.locator('.lead')).toContainText(
    '확인한 사진이 모두 양품입니다. 먼저 불량 사진을 추가하십시오.',
  );
  const experiment = main.getByRole('button', { name: '합성 학습 설정' });
  await expect(experiment).toBeEnabled();
  await expect(experiment).not.toHaveClass(/primary/);
  const reason = await anomalyReason();
  await expect(anomalyLink(page)).toHaveCount(reason ? 0 : 1);
  await expect(main).toContainText(
    reason ?? '불량 사진으로 검증하기 전까지 합격 후보는 항상 사람이 확인합니다.',
  );
  await capture(page, reason ? '2-good-only-no-engine' : '2-good-only');

  // 불량이 한 장이라도 들어오면 이 안내 대신 필요한 장수를 말한다
  const mixed = await goodbadProject({ 양품: 5, 불량: 1 });
  await page.goto(`/p/${mixed}/data`);
  await expect(main.getByRole('button', { name: '다음: 학습' })).toBeDisabled();
  await expect(main).not.toContainText('먼저 불량 사진을 추가하십시오.');
  await expect(anomalyLink(page)).toHaveCount(0);
});

test('이상 영역 학습 환경이 있으면 양품만 있는 프로젝트에서 그 유형을 고른 채 새 검사를 연다', async ({
  page,
}) => {
  test.skip(Boolean(await anomalyReason()), '이상 영역 학습 환경이 없는 서버');
  const id = await goodbadProject({ 양품: 5 });
  await page.goto(`/p/${id}/data`);
  await anomalyLink(page).click();
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByRole('radio', { name: /^양품 사진으로 이상 영역 찾기/ })).toBeChecked();
  await expect(page.locator('label.taskcard:has(:checked)')).toContainText(
    '불량 사진으로 검증하기 전까지 합격 후보는 항상 사람이 확인합니다.',
  );
  await capture(page, '2-anomaly-start');
  await page.locator('#main').getByRole('button', { name: '프로젝트 만들기', exact: true }).click();
  await expect(page).toHaveURL(/\/p\/[^/]+\/data$/);
  const created = new URL(page.url()).pathname.split('/')[2]!;
  expect((await api<{ task: string }>(`/projects/${created}`)).task).toBe('anomaly');
});

test('이상 영역 학습 환경이 없으면 사진을 올리기 전에 이유를 보이고 만들지 않는다', async ({
  page,
}) => {
  const reason = await anomalyReason();
  test.skip(!reason, '이상 영역 학습 환경이 있는 서버');
  await page.goto('/');
  await page.locator('details.more-tasks > summary').click();
  const card = page.getByRole('radio', { name: /^양품 사진으로 이상 영역 찾기/ });
  await expect(card).toBeDisabled();
  await expect(page.locator('label.taskcard').filter({ has: card })).toContainText(reason!);
  await card.scrollIntoViewIfNeeded();
  await capture(page, '2-anomaly-missing');
  const refused = await call<{ code: string; message: string }>('/projects', {
    method: 'POST',
    json: { name: '이상 영역', task: 'anomaly' },
  });
  expect(refused.status).toBe(409);
  expect(refused.body).toMatchObject({ code: 'task_engine_unavailable', message: reason });
});

test('알릴 한계가 하나도 없을 때만 저장된 판정 기준을 한 줄로 접는다', async ({ page }) => {
  const ids = async (...args: string[]) =>
    JSON.parse(await fixture('evaluation_charts_fixture', ...args)) as {
      classification: string;
      detection: string;
    };
  const card = page.getByTestId('threshold-preview');
  const fold = page.getByTestId('threshold-fold');
  const strip = page.getByTestId('decision-strip').locator('[data-figure="miss"]');
  const next = usebar(page);

  // 시험 사진이 없고 자동 합격을 보류한 모델은, 검증에서 놓친 불량이 0장이어도 접지 않는다
  const { classification: calm } = await ids('--caught');
  await page.goto(`/p/${calm}/result`);
  await expect(card.locator('[data-tile="missed"]')).toContainText('0장');
  await expect(fold).toHaveCount(0);
  await card.scrollIntoViewIfNeeded();
  await capture(page, '3-untested');

  // 알릴 한계가 하나도 없을 때만 접는다. 시험 불량과 자동 합격 허용은 응답에서 바꾼다.
  const { preview: saved } = await api<{
    preview: { currentThreshold: number; sweep: { threshold: number }[] };
  }>(`/projects/${calm}/models/${MODEL}/evaluation-charts`);
  const at = saved.sweep.findIndex((p) => p.threshold === saved.currentThreshold);
  expect(at).toBeGreaterThanOrEqual(0);
  const stricter = saved.sweep[at + 1]!.threshold;
  const charts = `**/api/v2/projects/${calm}/models/*/evaluation-charts*`;
  type Counts = { missed: number; defects: number };
  type Preview = {
    automaticPassHeld: boolean;
    photos: { score: number | null }[];
    sweep: { opened: Counts; test?: Counts | null }[];
  };
  let change: (preview: Preview) => void = () => {};
  await page.route(charts, async (route) => {
    const response = await route.fetch();
    const body = (await response.json()) as { preview: Preview };
    const preview = body.preview;
    preview.automaticPassHeld = false;
    for (const point of preview.sweep) point.test = { ...point.opened, missed: 0, defects: 4 };
    change(preview);
    await route.fulfill({ response, json: body });
  });
  for (const [width, height] of [
    [1366, 768],
    [390, 844],
  ] as const) {
    await page.setViewportSize({ width, height });
    await page.goto(`/p/${calm}/result`);
    await expect(fold.locator('summary')).toHaveText(
      '저장된 판정 기준 74.01% · 이 기준에서 놓친 불량 0장 (검증 불량 8장 중)',
    );
    await expect(card).toBeHidden();
    await expect(strip).toContainText(/0\s*\/\s*8장/);
    await fold.scrollIntoViewIfNeeded();
    await capture(page, `3-folded-${width}`);
    const folded = (await next.boundingBox())!.y - (await fold.boundingBox())!.y;
    await fold.locator('summary').click();
    await expect(card).toBeVisible();
    await expect(card.locator('[data-tile="missed"]')).toContainText('0장');
    const opened = (await next.boundingBox())!.y - (await fold.boundingBox())!.y;
    expect(opened - folded).toBeGreaterThan(400);
    test.info().annotations.push({
      type: 'distance',
      description: `${width}px: ${Math.round(opened)} → ${Math.round(folded)}`,
    });
  }
  await page.setViewportSize({ width: 1366, height: 768 });
  const limits: [string, (preview: Preview) => void][] = [
    ['자동 합격 보류', (p) => (p.automaticPassHeld = true)],
    ['점수 없는 사진', (p) => (p.photos[0]!.score = null)],
    ['시험 미측정', (p) => p.sweep.forEach((point) => (point.test = null))],
    ['시험 불량 0장', (p) => p.sweep.forEach((point) => (point.test = { missed: 0, defects: 0 }))],
  ];
  for (const [reason, apply] of limits) {
    change = apply;
    await page.goto(`/p/${calm}/result`);
    await expect(card, reason).toBeVisible();
    await expect(fold, reason).toHaveCount(0);
  }
  change = () => {};

  // 접힌 채로 연 뒤 기준을 저장하면 접힘이 없어지고, 다시 열어도 펼쳐져 있다
  await page.goto(`/p/${calm}/result`);
  await fold.locator('summary').click();
  await card.getByRole('slider', { name: '판정 기준' }).press('ArrowRight');
  // 움직이기만 한 기준은 제목에 쓰지 않는다
  await expect(fold.locator('summary')).toContainText('저장된 판정 기준 74.01%');
  await card.getByRole('button', { name: '판정 기준 저장…' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '저장', exact: true }).click();
  await expect(page.getByText('판정 기준을 저장했습니다.')).toBeVisible();
  await expect(card).toContainText(`저장된 판정 기준 ${thresholdPercent(stricter)}`);
  await expect(card).toBeVisible();
  await expect(fold).toHaveCount(0);
  await page.reload();
  await expect(card).toBeVisible();
  await expect(fold).toHaveCount(0);
  await page.unroute(charts);
  await card.scrollIntoViewIfNeeded();
  await capture(page, '3-changed');

  // 놓친 불량이 있으면 접을 수 없다
  const number = card.locator('[data-tile="missed"] .tp-num');
  await page.goto(`/p/${(await ids('--test')).classification}/result`);
  await expect(number).toHaveText('1장');
  await expect(fold).toHaveCount(0);
  await card.scrollIntoViewIfNeeded();
  await capture(page, '3-missed');

  // 이 기준에서는 0장이어도 불량을 양품으로 오분류했거나, 판단 요약이 놓친 불량을 세면 펼친다
  const seeded = await ids();
  await page.goto(`/p/${seeded.classification}/result`);
  await expect(number).toHaveText('0장');
  await expect(card).toContainText('검증 불량 8장 중 불량을 양품으로 오분류 2장');
  await expect(fold).toHaveCount(0);
  await page.goto(`/p/${seeded.detection}/result`);
  await expect(number).toHaveText('0장');
  await expect(strip).toContainText(/2\s*\/\s*5장/);
  await expect(fold).toHaveCount(0);

  // 박스 한도 때문에 놓친 불량을 재지 못했을 때도 펼친다
  await page.goto(`/p/${(await ids('--limit')).detection}/result`);
  await expect(card.locator('[data-tile="missed"]')).toContainText('미측정');
  await expect(fold).toHaveCount(0);
});

/** 학습 전의 물음과 그 주변 */
function normalQuestion(page: Page) {
  const main = page.locator('#main');
  return {
    main,
    bar: main.locator('.footbar'),
    question: main.getByRole('group', { name: /^어느 이름표가 양품입니까/ }),
    next: main.getByRole('button', { name: '다음: 학습', exact: true }),
    normal: main.getByLabel('양품 이름표', { exact: true }),
    saved: (id: string) =>
      api<{ normalLabel: string | null; normalLabelCleared: boolean }>(`/projects/${id}`),
  };
}

test('학습 전에 어느 이름표가 양품인지 한 번 묻고, 답한 이름표나 종류만 분류로 진행한다', async ({
  page,
}) => {
  const { main, bar, question, next, normal, saved } = normalQuestion(page);
  const id = await goodbadProject({ 원형: 5, 긁힘: 5, 찍힘: 5 });
  await page.goto(`/p/${id}/data`);
  await expect(main.locator('.title-row .eyebrow')).toHaveText(
    '양품/불량 분류 · 양품 이름표 지정 필요',
  );
  await expect(question.getByRole('button')).toHaveText(['긁힘 · 5장', '원형 · 5장', '찍힘 · 5장']);
  await expect(next).toHaveCount(0);
  await expect(bar).toContainText('나머지 이름표는 모두 불량으로 봅니다.');
  await expect(bar).not.toContainText('제안합니다');
  // 위쪽의 학습 단계로도 물음을 건너뛰지 않는다
  await expect(
    page.locator('header').getByRole('button', { name: '학습', exact: true }),
  ).toBeDisabled();
  expect(await saved(id)).toMatchObject({ normalLabel: null, normalLabelCleared: false });
  await capture(page, '5-ask');
  await page.setViewportSize({ width: 390, height: 844 });
  await capture(page, '5-ask-narrow');
  await page.setViewportSize({ width: 1280, height: 860 });
  await question.getByRole('button', { name: '원형 · 5장' }).click();
  await expect(bar).toContainText('양품은 ‘원형’, 불량은 ‘긁힘’, ‘찍힘’입니다.');
  await expect(next).toBeEnabled();
  await expect(normal).toHaveValue('원형');
  expect(await saved(id)).toMatchObject({ normalLabel: '원형' });
  await capture(page, '5-answered');
  await page.reload();
  await expect(next).toBeEnabled();
  await expect(question).toHaveCount(0);

  // 종류만 분류를 고르면 다시 묻지 않는다
  const kinds = await goodbadProject({ 원형: 5, 사각: 5 });
  await page.goto(`/p/${kinds}/data`);
  await main.getByRole('button', { name: '종류 분류로 변경…' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '양품 이름표 변경' }).click();
  await expect(main.locator('.title-row .eyebrow')).toHaveText('종류 분류');
  await expect(next).toBeEnabled();
  expect(await saved(kinds)).toMatchObject({ normalLabel: null, normalLabelCleared: true });
  await page.reload();
  await expect(next).toBeEnabled();
  await expect(question).toHaveCount(0);

  // 저장하지 못하면 이유를 보이고 학습으로 넘기지 않는다
  const failing = await goodbadProject({ 원형: 5, 긁힘: 5 });
  await page.goto(`/p/${failing}/data`);
  await expect(question).toBeVisible();
  const refused = '서버의 저장 공간이 부족해 새 작업을 받을 수 없습니다.';
  const settings = `**/api/v2/projects/${failing}`;
  await page.route(settings, (route) =>
    route.request().method() === 'PATCH'
      ? route.fulfill({ status: 507, json: { code: 'storage_full', message: '저장 공간 부족' } })
      : route.fallback(),
  );
  await question.getByRole('button', { name: '원형 · 5장' }).click();
  await expect(main.getByRole('alert').filter({ hasText: refused }).first()).toBeVisible();
  await expect(question).toBeVisible();
  await expect(next).toHaveCount(0);
  await page.unroute(settings);
  expect(await saved(failing)).toMatchObject({ normalLabel: null, normalLabelCleared: false });
});

test('양품으로 보이는 이름은 제안만 하고, 확인하기 전에는 저장하지 않는다', async ({ page }) => {
  const { bar, question, next, normal, saved } = normalQuestion(page);
  const id = await goodbadProject({ 양품: 5, 불량: 5 });
  const writes: unknown[] = [];
  page.on('request', (r) => {
    if (r.method() === 'PATCH' && r.url().endsWith(`/projects/${id}`))
      writes.push(r.postDataJSON());
  });
  await page.goto(`/p/${id}/data`);
  await expect(bar).toContainText('이름으로 보아 ‘양품’을 제안합니다.');
  await expect(question.getByRole('button', { name: '양품 · 5장' })).toHaveClass(/primary/);
  await expect(question.getByRole('button', { name: '불량 · 5장' })).not.toHaveClass(/primary/);
  await expect(next).toHaveCount(0);
  await expect(normal).toHaveValue('');
  await capture(page, '5-suggest');
  await page.setViewportSize({ width: 390, height: 844 });
  await capture(page, '5-suggest-narrow');
  await page.setViewportSize({ width: 1280, height: 860 });
  expect(writes).toEqual([]);
  expect(await saved(id)).toMatchObject({ normalLabel: null, normalLabelCleared: false });
  await question.getByRole('button', { name: '양품 · 5장' }).click();
  await expect(normal).toHaveValue('양품');
  await expect(next).toBeEnabled();
  expect(writes).toEqual([{ normalLabel: '양품' }]);

  // 지정할 권한이 없는 사람에게는 묻지 않고, 학습할 수 있다고도 하지 않는다
  const asked = await goodbadProject({ 양품: 5, 불량: 5 });
  await page.route(`**/api/v2/projects/${asked}`, async (route) => {
    const response = await route.fetch();
    const project = await response.json();
    const actions = ['read', 'label', 'export', 'inspect', 'operate', 'review'];
    await route.fulfill({ response, json: { ...project, access: { role: 'team', actions } } });
  });
  await page.goto(`/p/${asked}/data`);
  await expect(bar).toContainText('양품 이름표가 없어 이대로 학습하면');
  await expect(bar).toContainText('프로젝트 담당자에게 지정을 요청하십시오.');
  await expect(bar).not.toContainText('학습할 수 있습니다');
  await expect(question).toHaveCount(0);
  await capture(page, '5-member');
});

test('묻는 사이 다른 사람이 이름표를 맞바꾸면 답을 저장하지 않고 지금의 이름표로 다시 묻는다', async ({
  page,
}) => {
  const { bar, question, next, saved } = normalQuestion(page);
  const id = await goodbadProject({ 원형: 6, 찍힘: 8 });
  const root = `/projects/${id}`;
  await page.goto(`/p/${id}/data`);
  await expect(question.getByRole('button')).toHaveText(['원형 · 6장', '찍힘 · 8장']);
  for (const [from, to] of [
    ['원형', '원형 부품'],
    ['찍힘', '원형'],
  ] as const)
    await api(`${root}/labels/${encodeURIComponent(from)}`, { name: to }, 'PATCH');

  // 화면에는 아직 6장짜리 ‘원형’이 보인다. 서버의 ‘원형’은 불량 사진 8장이다.
  await question.getByRole('button', { name: '원형 · 6장' }).click();
  await expect(bar.getByRole('alert')).toContainText(
    '그사이 이름표나 설정이 바뀌어 저장하지 않았습니다.',
  );
  await expect(question.getByRole('button')).toHaveText(['원형 부품 · 6장', '원형 · 8장']);
  await expect(next).toHaveCount(0);
  expect(await saved(id)).toMatchObject({ normalLabel: null, normalLabelCleared: false });
  await capture(page, '5-changed');

  await question.getByRole('button', { name: '원형 부품 · 6장' }).click();
  await expect(bar).toContainText('양품은 ‘원형 부품’, 불량은 ‘원형’입니다.');
  await expect(next).toBeEnabled();
  expect(await saved(id)).toMatchObject({ normalLabel: '원형 부품' });
});

test('기본 학습은 지금 비교할 모든 후보의 기록이 있을 때만 합한 시간을 보인다', async ({
  page,
}) => {
  const recap = page.locator('.recap');
  /** 학습 화면을 열고 같은 조건의 기록을 읽은 응답까지 기다린다 */
  const open = async (id: string, photos: number) => {
    const estimate = page.waitForResponse((r) =>
      r.url().includes('/training/estimate?automaticRuns='),
    );
    await page.goto(`/p/${id}/train`);
    const reply = await estimate;
    await expect(recap).toContainText(`${photos}장`);
    return reply;
  };

  // 끝난 학습이 없으면 시간을 말하지 않는다
  const fresh = await goodbadProject({ OK: 8, NG: 8 }, ' (후보 시간)');
  expect(await (await open(fresh, 16)).json()).toMatchObject({ estimatedSeconds: null });
  await expect(recap).not.toContainText('예상 시간 · 후보');
  await expect(recap).toContainText('처음 하는 조건이라 예상 시간을 알 수 없습니다.');
  await capture(page, '8-no-evidence');

  // 첫 후보만 기록이 있으면 일부만 더한 시간을 말하지 않는다
  await fixture('automatic_training_fixture', '--first-only');
  expect(await (await open(fresh, 16)).json()).toMatchObject({ estimatedSeconds: null });
  await expect(recap).not.toContainText('예상 시간 · 후보');

  // 두 후보의 기록(35초와 12분 34초)을 더한다. 빨리 끝나는 첫 후보의 시간만 보이지 않는다.
  const { project: id } = JSON.parse(await fixture('automatic_training_fixture')) as {
    project: string;
  };
  await open(id, 16);
  await expect(recap).toContainText('예상 시간 · 후보 2개 전체');
  await expect(recap).toContainText('사진 수·사진 크기·속도·장치');
  await expect(recap.locator('b').last()).toHaveText('13분 9초');
  await capture(page, '8-last-automatic');
  await page.setViewportSize({ width: 390, height: 844 });
  await capture(page, '8-last-automatic-narrow');
  await page.setViewportSize({ width: 1280, height: 860 });

  // 다른 프로젝트라도 사진 수·크기·장치가 같으면 이 서버의 같은 일이다
  expect(await (await open(fresh, 16)).json()).toMatchObject({ estimatedSeconds: 34.8 + 754.4 });
  await expect(recap).toContainText('예상 시간 · 후보 2개 전체');

  // 후보 수가 다른 강도의 근거도 아니다
  await open(id, 16);
  await page.getByText('학습 방식').click();
  for (const speed of ['빠르게', '꼼꼼하게']) {
    await page.getByRole('radio', { name: speed }).check({ force: true });
    await expect(recap).toContainText('16장');
    await expect(recap).not.toContainText('예상 시간 · 후보');
  }

  // 예상 시간을 읽지 못해도 학습은 시작할 수 있다
  const estimates = '**/training/estimate?automaticRuns=*';
  await page.route(estimates, (route) =>
    route.fulfill({ status: 500, json: { code: 'internal', message: '오류' } }),
  );
  await open(id, 16);
  await expect(recap).not.toContainText('예상 시간 · 후보');
  await expect(
    page
      .locator('#main')
      .getByRole('button', { name: /새 학습 시작|다시 학습/ })
      .first(),
  ).toBeEnabled();
  await page.unroute(estimates);

  // 사진 수가 달라지면 같은 조건이 아니다
  await upload(id, [{ name: 'more.png', path: 'NG/more.png', buffer: partImage(1900, true) }]);
  await open(id, 17);
  await expect(recap).not.toContainText('예상 시간 · 후보');
});

test('많은 사진을 옮긴 뒤에도 되돌리기와 양품 질문이 함께 보인다', async ({ page }) => {
  const id = await goodbadProject({ 양품: 5, 긁힘: 5 });
  await upload(
    id,
    Array.from({ length: 12 }, (_, i) => ({
      name: `new-${i}.png`,
      buffer: partImage(1600 + i, false),
    })),
  );
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto(`/p/${id}/data`);
  await page.getByRole('button', { name: "'이름표 없음' 칸 사진 전체 선택" }).click();
  const bar = page.getByRole('region', { name: '선택한 사진' });
  await bar.getByRole('button', { name: '→ 양품' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '옮기기' }).click();
  const undo = page.getByRole('button', { name: '되돌리기', exact: true });
  const { question, saved } = normalQuestion(page);
  for (const [width, height] of [
    [1366, 768],
    [1920, 1080],
  ] as const) {
    await page.setViewportSize({ width, height });
    await expect(undo).toBeInViewport({ ratio: 1 });
    await expect(page.locator('#normal-question')).toBeInViewport({ ratio: 1 });
    await expect(question.getByRole('button', { name: '양품 · 17장' })).toBeInViewport({
      ratio: 1,
    });
    const notice = (await undo.boundingBox())!;
    expect(notice.y + notice.height).toBeLessThanOrEqual((await question.boundingBox())!.y);
    await capture(page, `undo-ask-${width}`);
  }
  await undo.click();
  await expect(question.getByRole('button', { name: '양품 · 5장' })).toBeVisible();
  expect((await saved(id)).normalLabel).toBeNull();
});

test('양품 지정이 끝난 프로젝트는 학습에서 한 곳으로 안내하고 화면에서 본 설정 번호로만 저장한다', async ({
  page,
}) => {
  test.setTimeout(180_000);
  const { pending, reread } = JSON.parse(await fixture('evaluation_fixture', 'normal-roles')) as {
    pending: string;
    reread: string;
  };
  for (const id of [pending, reread]) {
    const project = await api<{ name: string; normalLabelRequired: boolean }>(`/projects/${id}`);
    expect(project.normalLabelRequired).toBe(true);
    const { normal, question } = normalQuestion(page);
    for (const [width, height] of [
      [1366, 768],
      [1920, 1080],
    ] as const) {
      await page.setViewportSize({ width, height });
      await page.goto('/');
      const row = page.locator('.recent-open').filter({ hasText: project.name });
      const search = page.locator('#home-project-search');
      await row.or(search).first().waitFor();
      if (await search.isVisible()) await search.fill(project.name);
      await expect(row).toContainText('양품 이름표를 지정하십시오');
      await expect(row).toContainText('다음: 양품 이름표 확인');
      await row.scrollIntoViewIfNeeded();
      await capture(page, `required-${id === pending ? 'old' : 'reread'}-home-${width}`);
      await row.click();
      await expect(normal).toBeInViewport();
      await expect(question).toHaveCount(0);
      await page.goto(`/p/${id}/train`);
      const link = page.getByRole('link', { name: '사진과 이름표에서 양품 이름표 확인' });
      await expect(link).toBeVisible();
      await link.scrollIntoViewIfNeeded();
      await capture(page, `required-${id === pending ? 'old' : 'reread'}-train-${width}`);
      await link.click();
      await expect(normal).toBeInViewport();
      await expect(normal).toHaveValue('');
      await expect(question).toHaveCount(0);
      await capture(page, `required-${id === pending ? 'old' : 'reread'}-data-${width}`);
    }
    const answer = page.waitForRequest(
      (r) => r.method() === 'PATCH' && r.url().endsWith(`/projects/${id}`),
    );
    const label = id === pending ? 'OK' : '변경';
    await normal.selectOption(label);
    await page.getByRole('alertdialog').getByRole('button', { name: '양품 이름표 변경' }).click();
    expect((await answer).headers()['if-match']).toBeTruthy();
    await expect(normal).toHaveValue(label);
    await expect(question).toHaveCount(0);
  }
});
