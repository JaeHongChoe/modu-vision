import { expect, test, type APIRequestContext, type Page } from '@playwright/test';
import { join } from 'node:path';
import type { EvaluationCharts } from '../src/api/generated';
import { thresholdPercent } from '../src/domain/thresholdText';
import { fixture, holdResults } from './site-helpers';

// 진짜 백엔드의 판정 기준 미리 보기. 분류는 학습 없이 저장한 모델 파일과 검증 점수를 쓰고 사진은 실제로 가져온 합성 PNG다.
// 검출은 판정 기준을 바꾸면 서버가 검출기로 검증 사진을 다시 판정하므로, 실행할 검출기가 없는 이 모델은 미리 보기와 저장 막음만 본다.
// 저장 경로는 분류와 같은 PATCH이며 그 저장은 첫 시험이 확인한다.
// 저장은 기존 프로젝트 설정 경로(PATCH reviewThreshold, If-Match)를 그대로 지나고, 서버가 새 기준을 돌려주는지 본다.

const model = 'job_browser_saved_evaluation';
const card = (page: Page) => page.getByTestId('threshold-preview');
// 판정 기준은 반올림해 100%가 되지 않도록 소수 자릿수만큼 백분율 자릿수를 늘린다 (예: 0.7401 → 74.01%)
const value = thresholdPercent;

const seed = async (limited = false, heldOut = false) =>
  JSON.parse(
    await fixture(
      'evaluation_charts_fixture',
      ...(limited ? ['--limit'] : []),
      ...(heldOut ? ['--test'] : []),
    ),
  ) as { classification: string; detection: string };

const charts = async (request: APIRequestContext, id: string) => {
  const response = await request.get(`/api/v2/projects/${id}/models/${model}/evaluation-charts`);
  await expect(response).toBeOK();
  return (await response.json()) as EvaluationCharts;
};

const saveStricter = async (page: Page, key: 'ArrowRight' | 'ArrowLeft', from: number) => {
  // 한 칸 엄격한 쪽으로 옮겨 확인 창을 거쳐 저장한다
  const range = card(page).getByRole('slider', { name: '판정 기준' });
  await range.focus();
  await page.keyboard.press(key);
  const save = card(page).getByRole('button', { name: '판정 기준 저장…' });
  await expect(save).toBeEnabled();
  await save.click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog).toContainText(`판정 기준을 ${value(from)}에서`);
  await expect(dialog).toContainText('자동 합격이 보류되고');
  await expect(dialog).toContainText('자동 합격을 가정한 검증 결과');
  await expect(dialog).toContainText('다음 접수부터');
  await expect(dialog).toContainText('새 판정 기준의 현장 근거는 처음부터 다시 모읍니다.');
  await expect(dialog).toContainText('시험 사진의 판정 기록이 없어 놓친 불량은 미측정입니다.');
  await dialog.getByRole('button', { name: '저장', exact: true }).click();
  await expect(page.getByText('판정 기준을 저장했습니다.')).toBeVisible();
};

test('분류: 서버가 계산한 분포·놓친 불량을 보여 주고, 엄격한 기준만 서버에 저장하며, 혼동 행렬 칸이 실제 사진을 연다', async ({
  page,
  request,
}) => {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const ids = await seed();
  const id = ids.classification;
  const before = await charts(request, id);
  const p = before.preview!;
  expect([p.task, p.stricter, p.source, p.adjustable]).toEqual([
    'classification',
    'higher',
    'training',
    true,
  ]);
  expect(p.photos).toHaveLength(16);
  expect(p.photos.every((photo) => photo.photoId)).toBe(true);
  // 칸의 숫자는 자동 합격이 열렸을 때의 처리이고, 보류 중이면 보류 안내가 그때의 재검 수를 말한다
  const at = p.sweep.find((s) => s.threshold === p.currentThreshold)!;
  const counts = at.opened;

  for (const [width, theme] of [
    [1366, 'light'],
    [1920, 'dark'],
  ] as const) {
    await page.setViewportSize({ width, height: 1000 });
    await page.emulateMedia({ colorScheme: theme });
    await page.goto(`/p/${id}/result`);
    await expect(card(page)).toBeVisible();
    await expect(card(page)).toContainText('검증 사진 16장(양품 8장, 불량 8장)');
    expect(p.normalLabels.length).toBeGreaterThan(0);
    await expect(card(page)).toContainText('양품으로 계산한 이름표');
    const basis = card(page).getByText(/양품으로 계산한 이름표/);
    const basisRect = (await basis.boundingBox())!;
    expect(basisRect.y + basisRect.height).toBeLessThanOrEqual(
      (await card(page).locator('.tp-tiles').boundingBox())!.y,
    );
    for (const name of p.normalLabels) await expect(card(page)).toContainText(`‘${name}’`);
    await expect(card(page).getByTestId('tp-value')).toHaveText(value(p.currentThreshold));
    const raw = card(page).getByText('검증 불량 8장 중 불량을 양품으로 오분류 2장');
    await expect(raw).toBeVisible();
    const rawBox = (await raw.boundingBox())!;
    const criterionBox = (await card(page).locator('[data-tile="missed"]').boundingBox())!;
    expect(rawBox.y + rawBox.height).toBeLessThanOrEqual(criterionBox.y);
    await expect(card(page).locator('[data-tile="missed"]')).toContainText(`${counts.missed}장`);
    await expect(card(page).locator('[data-tile="review"]')).toContainText(`${counts.review}장`);
    if (p.automaticPassHeld) {
      await expect(card(page)).toContainText(`이 기준에서 재검 ${at.held.review}장`);
      await expect(card(page)).toContainText(
        '재검 수에는 현장에서 사람이 확인하려고 합격·불합격 후보 중 따로 뽑는 사진이 포함되지 않습니다.',
      );
      await expect(card(page)).toContainText(
        `검증 사진 16장 중 이 기준에서 재검 ${at.held.review}장`,
      );
      await expect(card(page).locator('.tp-notice.is-held')).toContainText(
        '아래 네 항목은 자동 합격을 허용한다고 가정한 미리 보기입니다.',
      );
    }
    if (process.env.MV_CAPTURE_DIR)
      await card(page).screenshot({
        path: join(process.env.MV_CAPTURE_DIR, `http-classification-${theme}-${width}.png`),
      });
  }

  // 느슨한 쪽(한 칸 아래)은 저장할 수 없다
  const range = card(page).getByRole('slider', { name: '판정 기준' });
  await range.focus();
  await page.keyboard.press('ArrowLeft');
  await expect(card(page).getByRole('button', { name: '판정 기준 저장…' })).toBeDisabled();
  await expect(card(page).getByTestId('tp-block')).toContainText('합격이 쉬워지는 값은');
  await page.keyboard.press('ArrowRight');

  // 엄격한 쪽(한 칸 위)은 기존 설정 경로로 저장되고, 서버가 새 기준으로 다시 계산한다
  const index = p.sweep.findIndex((s) => s.threshold === p.currentThreshold);
  const next = p.sweep[index + 1]!.threshold;
  await saveStricter(page, 'ArrowRight', p.currentThreshold);
  const after = await charts(request, id);
  expect(after.preview!.source).toBe('project');
  expect(after.preview!.currentThreshold).toBeCloseTo(next, 6);
  expect(after.preview!.automaticPassHeld).toBe(true);
  await expect(card(page)).toContainText(`저장된 판정 기준 ${value(next)}`);
  await expect(card(page)).toContainText(
    '자동 판정 기준은 저장된 판정 기준보다 합격이 쉬워 이 화면에서 적용할 수 없습니다.',
  );
  await expect(card(page).getByRole('button', { name: '자동 판정 기준으로 되돌리기' })).toHaveCount(
    0,
  );

  // 결과 머리의 혼동 행렬: 칸을 누르면 서버의 사진이 열린다
  const matrix = page.locator('table.cm');
  await expect(matrix).toContainText('칸을 누르면 그 사진이 열립니다.');
  await matrix.locator('button.cm-open').first().click();
  const box = page.getByRole('dialog');
  await expect(box).toBeVisible();
  const image = box.locator('img').first();
  await expect(image).toBeVisible();
  await expect
    .poll(() => image.evaluate((img) => (img as HTMLImageElement).naturalWidth))
    .toBeGreaterThan(0);
  await page.keyboard.press('Escape');
  await expect(matrix.locator('button.cm-open').first()).toBeFocused();
  expect(errors).toEqual([]);
});

test('위치 검출: 서버의 점수 분포를 보여 주고, 낮은 쪽이 엄격하며 높이는 값은 저장하지 않는다', async ({
  page,
  request,
}) => {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const id = (await seed()).detection;
  const p = (await charts(request, id)).preview!;
  expect([p.task, p.stricter, p.source, p.adjustable]).toEqual([
    'detection',
    'lower',
    'server',
    true,
  ]);
  expect(p.photos).toHaveLength(10);
  const at = p.sweep.find((s) => s.threshold === p.currentThreshold)!;
  for (const theme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme: theme });
    await page.setViewportSize({ width: 1366, height: 1000 });
    await page.goto(`/p/${id}/result`);
    await expect(card(page)).toBeVisible();
    await expect(card(page)).toContainText('검증 사진 10장(양품 5장, 불량 5장)');
    await expect(card(page).locator('[data-lane="all"]')).toHaveCount(1);
    await expect(card(page).locator('g[data-bin="none"]')).toHaveCount(1);
    await expect(card(page).getByTestId('tp-value')).toHaveText(value(p.currentThreshold));
    await expect(card(page).locator('[data-tile="missed"]')).toContainText(`${at.opened.missed}장`);
    if (process.env.MV_CAPTURE_DIR)
      await card(page).screenshot({
        path: join(process.env.MV_CAPTURE_DIR, `http-detection-${theme}-1366.png`),
      });
  }
  const range = card(page).getByRole('slider', { name: '판정 기준' });
  await range.focus();
  await page.keyboard.press('ArrowRight');
  await expect(card(page).getByRole('button', { name: '판정 기준 저장…' })).toBeDisabled();
  await expect(card(page).getByTestId('tp-block')).toContainText('합격이 쉬워지는 값은');
  await page.keyboard.press('ArrowLeft');
  await page.keyboard.press('ArrowLeft');
  await expect(card(page).getByRole('button', { name: '판정 기준 저장…' })).toBeEnabled();
  expect(errors).toEqual([]);
});

test('검출 한도와 자동 합격 보류 안내가 동시에 보이고 수치를 가리지 않는다', async ({
  page,
  request,
}) => {
  const id = (await seed(true)).detection;
  const p = (await charts(request, id)).preview!;
  expect(p.automaticPassHeld).toBe(true);
  expect(p.photos.filter((row) => row.overflow != null)).toHaveLength(1);
  await page.goto(`/p/${id}/result`);
  const preview = card(page);
  const held = preview.getByText(/지금은 자동 합격이 보류되어 있어/);
  const limited = preview.getByText(/검증 사진 1장에서 박스 수가 한도를 넘어/);
  await expect(held).toBeVisible();
  await expect(limited).toBeVisible();
  await expect(preview.locator('[data-tile="missed"]')).toContainText('미측정');
  await expect(preview.locator('.tp-matrix caption')).toContainText(
    '박스 한도를 넘긴 사진은 재검에 포함합니다.',
  );
  await expect(preview.locator('.tp-matrix [data-cell="defect-review"]')).toHaveText('3');
  for (const width of [1920, 1366]) {
    for (const theme of ['light', 'dark'] as const) {
      await page.setViewportSize({ width, height: width === 1920 ? 1080 : 768 });
      await page.emulateMedia({ colorScheme: theme });
      if (process.env.MV_CAPTURE_DIR)
        await preview.screenshot({
          path: join(process.env.MV_CAPTURE_DIR, `http-limit-${theme}-${width}.png`),
        });
      const a = (await held.boundingBox())!;
      const b = (await limited.boundingBox())!;
      const tile = (await preview.locator('.tp-tiles').boundingBox())!;
      expect(a.y + a.height).toBeLessThanOrEqual(b.y);
      expect(b.y + b.height).toBeLessThanOrEqual(tile.y);
    }
  }
});

test('분류가 틀린 불량을 모두 재검하더라도 오분류를 먼저 경고하고 해당 사진을 연다', async ({
  page,
  request,
}) => {
  const id = (await seed(false, true)).classification;
  await page.goto(`/p/${id}/result`);
  const slider = card(page).getByRole('slider', { name: '판정 기준' });
  await slider.press('End');
  await card(page).getByRole('button', { name: '판정 기준 저장…' }).click();
  // 새 기준의 결과를 아직 읽는 동안에도 저장되었음을 바로 알리고, 그동안 막대는 움직이지 않는다
  const release = await holdResults(page);
  await page.getByRole('alertdialog').getByRole('button', { name: '저장', exact: true }).click();
  await expect(page.getByText('판정 기준을 저장했습니다.')).toBeVisible();
  await expect(slider).toBeDisabled();
  release();
  await expect(slider).toBeEnabled();
  const res = await request.get(`/api/v2/projects/${id}/models/${model}/results`);
  await expect(res).toBeOK();
  expect((await res.json()).evaluationFacts).toMatchObject({
    split: 'test',
    defects: 8,
    misclassifiedDefects: 2,
    missed: 0,
  });
  const miss = page.getByTestId('decision-strip').locator('[data-figure="miss"]');
  await expect(miss).toHaveClass(/is-warn/);
  await expect(miss).toContainText(/불량을 양품으로 오분류\s*2 \/ 8장.*놓친 불량\s*0 \/ 8장/s);
  await expect(miss).toContainText('저장한 판정 기준에 따라 오분류한 불량을 모두 재검');
  await expect(page.locator('body')).not.toContainText('평가에서 놓친 불량 없음');
  await expect(page.locator('body')).not.toContainText('평가 사진의 불량은 모두 찾았습니다');
  await miss.getByRole('link', { name: '오분류한 불량 사진 보기' }).click();
  const wrong = page.locator('.wrong-group.missed');
  await expect(wrong).toBeInViewport();
  const top = (await page.locator('header').first().boundingBox())!;
  const heading = (await wrong.getByRole('heading').boundingBox())!;
  expect(heading.y).toBeGreaterThanOrEqual(top.y + top.height);
  await expect(wrong.getByRole('button', { name: /사진 열기/ })).toHaveCount(2);
});

test('사진 구성 기록이 없으면 다른 묶음이라고 단정하지 않고, 학습 기록이 있는 모델만 학습하지 않은 사진의 비교를 권한다', async ({
  page,
}) => {
  const id = JSON.parse(
    await fixture('evaluation_charts_fixture', '--test', '--paired', '--legacy'),
  ).classification;
  const url = `/p/${id}/operate/model`;
  await page.goto(url);
  const picks = page.getByRole('checkbox', { name: /비교에 넣기/ });
  await expect(picks).toHaveCount(2);
  await expect(page.getByText('묶음 기록 없음', { exact: true })).toHaveCount(2);
  const compare = page.getByRole('button', { name: '선택한 모델 비교' });
  await picks.first().check();
  await expect(compare).toBeDisabled();
  await expect(
    page.getByText('하나 더 선택하면 두 모델이 학습하지 않은 사진으로 비교할 수 있습니다.', {
      exact: true,
    }),
  ).toBeVisible();
  await picks.last().check();
  await expect(compare).toBeDisabled();
  await expect(
    page.getByTestId('unseen').getByRole('button', { name: /학습하지 않은 사진 .*으로 비교/ }),
  ).toBeVisible();
  await expect(page.getByText(/기호가 다른 모델/)).toHaveCount(0);

  // 무엇을 학습했는지 기록이 없는 모델은 서버가 비교하지 않으므로 목록도 권하지 않는다.
  await page.route(
    (address) => address.pathname === `/api/v2/projects/${id}/models`,
    async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      for (const item of data.items)
        Object.assign(item, { legacyModel: true, manifestDigest: null });
      await route.fulfill({ response, json: data });
    },
  );
  await page.goto(url);
  await picks.first().check();
  await expect(compare).toBeDisabled();
  await expect(page.getByText(/선택한 모델에 사진 구성 기록이 없/)).toBeVisible();
  await expect(page.getByText(/같은 사진과 이름표로 다시 학습/)).toBeVisible();
  await expect(page.getByText(/학습하지 않은 사진/)).toHaveCount(0);
  await page.unrouteAll({ behavior: 'ignoreErrors' });
});

test('두 모델의 판정이 모두 같아도 오분류한 불량을 열고 전체 사진으로 돌아간다', async ({
  page,
}) => {
  const id = JSON.parse(
    await fixture('evaluation_charts_fixture', '--test', '--paired'),
  ).classification;
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto(`/p/${id}/operate/model`);
  const picks = page.getByRole('checkbox', { name: /비교에 넣기/ });
  await expect(picks).toHaveCount(2);
  await picks.first().check();
  await picks.last().check();
  const compare = page.getByRole('button', { name: '선택한 모델 비교' });
  await expect(compare).toBeEnabled();
  await compare.click();
  const table = page.getByRole('table', { name: '모델별 비교' });
  const warnings = table.locator('.compare-class-count.warn-text');
  await expect(warnings).toHaveCount(2);
  await expect(table).not.toContainText('공동 최소');
  for (const warning of await warnings.all()) {
    await expect(warning).toContainText(
      /시험 불량 사진 8장 중\s*불량을 양품으로 오분류 2장\s*저장한 판정 기준에서 놓친 불량 0장/,
    );
    await expect(warning).toContainText('오분류한 불량을 모두 재검으로 보냅니다');
  }
  const section = page.getByRole('region', { name: '사진별 비교' });
  const only = section.getByRole('checkbox', { name: '판정이 다른 사진만' });
  await expect(only).toBeChecked();
  await expect(section.locator('tbody tr')).toHaveCount(0);
  const second = await section.getByLabel('모델 B', { exact: true }).inputValue();
  await warnings.last().getByRole('button', { name: '오분류한 불량 사진 보기' }).press('Enter');
  await expect(section.getByRole('heading')).toBeFocused();
  await expect(section.getByRole('heading')).toBeInViewport();
  await expect(section.getByLabel('모델 A', { exact: true })).toHaveValue(second);
  await expect(section.getByLabel('모델 B', { exact: true })).not.toHaveValue(second);
  await expect(only).not.toBeChecked();
  await expect(section.locator('tbody tr')).toHaveCount(2);
  await expect(
    section.locator('tbody').getByText('불량을 양품으로 오분류', { exact: true }),
  ).toHaveCount(4);
  const errors = section.getByRole('checkbox', { name: '모델 A가 양품으로 오분류한 불량만 (2장)' });
  await expect(errors).toBeChecked();
  await errors.uncheck();
  await expect(section.locator('tbody tr')).toHaveCount(16);
  await errors.check();
  await only.check();
  await expect(errors).not.toBeChecked();
  await expect(section.locator('tbody tr')).toHaveCount(0);
});

test('분류의 저장 판정 기준을 적용한 놓친 불량이 목록·지정·이력·결과·보고서에서 일치합니다', async ({
  page,
  request,
  context,
}) => {
  test.setTimeout(180_000);
  const id = (await seed(false, true)).classification;
  const base = `/api/v2/projects/${id}/models/${model}`;
  const results = async () => {
    const response = await request.get(base + '/results');
    await expect(response).toBeOK();
    return response.json() as Promise<{
      evaluationFacts: { missed: number; misclassifiedDefects: number };
      validationPolicy: { counts: { missed: number }; heldCounts: { missed: number } };
    }>;
  };
  const saved = await results();
  expect(saved.validationPolicy.counts.missed).toBe(1);
  expect(saved.validationPolicy.heldCounts.missed).toBe(0);
  expect(saved.evaluationFacts.misclassifiedDefects).toBe(2);
  const missed = saved.evaluationFacts.missed;
  expect(missed).toBe(1);
  await page.goto(`/p/${id}/result`);
  const header = page.getByTestId('decision-strip');
  await expect(header.locator('[data-figure="miss"] .decision-num')).toHaveText(`${missed} / 8장`);
  await expect(header.locator('[data-figure="miss"]')).toContainText(
    '시험 불량 · 합격 후보를 재검으로 보내기 전의 판정',
  );
  const workload = header.locator('[data-figure="review"]');
  await expect(workload).toContainText('시험 16장 중 재검');
  await expect(workload).toContainText(
    '비운영 검사에서는 사람이 확인할 사진을 합격·불합격 후보 중에서 따로 뽑지 않습니다.',
  );
  await expect(card(page).locator('[data-tile="missed"] .tp-num')).toHaveText(
    `${saved.validationPolicy.counts.missed}장`,
  );
  const originalSize = page.viewportSize()!;
  await page.setViewportSize({ width: 1920, height: 1080 });
  const validation = (await card(page).locator('section.tp-cost').boundingBox())!;
  const testImpact = (await card(page).getByTestId('tp-test').boundingBox())!;
  expect(validation.y + validation.height).toBeLessThanOrEqual(testImpact.y);
  await page.setViewportSize(originalSize);
  const wrong = page.locator('.wrong-group.missed');
  await expect(wrong.getByRole('heading')).toContainText('불량을 양품으로 오분류');
  const link = wrong.getByRole('button', { name: /사진 열기/ }).first();
  await expect(link).toContainText('.png');
  const filename = await link.locator('span').first().innerText();
  await link.click();
  const viewer = page.getByRole('dialog');
  await expect(viewer).toContainText(filename);
  await page.keyboard.press('Escape');
  await card(page).getByRole('button', { name: '검증 경계 93%' }).click();
  await expect(card(page).getByTestId('tp-value')).toHaveText('93%');
  await expect(card(page).locator('[data-tile="missed"] .tp-num')).toHaveText('0장');
  const risk = '시험 사진 16장 · 불량 8장 중 1장이 합격 후보입니다.';
  await expect(card(page).getByTestId('tp-test')).toContainText(risk);
  await expect(card(page)).not.toContainText('검증 불량을 모두 재검이나 불합격으로');
  await card(page).getByRole('button', { name: '판정 기준 저장…' }).click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog).toContainText('검증 사진 16장 중 불량 8장');
  await expect(dialog).toContainText('판정 기준을 87.39%에서 93%로');
  await expect(dialog).toContainText('놓친 불량 1장 → 0장');
  await expect(dialog).toContainText(risk);
  await expect(dialog).toContainText('새 판정 기준의 현장 근거는 처음부터 다시 모읍니다.');
  await dialog.getByRole('button', { name: '저장', exact: true }).click();
  await expect(card(page)).toContainText('저장된 판정 기준 93%');
  const updated = await results();
  const val = updated.validationPolicy.counts.missed;
  const heldOut = updated.evaluationFacts.missed;
  expect([val, heldOut]).toEqual([0, 1]);
  await expect(card(page).locator('[data-tile="missed"] .tp-num')).toHaveText(`${val}장`);
  await expect(header.locator('[data-figure="miss"] .decision-num')).toHaveText(`${heldOut} / 8장`);
  await page.goto(`/p/${id}/operate/model`);
  const models = page.getByRole('table', { name: '완료한 모델' });
  await expect(models.locator('tbody td.num').first()).toHaveText(/^1 \/ (8|16)장$/);
  await models.getByRole('button', { name: '평가·설정 보기' }).click();
  await expect(models).toContainText(`검증 16장: 놓친 불량 ${val}장 · 오분류 3장`);
  await expect(models).toContainText(`시험 16장: 놓친 불량 ${heldOut}장 · 오분류 3장`);
  await expect(models).toContainText(`불량을 양품으로 오분류 2장 · 검증 16장: 놓친 불량 ${val}장`);
  await expect(models).toContainText(
    `불량을 양품으로 오분류 2장 · 시험 16장: 놓친 불량 ${heldOut}장`,
  );
  await models.getByRole('button', { name: '운영 모델로 지정…' }).click();
  await expect(dialog).toContainText(`검증에서 놓친 불량 ${val}장`);
  await expect(dialog).toContainText(`시험에서 놓친 불량 ${heldOut}장`);
  await expect(dialog).toContainText(`불량을 양품으로 오분류 2장 · 검증에서 놓친 불량 ${val}장`);
  await expect(dialog).toContainText(
    `불량을 양품으로 오분류 2장 · 시험에서 놓친 불량 ${heldOut}장`,
  );
  await expect(dialog).toContainText('판정 기준 93%는 합격 후보가 되기 위한 최소 양품 확신도');
  await dialog.getByLabel(/지정 사유/).fill('자동 합격을 보류하고 오분류를 확인합니다.');
  await dialog.getByRole('button', { name: '운영 모델로 지정', exact: true }).click();
  await expect(dialog).toBeHidden();
  const history = page.getByRole('table', { name: /^운영 모델 지정 이력/ });
  await expect(history).toContainText(`검증에서 놓친 불량 ${val}장`);
  await expect(history).toContainText(`시험 불량 8장 중 놓친 불량 ${heldOut}장`);
  await expect(history).toContainText('판정 기준 93%는 합격 후보가 되기 위한 최소 양품 확신도');
  await context.addInitScript(() => {
    window.print = () => undefined;
  });
  await page.goto(`/p/${id}/result`);
  await page.getByText('운영 모델과 평가 기록 보기', { exact: true }).click();
  await page.locator('details.other-actions > summary').click();
  await page.getByRole('button', { name: /모델 결과 보고서/ }).click();
  const report = page.locator('.report-box').first();
  await expect(report.getByText('보고서를 만들었습니다.')).toBeVisible({ timeout: 60000 });
  const opened = context.waitForEvent('page');
  await report.getByRole('button', { name: '인쇄·PDF로 저장' }).click();
  const popup = await opened;
  await popup.waitForURL(/^blob:/);
  const cover = popup.locator('section.cover');
  await expect(cover.locator('.kpi').first()).toHaveClass(/t-fail/);
  await expect(cover.locator('.kpi').first()).toContainText(/불량을 양품으로 오분류\s*2장/);
  await expect(
    cover.locator('.kpi').filter({ hasText: '놓친 불량' }).locator('.k-value'),
  ).toHaveText(`${heldOut}장`);
  await expect(popup.locator('body')).toContainText(`검증에서 놓친 불량 ${val}장`);
  await expect(popup.locator('body')).toContainText(
    `불량을 양품으로 오분류 2장 · 검증에서 놓친 불량 ${val}장`,
  );
  await popup.close();
});

test('이름표를 고친 뒤에도 재평가 전후에 판정 기준을 저장한다', async ({ page }) => {
  const id = (await seed(false, true)).classification;
  await page.goto(`/p/${id}/result`);
  await page
    .locator('.wrong-group.falseAlarm')
    .getByRole('button', { name: '이름표 바꾸기' })
    .first()
    .click();
  const notice = page.getByTestId('evaluation-orientation');
  await expect(notice).toBeVisible();
  const panel = card(page);
  const save = async () => {
    const slider = panel.getByRole('slider', { name: '판정 기준' });
    await expect(slider).toBeEnabled();
    await expect(panel).toContainText('학습 당시 사진과 이름표로 계산한 수치입니다.');
    await slider.press('ArrowRight');
    await panel.getByRole('button', { name: '판정 기준 저장…' }).click();
    const saved = page.waitForResponse(
      (r) => r.request().method() === 'PATCH' && r.url().endsWith('/projects/' + id),
    );
    await page.getByRole('alertdialog').getByRole('button', { name: '저장', exact: true }).click();
    expect((await saved).ok()).toBe(true);
    await expect(slider).toBeEnabled();
  };
  await save();
  await notice.getByRole('button', { name: '현재 기준으로 다시 평가' }).click();
  await expect(page.getByTestId('current-evaluation')).toBeVisible();
  await expect(notice).toHaveCount(0);
  if (process.env.MV_CAPTURE_DIR) {
    for (const width of [1366, 1920]) {
      await page.setViewportSize({ width, height: width === 1366 ? 768 : 1080 });
      await panel.evaluate((el) => window.scrollBy(0, el.getBoundingClientRect().top - 78));
      await page.screenshot({ path: `${process.env.MV_CAPTURE_DIR}/threshold-${width}.png` });
    }
  }
  await save();
  await expect(notice).toContainText('다시 평가한 뒤 판정 기준이 바뀌었습니다.');
  await expect(page.getByTestId('current-evaluation')).toHaveCount(0);
  await page.getByText('운영 모델과 평가 기록 보기', { exact: true }).click();
  await expect(page.locator('.record-history > summary').first()).toContainText('평가 당시 합격선');
});
