import { capture } from '../e2e-support/assist';
import { expect, test } from '@playwright/test';
import { api, call, seedDetection, shot, trainFast, until } from './site-helpers';

type Calibration = {
  status: string;
  truthBoxes: number;
  validationPhotos: number;
  budgets: {
    budget: number;
    threshold: number | null;
    pointingRecall: number;
    medianProposals: number;
  }[];
};

/**
 * 진짜 백엔드의 사전 박스: 합성 사진 160장으로 YOLOX를 학습(CPU)하고, 예산 계산 → 사전 박스 → 편집기 검수까지 걷는다.
 * 사진은 모두 시험이 만든 합성 PNG이고 캡처에 고객 자료는 없다.
 */
test('사전 박스: 예산 계산, 만들기, 편집기에서 채택·제외·확인을 서버에 남긴다', async ({
  page,
}) => {
  test.setTimeout(1_800_000);
  const { id } = await seedDetection('e2e 사전 박스');
  let modelId = await trainFast(id);

  await page.goto(`/p/${id}/data`);
  const panel = page.locator('.prelabel-panel');
  await expect(panel).toBeVisible();
  await expect(panel.getByText(/사전 박스 · 제안할 사진이 없습니다/)).toBeVisible();
  await panel.locator('summary').first().click();
  await shot(page, 'prelabel-1-start');

  const startRecommended = page.getByRole('button', { name: /^사전 박스 만들기 \(/ });
  let calibration: Calibration;
  // 이 서버는 사전 학습 가중치 없이 CPU에서 10회차(300걸음)만 학습한다. 그 결과는 실행마다 크게 달라서
  // (같은 절차의 검증 mAP50이 0.01에서 1.0까지 나왔다) 검증 사진 어디에서도 점수 하한을 넘는 박스를 내지
  // 못한 모델이 나오기도 한다. 그때 제품은 기준값을 비워 두고 다시 학습하라고 안내한다. 이 시험은 사전
  // 박스의 흐름을 걷는 시험이지 그 학습의 품질을 재는 시험이 아니므로, 안내대로 다시 학습해 이어 간다.
  const unusable: string[] = [];
  for (;;) {
    const server = await api<{ status: string; budgets: unknown[] }>(
      `/projects/${id}/models/${modelId}/prelabel-calibration`,
    );
    expect(server.status).toBe('not_calibrated');
    await expect(panel).toContainText('아직 사전 박스 기준을 계산하지 않았습니다');
    await page
      .getByRole('button', { name: '검증 사진으로 사전 박스 기준 계산', exact: true })
      .click();
    await expect(page.getByRole('progressbar')).toBeVisible();
    await expect(panel.getByText('다른 개수 선택')).toBeVisible({ timeout: 300_000 });
    await expect(startRecommended).toHaveCount(0);
    calibration = await api<Calibration>(`/projects/${id}/models/${modelId}/prelabel-calibration`);
    expect(calibration.status).toBe('ready');
    // 한 장에 정답이 여러 개일 수 있어 불량 사진 수와 정답 박스 수를 구별한다.
    expect(calibration.truthBoxes).toBeGreaterThan(0);
    if (calibration.budgets.find((b) => b.budget === 3)!.threshold !== null) break;
    unusable.push(JSON.stringify(calibration.budgets.map((b) => [b.budget, b.threshold])));
    expect(
      unusable.length,
      `학습을 ${unusable.length}번 했지만 사진당 3개 예산의 기준을 얻지 못했습니다: ${unusable.join(' ')}`,
    ).toBeLessThan(4);
    modelId = await trainFast(id);
    await page.reload();
    await expect(panel).toBeVisible();
    await panel.locator('summary').first().click();
  }
  test.info().annotations.push({
    type: '기준을 얻지 못해 다시 학습한 횟수',
    description: `${unusable.length}${unusable.length ? ` (${unusable.join(' ')})` : ''}`,
  });
  const three = calibration.budgets.find((b) => b.budget === 3)!;
  const found = Math.round(three.pointingRecall * calibration.truthBoxes);
  await expect(panel).toContainText(
    `검증 사진 ${calibration.validationPhotos}장 · 불량 ${calibration.truthBoxes}개 중 ${found}개 위치를 찾았습니다.`,
  );
  await page.getByText('다른 개수 선택').click();
  await expect(page.getByRole('radio', { name: /잘못된 박스 사진당 평균 3개 이하/ })).toBeVisible();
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
  // 기준 계산은 이미 끝났으므로 다시 연 화면에서는 일반 버튼 표시 제한을 그대로 적용한다.
  await expect(startRecommended).toBeVisible();
  await expect(panel).toContainText('미확인이고 박스가 없는 사진 1장에 제안합니다.');
  // 기준을 하나도 얻지 못한 모델의 화면은 실제 학습의 운에 맡기지 않고 서버의 응답을 바꿔 매번 확인한다.
  // 비어 있는 기준값을 그대로 보이지 않고, 만들기 단추를 내지 않으며, 다시 학습하라고 안내한다.
  const calibrationPath = `**/models/${modelId}/prelabel-calibration`;
  await page.route(calibrationPath, async (route) => {
    const response = await route.fetch();
    const body = (await response.json()) as Calibration;
    await route.fulfill({
      response,
      json: {
        ...body,
        budgets: body.budgets.map((b) => ({
          ...b,
          threshold: null,
          falsePerPhoto: 0,
          pointingRecall: 0,
          iou50Recall: 0,
          medianProposals: 0,
          p90Proposals: 0,
          truncatedPhotos: 0,
        })),
      },
    });
  });
  await page.reload();
  await expect(panel).toContainText(
    '검증 사진에서 제안할 박스를 찾지 못했습니다. 직접 박스를 그려 확인한 뒤 다시 학습하십시오.',
  );
  await expect(page.getByRole('button', { name: /^사전 박스 만들기/ })).toHaveCount(0);
  await panel.getByText('다른 개수 선택').click();
  const budgetRows = panel.locator('.budget-row');
  await expect(budgetRows).toHaveCount(calibration.budgets.length);
  await expect(budgetRows.getByRole('radio', { disabled: true })).toHaveCount(
    calibration.budgets.length,
  );
  await expect(budgetRows.getByText('이 기준에서는 표시할 제안이 없습니다.')).toHaveCount(
    calibration.budgets.length,
  );
  await expect(panel).not.toContainText('null');
  await page.unroute(calibrationPath);
  await page.reload();
  await expect(startRecommended).toBeVisible();
  await expect(panel).toContainText('미확인이고 박스가 없는 사진 1장에 제안합니다.');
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
  await page.unrouteAll({ behavior: 'wait' });
  await page.getByText('다른 개수 선택').click();

  await page.getByRole('radio', { name: /잘못된 박스 사진당 평균 3개 이하/ }).check();
  await page
    .getByRole('button', { name: /^사전 박스 만들기 \(잘못된 박스 사진당 평균 3개 이하/ })
    .click();
  await expect(
    page.getByText(/사진 1장을 처리했습니다. 사전 박스가 없는 사진도 직접 확인하십시오/),
  ).toBeVisible({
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
    await expect(page.getByText('이 사진에는 채택한 사전 박스가 없습니다')).toBeVisible();
  } else {
    await expect(page.locator('.box.proposal')).toHaveCount(count);
    await expect(page.locator('.box.proposal').first()).toHaveCSS('border-top-style', 'dashed');
    await shot(page, 'prelabel-3-editor');
    await page.keyboard.press('o');
    await expect(page.locator('.box.proposal').first()).toBeHidden();
    await expect(page.locator('.proposal-side .row button:disabled')).toHaveCount(3);
    await page.keyboard.press('a');
    await page.keyboard.press('r');
    const hidden = await api<{
      photo: { boxes: unknown[] };
      batch: { counters: { accepted: number; rejected: number } };
    }>(`/projects/${id}/photos/${target.id}/prelabel`);
    expect(hidden.photo.boxes).toHaveLength(humanBefore);
    expect(hidden.batch.counters).toMatchObject({ accepted: 0, rejected: 0 });
    await page.keyboard.press('o');
    await expect(page.locator('.box.proposal').first()).toBeVisible();
    // 한 사진의 채택 응답이 늦어도 다른 사진을 잠그거나 거기에 박스를 표시하지 않는다.
    let finishSave = () => {};
    const saving = new Promise<void>((resolve) => {
      finishSave = resolve;
    });
    const reviewPath = '**/prelabel/*/review';
    await page.route(reviewPath, async (route) => {
      if (route.request().postDataJSON().action === 'accept') await saving;
      await route.continue();
    });
    const request = page.waitForRequest(
      (r) => r.url().endsWith('/review') && r.postDataJSON()?.action === 'accept',
    );
    await expect(page.getByRole('button', { name: /^채택/ }).first()).toBeEnabled();
    await page.keyboard.press('a');
    await request;
    try {
      await expect(page.getByText('검수 기록을 저장하고 있습니다.')).toBeVisible();
      await page.getByRole('button', { name: /part-001\.png/ }).click();
      await expect(page.locator('.proposal-side')).toHaveCount(0);
      await expect(page.getByRole('button', { name: '+ 박스 추가', exact: true })).toBeEnabled();
    } finally {
      finishSave();
    }
    await until(
      '앞 사진 채택',
      () =>
        api<{ batch: { counters: { accepted: number } } }>(
          `/projects/${id}/photos/${target.id}/prelabel`,
        ),
      (v) => v.batch.counters.accepted === 1,
      20000,
    );
    await expect(page.locator('.proposal-side')).toHaveCount(0);
    await page.unrouteAll({ behavior: 'wait' });
    await page.getByRole('button', { name: /part-000\.png/ }).click();
    await expect(page.locator('.box.proposal')).toHaveCount(count - 1);
    const afterAccept = await api<{
      photo: { boxes: { w: number; id: string }[] };
      batch: { counters: { accepted: number } };
    }>(`/projects/${id}/photos/${target.id}/prelabel`);
    expect(afterAccept.photo.boxes.length).toBe(humanBefore + 1);
    expect(afterAccept.batch.counters.accepted).toBe(1);
    // 사진 너비와 같은 박스도 줄일 수 있다. 크기를 바꿔 저장해도 사진 확인은 끝나지 않는다.
    const accepted = afterAccept.photo.boxes.at(-1)!;
    await page.locator('.boxlist li button[data-key^="bs-"]').last().click();
    const saved = page.waitForResponse(
      (r) =>
        r.request().method() === 'PUT' && r.url().endsWith('/photos/' + target.id + '/annotation'),
      { timeout: 15000 },
    );
    // 편집기가 바뀐 사진의 수정 번호로 사전 박스 목록을 다시 읽은 뒤 제외한다.
    const refreshed = page.waitForResponse('**/photos/' + target.id + '/prelabel');
    await page.keyboard.press('Control+Shift+ArrowLeft');
    const response = await saved;
    expect(response.ok()).toBe(true);
    const written = (await response.json()).photo;
    expect(written.reviewed).toBe(false);
    const updated = await refreshed;
    expect((await updated.json()).photo.revision).toBe(written.revision);
    await expect(page.locator('.save-line')).toContainText('저장됨');
    const edited = await api<{
      photo: { reviewed: boolean; boxes: { w: number; id: string }[] };
      batch: { confirmedAt: string | null };
    }>(`/projects/${id}/photos/${target.id}/prelabel`);
    expect(edited.photo.boxes.find((b) => b.id === accepted.id)?.w).toBeLessThan(accepted.w);
    expect(edited.photo.reviewed).toBe(false);
    expect(edited.batch.confirmedAt).toBeNull();
    for (let left = count - 1; left > 0; left--) {
      await page.keyboard.press('r');
      await expect(page.locator('.box.proposal')).toHaveCount(left - 1);
    }
  }
  // 사진이 나온 뒤 0.4초가 지나 시작한 누름만 세고, 박스가 없는 줄여 본 사진은 한 번 더 눌러야 저장한다.
  await page.waitForTimeout(500);
  await page.keyboard.press('c');
  if (count === 0) {
    await page.waitForTimeout(1100);
    await page.keyboard.press('c');
  }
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
  // 확인하면 다음 사진이 열린다. 기록은 확인한 사진의 옆 칸에 있다.
  await page.getByRole('button', { name: /part-000\.png/ }).click();
  await page.getByText('검수 기록').click();
  await expect(page.getByText(/활성 검수 시간/)).toBeVisible();
  await shot(page, 'prelabel-4-confirmed');
});
