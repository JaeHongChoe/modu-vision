import { expect, test, type APIRequestContext, type Page } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { join, resolve } from 'node:path';
import type { EvaluationCharts } from '../src/api/generated';
import { thresholdPercent } from '../src/domain/scoreAxis';
import { formatThreshold } from '../src/domain/thresholdPreview';

// 진짜 백엔드의 판정 기준 미리 보기. 분류는 학습 없이 저장한 모델 파일과 검증 점수를 쓰고 사진은 실제로 가져온 합성 PNG다.
// 검출은 기준값을 바꾸면 서버가 검출기로 검증 사진을 다시 판정하므로, 실행할 검출기가 없는 이 모델은 미리 보기와 저장 막음만 본다.
// 저장 경로는 분류와 같은 PATCH이며 그 저장은 첫 시험이 확인한다.
// 저장은 기존 프로젝트 설정 경로(PATCH reviewThreshold, If-Match)를 그대로 지나고, 서버가 새 기준을 돌려주는지 본다.

const model = 'job_browser_saved_evaluation';
const card = (page: Page) => page.getByTestId('threshold-preview');
// 기준값은 반올림해 100%가 되지 않도록 소수 자릿수만큼 백분율 자릿수를 늘린다 (예: 0.7401 → 74.01%)
const value = (t: number) => `${formatThreshold(t)} (${thresholdPercent(t, formatThreshold(t))}%)`;

const seed = (limited = false) =>
  JSON.parse(
    execFileSync(
      (process.env.MV_E2E_PYTHON ?? process.env.VISION_AI_PYTHON)!,
      [
        '-m',
        'web.e2e-http.evaluation_charts_fixture',
        join(process.env.MV_E2E_TMP!, 'projects'),
        ...(limited ? ['--limit'] : []),
      ],
      { cwd: resolve('..'), encoding: 'utf8' },
    ),
  ) as { classification: string; detection: string };

const charts = async (request: APIRequestContext, id: string) => {
  const response = await request.get(`/api/v2/projects/${id}/models/${model}/evaluation-charts`);
  await expect(response).toBeOK();
  return (await response.json()) as EvaluationCharts;
};

const saveStricter = async (page: Page, key: 'ArrowRight' | 'ArrowLeft', from: number) => {
  // 한 칸 엄격한 쪽으로 옮겨 확인 창을 거쳐 저장한다
  const range = card(page).getByRole('slider', { name: '기준값' });
  await range.focus();
  await page.keyboard.press(key);
  const save = card(page).getByRole('button', { name: '기준값 저장…' });
  await expect(save).toBeEnabled();
  await save.click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog).toContainText(`기준값을 ${formatThreshold(from)}에서`);
  await expect(dialog).toContainText('자동 합격이 보류되고');
  await expect(dialog).toContainText('자동 합격을 가정한 검증 결과');
  await expect(dialog).toContainText('다음 접수부터');
  await dialog.getByRole('button', { name: '저장', exact: true }).click();
  await expect(page.getByText('판정 기준을 저장했습니다.')).toBeVisible();
};

test('분류: 서버가 계산한 분포·놓친 불량을 보여 주고, 엄격한 기준만 서버에 저장하며, 혼동 행렬 칸이 실제 사진을 연다', async ({
  page,
  request,
}) => {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const ids = seed();
  const id = ids.classification;
  const before = await charts(request, id);
  const p = before.preview!;
  expect([p.task, p.stricter, p.source, p.adjustable]).toEqual([
    'classification',
    'higher',
    'server',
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
    await expect(card(page).locator('[data-tile="missed"]')).toContainText(`${counts.missed}장`);
    await expect(card(page).locator('[data-tile="review"]')).toContainText(`${counts.review}장`);
    if (p.automaticPassHeld) {
      await expect(card(page)).toContainText(`이 기준에서 재검 ${at.held.review}장`);
      await expect(card(page)).toContainText('재검 수는 현장 확인 표본을 뽑기 전의 수치입니다.');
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
  const range = card(page).getByRole('slider', { name: '기준값' });
  await range.focus();
  await page.keyboard.press('ArrowLeft');
  await expect(card(page).getByRole('button', { name: '기준값 저장…' })).toBeDisabled();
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
  await expect(card(page)).toContainText(`저장된 기준 ${formatThreshold(next)}`);
  await expect(card(page)).toContainText(
    '자동 기준은 저장된 기준보다 합격이 쉬워 이 화면에서 적용할 수 없습니다.',
  );
  await expect(card(page).getByRole('button', { name: '자동 기준으로 되돌리기' })).toHaveCount(0);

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
  const id = seed().detection;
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
  const range = card(page).getByRole('slider', { name: '기준값' });
  await range.focus();
  await page.keyboard.press('ArrowRight');
  await expect(card(page).getByRole('button', { name: '기준값 저장…' })).toBeDisabled();
  await expect(card(page).getByTestId('tp-block')).toContainText('합격이 쉬워지는 값은');
  await page.keyboard.press('ArrowLeft');
  await page.keyboard.press('ArrowLeft');
  await expect(card(page).getByRole('button', { name: '기준값 저장…' })).toBeEnabled();
  expect(errors).toEqual([]);
});

test('검출 한도와 자동 합격 보류 안내가 동시에 보이고 수치를 가리지 않는다', async ({
  page,
  request,
}) => {
  const id = seed(true).detection;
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
