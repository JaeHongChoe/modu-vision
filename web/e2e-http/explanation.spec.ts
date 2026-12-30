import { join } from 'node:path';
import { expect, test, type Locator, type Page } from '@playwright/test';
import type { ExplanationResponse, InspectionPhoto, PhotoPageResponse } from '../src/api/generated';
import { partImage, png } from './images';
import { api, call, trainFast, until, upload } from './site-helpers';

// 진짜 백엔드: 분류 모델이 본 곳을 결과 화면의 크게 보기와 재검 화면에 겹친다. 서버는 켤 때만 계산하고,
// 표시를 켜고 꺼도 검사의 판정·순서·남은 재검은 그대로다. 지도가 없으면 이유 한 줄만 보인다.

const NOTE = '이 표시는 모델이 본 곳이며, 불량의 위치가 아닙니다.';
const relative = (url: string) => url.replace(/^\/api\/v2(?=\/)/, '');

/** 지도가 실제로 그려졌거나, 그릴 수 없는 이유가 보인다. 어느 쪽인지 돌려준다. */
async function mapOrReason(scope: Locator, layer: Locator): Promise<'map' | 'reason'> {
  const reason = scope.locator('[data-reason]');
  await expect(layer.or(reason).first()).toBeVisible({ timeout: 60_000 });
  if (await reason.count()) {
    await expect(reason).not.toHaveText('');
    return 'reason';
  }
  await expect
    .poll(() => layer.evaluate((i: HTMLImageElement) => i.complete && i.naturalWidth > 0))
    .toBe(true);
  return 'map';
}

async function rowsOf(run: string) {
  const { items } = await api<{ items: InspectionPhoto[] }>(run + '/photos?order=defect');
  return items.map((r) => [
    r.id,
    r.verdict,
    r.prediction,
    r.confidence,
    r.defectScore,
    r.needsReview,
    r.decision,
    r.decisionRevision,
  ]);
}

async function openReview(page: Page, projectId: string, runId: string) {
  await page.goto(`/p/${projectId}/operate/inspect/${runId}`);
  await page.getByRole('button', { name: '확인 시작' }).click();
  return page.getByLabel('한 장씩 확인');
}

/** MV_SHOTS가 있으면 그 폴더에 화면을 남긴다. */
async function capture(page: Page, name: string) {
  if (!process.env.MV_SHOTS) return;
  const original = page.viewportSize();
  for (const [width, height] of [
    [1366, 768],
    [1920, 1080],
  ] as const) {
    await page.setViewportSize({ width, height });
    await page.screenshot({ path: join(process.env.MV_SHOTS, `${name}-${width}.png`) });
  }
  if (original) await page.setViewportSize(original);
}

test('분류: 결과의 크게 보기와 재검 사진에 모델이 본 곳을 겹치고, 켜고 꺼도 검사 기록은 그대로다', async ({
  page,
}) => {
  test.setTimeout(900_000);
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const { id } = await api<{ id: string }>('/projects', {
    name: '모델이 본 곳',
    task: 'classification',
  });
  const base = `/projects/${id}`;
  // 30장 미만은 학습·검증에만 배정된다. 다음 묶음으로 30장을 넘기면 빈 시험 분할이 채워진다.
  await upload(
    id,
    Array.from({ length: 28 }, (_, i) => {
      const good = i < 14;
      return {
        name: `${i}.png`,
        path: `${good ? '양품' : '불량'}/${i}.png`,
        buffer: partImage(500 + i, !good),
      };
    }),
  );
  // 가로줄의 각 행은 한 색이다. 폭만 다른 두 사진은 분류 입력 크기로 맞추면 같아진다.
  // 서로 다른 이름표를 붙이면 모델이 어느 쪽을 예측해도 한 쌍에 한 장은 틀린다.
  const pairs = [20, 40].flatMap((line) =>
    ['양품', '불량'].map((label, i) => {
      const name = `stripe-${line}-${i}.png`;
      return {
        name,
        path: `${label}/${name}`,
        buffer: png(
          64 + i,
          (_, y) => (Math.abs(y - line) < 4 ? [40, 30, 30] : [225, 225, 220]),
          64,
        ),
      };
    }),
  );
  await upload(id, pairs);
  const held = await api<PhotoPageResponse>(`${base}/photos?split=test`);
  expect(held.items.map((p) => p.name).sort()).toEqual(pairs.map((p) => p.name).sort());
  const model = await trainFast(id);

  // 서버: 결과의 검증·시험 사진마다 묻는 주소가 있고, 묻는 동안만 계산해 같은 답을 다시 준다.
  const results = await api<{
    explanationPhotos?:
      { photoId: string; explanationUrl: string; answeredGood?: boolean | null }[] | null;
    mistakes: { photo?: { id: string } | null; name: string; prediction: string }[];
  }>(`${base}/models/${model}/results`);
  const explained = results.explanationPhotos ?? [];
  expect(explained.length).toBeGreaterThan(0);
  const status = await api<ExplanationResponse>(relative(explained[0]!.explanationUrl));
  expect(status.method).toMatch(/class_activation|reciprocam/);
  if (status.available) {
    const png = await call(relative(status.mapUrl as string));
    expect(png.status).toBe(200);
    expect(png.headers.get('content-type')).toBe('image/png');
  } else expect(status.reasonCode).toBe('no_evidence');
  const again = await api<ExplanationResponse>(relative(explained[0]!.explanationUrl));
  expect({ ...again, milliseconds: null }).toEqual({ ...status, milliseconds: null });

  // 결과 화면: 오판정 목록에서는 꺼져 있고, 크게 보기도 어느 답이든 꺼진 채 열린다.
  await page.goto(`/p/${id}/result`);
  const ids = new Set(explained.map((p) => p.photoId));
  const wrong = results.mistakes.filter((m) => m.photo && ids.has(m.photo.id)).length;
  if (wrong === 0) {
    await expect(page.getByRole('checkbox', { name: '목록 사진에 모델이 본 곳 표시' })).toHaveCount(
      0,
    );
  }
  expect(wrong).toBeGreaterThan(0);
  expect(wrong).toBe(results.mistakes.length);
  expect(wrong).toBe(pairs.length / 2);

  const listToggle = page.getByRole('checkbox', { name: '목록 사진에 모델이 본 곳 표시' });
  await expect(listToggle).not.toBeChecked();
  await expect(page.locator('.wrong .explanation-thumb')).toHaveCount(0);
  // 서버는 한 번에 한 장만 만들지만, 한꺼번에 켠 목록에서도 지도가 있는 사진은 모두 받는다.
  await listToggle.check();
  let mapped = 0;
  let defects = 0;
  for (const m of results.mistakes) {
    const row = explained.find((p) => p.photoId === m.photo?.id)!;
    expect(row.answeredGood).toBe(m.prediction === '양품');
    if (row.answeredGood) continue;
    defects += 1;
    const answer = await until(
      '목록 사진의 지도',
      () => api<ExplanationResponse>(relative(row.explanationUrl)),
      (r) => r.reasonCode !== 'busy',
    );
    if (answer.available) mapped += 1;
  }
  // 양품으로 답한 사진에는 그림도 안내도 없다.
  await expect(page.locator('.wrong .explanation-thumb')).toHaveCount(mapped);
  await expect(page.locator('.wrong .ph-zoom').getByText('표시 없음')).toHaveCount(
    defects - mapped,
  );
  await listToggle.uncheck();
  // 두 답을 한 장씩 크게 열어 처음 상태를 확인한다. 모델이 한 가지로만 답했으면 그 답만 연다.
  let drawn = 0;
  for (const good of [true, false]) {
    const m = results.mistakes.find((x) => (x.prediction === '양품') === good);
    if (!m) continue;
    await page.getByRole('button', { name: `${m.name} 크게 보기` }).click();
    const dialog = page.getByRole('dialog');
    const zoomToggle = dialog.getByRole('checkbox', { name: '모델이 본 곳 표시' });
    await expect(zoomToggle).not.toBeChecked();
    await expect(dialog.getByText(NOTE)).toBeVisible();
    await zoomToggle.check();
    if ((await mapOrReason(dialog, dialog.locator('.heat-overlay[alt="모델이 본 곳"]'))) === 'map')
      drawn += 1;
    await page.keyboard.press('Escape');
  }
  expect(drawn).toBeGreaterThan(0);

  // 검사: 사진 넉 장을 검사하고 재검 화면에서 연다. 검사하는 동안에는 지도를 만들지 않는다.
  const form = new FormData();
  for (const i of [0, 1, 2, 3])
    form.append(
      'files',
      new Blob([new Uint8Array(partImage(900 + i, i % 2 === 0))]),
      `검사${i}.png`,
    );
  const start = await call<{ id: string }>(`${base}/models/${model}/inspections/upload`, {
    method: 'POST',
    body: form,
  });
  expect(start.status).toBeLessThan(300);
  const run = `${base}/inspections/${start.body.id}`;
  await until(
    '검사',
    () => api<{ state: string }>(run),
    (r) => ['completed', 'needs_review', 'failed', 'aborted'].includes(r.state),
  );
  const before = await rowsOf(run);
  const photos = await api<{ items: InspectionPhoto[] }>(run + '/photos');
  expect(photos.items.every((r) => r.explanationUrl?.endsWith('/explanation'))).toBe(true);

  const review = await openReview(page, id, start.body.id);
  const heading = review.getByRole('heading');
  await expect(heading).toContainText('No.');
  const shownAt = await heading.innerText();
  const toggle = review.getByRole('checkbox', { name: '모델이 본 곳 표시' });
  // 어느 답이든 사진을 있는 그대로 연다. 켜서 이어 본다.
  await expect(toggle).not.toBeChecked();
  await expect(review.locator('.explanation-layer')).toHaveCount(0);
  await capture(page, 'review-map-off');
  await toggle.check();
  await expect(review.getByText(NOTE)).toBeVisible();
  const layer = review.locator('.review-image img.explanation-layer');
  const shown = await mapOrReason(review, layer);
  expect(shown).toBe('map');
  const photo = review.locator('.review-image img.zs-photo').first();
  await expect
    .poll(() => photo.evaluate((i: HTMLImageElement) => i.complete && i.naturalWidth > 0))
    .toBe(true);
  await capture(page, 'review-map-on');
  await toggle.uncheck();
  await expect(layer).toHaveCount(0);
  await expect(heading).toHaveText(shownAt);
  await toggle.check();
  if (shown === 'map') await expect(layer).toBeVisible();
  await expect(heading).toHaveText(shownAt);

  // 화면을 다시 열면 켜 두었던 표시가 이어지지 않는다. 모델이 불량으로 답한 사진도 그대로 열린다.
  await openReview(page, id, start.body.id);
  const rejected = photos.items.filter((r) => r.prediction !== '양품').map((r) => `No. ${r.id}`);
  const number = async () => (await heading.innerText()).match(/No\. \d+/)?.[0] ?? '';
  await expect(heading).toContainText('No.');
  await expect(toggle).not.toBeChecked();
  for (let i = 1; i < photos.items.length && !rejected.includes(await number()); i++) {
    const left = await number();
    await page.keyboard.press(']');
    await expect.poll(number).not.toBe(left);
    await expect(toggle).not.toBeChecked();
  }
  expect(rejected).toContain(await number());
  await expect(layer).toHaveCount(0);
  await capture(page, 'review-defect-map-off');
  await toggle.check();
  if ((await mapOrReason(review, layer)) === 'map') await capture(page, 'review-defect-map-on');

  // 지도를 열고 끄는 동안 서버의 판정·순서·확정은 하나도 바뀌지 않았다.
  expect(await rowsOf(run)).toEqual(before);
  expect(errors).toEqual([]);
});
