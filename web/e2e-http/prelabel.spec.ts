import { capture } from '../e2e-support/assist';
import { expect, test } from '@playwright/test';
import { api, call, seedDetection, shot, trainFast, until } from './site-helpers';

/**
 * 진짜 백엔드의 사전 박스: 합성 사진 160장으로 YOLOX를 학습(CPU)하고, 예산 계산 → 사전 박스 → 편집기 검수까지 걷는다.
 * 사진은 모두 시험이 만든 합성 PNG이고 캡처에 고객 자료는 없다.
 */
test('사전 박스: 예산 계산, 만들기, 편집기에서 채택·제외·확인을 서버에 남긴다', async ({
  page,
}) => {
  test.setTimeout(900_000);
  const { id } = await seedDetection('e2e 사전 박스');
  const modelId = await trainFast(id);

  await page.goto(`/p/${id}/data`);
  const panel = page.locator('.prelabel-panel');
  await expect(panel).toBeVisible();
  await shot(page, 'prelabel-1-start');

  const server = await api<{ status: string; budgets: unknown[] }>(
    `/projects/${id}/models/${modelId}/prelabel-calibration`,
  );
  expect(server.status).toBe('not_calibrated');
  await expect(panel).toContainText('아직 검증 사진으로 예산을 계산하지 않았습니다');
  await page.getByRole('button', { name: '예산 계산', exact: true }).click();
  await expect(page.getByRole('progressbar')).toBeVisible();
  const startRecommended = page.getByRole('button', { name: /^사전 박스 만들기 \(/ });
  await expect(startRecommended).toBeVisible({ timeout: 300_000 });
  const calibration = await api<{
    status: string;
    budgets: {
      budget: number;
      threshold: number | null;
      pointingRecall: number;
      medianProposals: number;
    }[];
  }>(`/projects/${id}/models/${modelId}/prelabel-calibration`);
  expect(calibration.status).toBe('ready');
  const three = calibration.budgets.find((b) => b.budget === 3)!;
  // 서버가 잰 적중을 한 문장으로 ("결함 10개 중 약 n개"), 개수 선택은 접힘 안
  const tenths = Math.round(three.pointingRecall * 10);
  await expect(panel).toContainText(
    tenths > 0
      ? `결함 10개 중 약 ${tenths}개를 미리 찾았습니다`
      : '이 개수로는 검증 사진에서 미리 찾은 결함이 없습니다',
  );
  await page.getByText('다른 개수 선택').click();
  await expect(page.getByRole('radio', { name: /사진당 잘못된 박스 3개/ })).toBeVisible();
  await shot(page, 'prelabel-2-budget');

  // 사전 박스는 확인하지 않았고 박스가 없는 사진에 만든다: 한 장만 확인을 풀어 대상으로 만든다.
  const photos = await api<{ items: { id: string; name: string; revision: number }[] }>(
    `/projects/${id}/photos?limit=500`,
  );
  const target = photos.items.find((p) => p.name === 'part-000.png')!;
  const reopened = await call(`/projects/${id}/photos/${target.id}/annotation`, {
    method: 'PUT',
    json: { revision: target.revision, reviewed: false, boxes: [] },
  });
  expect(reopened.status).toBe(200);

  // Reload the externally reopened photo so the editor sees the same revision as the queue.
  await page.reload();
  const order = page.getByRole('checkbox', { name: '추천 순서' });
  await expect(order).not.toBeChecked();
  await capture(page, 'detection-order-off');
  const ranking = page.waitForResponse((r) => r.url().includes('/label-queue'));
  await order.check();
  const reply = await ranking;
  expect(reply.ok()).toBe(true);
  const ranked = (await reply.json()).items[0];
  expect(ranked.photoId).toBe(target.id);
  await page.locator('.strip button').first().click();
  await expect(page.getByText(ranked.reasons[0], { exact: true })).toBeVisible();
  await capture(page, 'detection-order');
  await order.uncheck();
  // Empty and refused states use controlled replies after verifying the real model's order.
  let nextState = 'empty';
  let release = () => {};
  const hold = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route('**/label-queue', async (route) => {
    await hold;
    if (nextState === 'empty')
      await route.fulfill({
        json: {
          modelId,
          comparisonModelId: null,
          totalCandidates: 0,
          referencePhotos: 0,
          items: [],
        },
      });
    else
      await route.fulfill({
        status: 409,
        json: {
          code: 'queue_busy',
          message: '다른 라벨 순서를 계산하고 있습니다. 잠시 후 다시 요청하십시오.',
        },
      });
  });
  await order.check();
  await expect(page.getByText('확인할 사진의 순서를 계산하고 있습니다.')).toBeVisible();
  await capture(page, 'order-loading');
  release();
  await expect(page.getByText('추천할 사진이 없습니다.')).toBeVisible();
  await capture(page, 'order-empty');
  await order.uncheck();
  nextState = 'busy';
  await order.check();
  await expect(page.getByText(/다른 라벨 순서를 계산하고 있습니다/)).toBeVisible();
  await capture(page, 'order-refused');
  await order.uncheck();
  await page.unroute('**/label-queue');
  await page.getByText('다른 개수 선택').click();

  await page.getByRole('radio', { name: /사진당 잘못된 박스 3개/ }).check();
  await page
    .getByRole('button', { name: /^사전 박스 만들기 \(잘못된 박스 사진당 3개 이하/ })
    .click();
  await expect(page.getByText(/사전 박스: 사진 1장에 만들었습니다/)).toBeVisible({
    timeout: 120_000,
  });
  const projectNow = await api<{ latestPrelabelJobId: string }>(`/projects/${id}`);
  const job = await api<{ state: string; completedPhotos: number; budget: number }>(
    `/projects/${id}/jobs/${projectNow.latestPrelabelJobId}`,
  );
  expect(job).toMatchObject({ state: 'done', completedPhotos: 1, budget: 3 });

  // 편집기: 해당 사진을 연다
  await page.reload();
  await page.getByRole('button', { name: /part-000\.png/ }).click();
  const proposed = await api<{
    batch: {
      jobId: string;
      proposals: { id: string; status: string }[];
      counters: { shown: number };
    };
    photo: { boxes: unknown[] };
  }>(`/projects/${id}/photos/${target.id}/prelabel`);
  const humanBefore = proposed.photo.boxes.length;
  const count = proposed.batch.proposals.length;
  if (count === 0) {
    // 제안이 0개인 사진도 확인 대기다: 바로 확인을 완료한다
    await expect(page.getByText('이 사진에는 제안이 없습니다')).toBeVisible();
  } else {
    await expect(page.locator('.box.proposal')).toHaveCount(count);
    await expect(page.locator('.box.proposal').first()).toHaveCSS('border-top-style', 'dashed');
    await shot(page, 'prelabel-3-editor');
    await page.keyboard.press('a');
    await expect(page.locator('.box.proposal')).toHaveCount(count - 1);
    const afterAccept = await api<{
      photo: { boxes: unknown[] };
      batch: { counters: { accepted: number } };
    }>(`/projects/${id}/photos/${target.id}/prelabel`);
    expect(afterAccept.photo.boxes.length).toBe(humanBefore + 1);
    expect(afterAccept.batch.counters.accepted).toBe(1);
    for (let left = count - 1; left > 0; left--) {
      await page.keyboard.press('r');
      await expect(page.locator('.box.proposal')).toHaveCount(left - 1);
    }
  }
  await page.keyboard.press('c');
  await until(
    '사진 확인 완료',
    () =>
      api<{ batch: { confirmedAt: string | null; counters: { shown: number; activeMs: number } } }>(
        `/projects/${id}/photos/${target.id}/prelabel`,
      ),
    (v) => v.batch.confirmedAt !== null,
    20_000,
  );
  const done = await api<{
    batch: { counters: { shown: number; activeMs: number; rejected: number } };
  }>(`/projects/${id}/photos/${target.id}/prelabel`);
  expect(done.batch.counters.shown).toBe(count);
  expect(done.batch.counters.activeMs).toBeGreaterThan(0);
  await page.getByText('검수 기록').click();
  await expect(page.getByText(/활성 검수 시간/)).toBeVisible();
  await shot(page, 'prelabel-4-confirmed');
});
