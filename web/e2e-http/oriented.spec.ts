import { readFileSync } from 'node:fs';
import { expect, test } from '@playwright/test';
import { listZip } from '../src/domain/zip';
import { api, barImage, call, shot, until, upload } from './site-helpers';
import { openTool } from '../e2e/home';

/**
 * 진짜 백엔드의 회전 박스: 편집기에서 그리고 돌리고, 방향 있음, 내보내기, 회전 모델 학습, 결과와 새 사진 판정(축 정렬 크롭).
 * 사진과 박스는 모두 시험이 만든 합성 값이다. 학습은 실제 GetiTune 엔진(CPU)이다.
 */
type Photo = {
  id: string;
  name: string;
  revision: number;
  reviewed: boolean;
  boxes: { id: string; cls: string; rotated?: { angle: number; direction?: boolean | null } }[];
};

test('회전 박스: 그리고 돌리고 머리 방향을 정하고, 내보내고, 학습해 축 정렬 크롭까지', async ({
  page,
}) => {
  test.setTimeout(900_000);
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const { id } = await api<{ id: string }>('/projects', {
    name: 'e2e 회전 박스',
    task: 'detection',
  });
  await api(`/projects/${id}/labels`, { name: '긁힘' });
  const items = Array.from({ length: 40 }, (_, i) => ({
    name: `bar-${String(i).padStart(2, '0')}.png`,
    ...barImage(i),
  }));
  await upload(
    id,
    items.map((it) => ({ name: it.name, buffer: it.buffer })),
  );
  const list = async () =>
    (await api<{ items: Photo[] }>(`/projects/${id}/photos?limit=500`)).items.sort((a, b) =>
      a.name.localeCompare(b.name),
    );
  let photos = await list();

  // 앞의 38장은 서버 API로 회전 정답을 채운다 (사람이 확인한 것으로)
  for (const [i, p] of photos.entries()) {
    const it = items[i]!;
    if (i < 2) continue;
    await api(
      `/projects/${id}/photos/${p.id}/annotation`,
      {
        revision: p.revision,
        reviewed: true,
        boxes: [{ id: `b${i}`, cls: '긁힘', rotated: it.rotated, ...it.envelope }],
      },
      'PUT',
    );
  }

  // 편집기: 첫 사진에 회전 박스를 그린다
  await page.goto(`/p/${id}/data`);
  await page.getByRole('radio', { name: '회전 박스' }).check({ force: true });
  const stage = page.getByRole('group', { name: /마우스로 드래그/ });
  // 원본을 받기 전에는 잘못된 사진에 그리지 않도록 편집기가 입력을 막는다.
  await expect(stage).toHaveAttribute('aria-busy', 'false');
  await expect(page.getByRole('button', { name: '+ 박스 추가', exact: true })).toBeEnabled();
  const b = (await stage.boundingBox())!;
  await page.mouse.move(b.x + b.width * 0.3, b.y + b.height * 0.4);
  await page.mouse.down();
  await page.mouse.move(b.x + b.width * 0.7, b.y + b.height * 0.55, { steps: 6 });
  await page.mouse.up();
  const box = page.locator('button.box.rotated').first();
  await expect(box).toBeVisible({ timeout: 20_000 });
  // 편집은 화면에 바로, 저장은 잠시 뒤 묶어서: 저장됨을 기다린 뒤 서버 값을 읽는다
  await expect(page.locator('.save-line')).toContainText('저장됨');
  photos = await list();
  const first = photos[0]!;
  expect(first.boxes[0]?.rotated?.angle).toBe(0);
  await expect(page.locator('.rotated-controls')).toContainText('세로가 길면 −90°');
  await expect(page.locator('.rotated-controls')).toContainText('원형 손잡이');

  // 숫자로 각도: 30°. 서버가 저장한 값과 같다
  await box.focus();
  await page.getByLabel('각도 (도)').fill('30');
  await page.getByRole('button', { name: '적용' }).click();
  await expect
    .poll(async () => (await list())[0]?.boxes[0]?.rotated?.angle, { timeout: 20_000 })
    .toBe(30);
  await expect(box).toHaveAttribute('data-angle', '30');

  // 키보드: 마침표 1°, Shift+마침표 15°
  await box.click();
  await page.keyboard.press('.');
  await expect.poll(async () => (await list())[0]?.boxes[0]?.rotated?.angle).toBe(31);
  await page.keyboard.press('Shift+.');
  await expect.poll(async () => (await list())[0]?.boxes[0]?.rotated?.angle).toBe(46);

  // 회전 손잡이: 오른쪽 수평 방향으로 끌면 -90°로 접힌다
  await box.focus();
  const handle = page.locator('.rotate-handle').first();
  const hb = (await handle.boundingBox())!;
  const bb = (await box.boundingBox())!;
  await page.mouse.move(hb.x + hb.width / 2, hb.y + hb.height / 2);
  await page.mouse.down();
  await page.mouse.move(bb.x + bb.width + 40, bb.y + bb.height / 2, { steps: 8 });
  await page.mouse.up();
  await expect
    .poll(async () => Math.abs((await list())[0]?.boxes[0]?.rotated?.angle ?? 0), {
      timeout: 20_000,
    })
    .toBeGreaterThan(80);
  await shot(page, 'oriented-1-editor');

  // 방향 있음: 서버는 꺼진 프로젝트에서 방향을 받지 않는다
  const refused = await call(`/projects/${id}/photos/${first.id}/annotation`, {
    method: 'PUT',
    json: {
      revision: (await list())[0]!.revision,
      reviewed: true,
      boxes: [
        {
          id: 'x',
          cls: '긁힘',
          rotated: { cx: 64, cy: 64, width: 60, height: 12, angle: 0, direction: true },
          x: 34,
          y: 58,
          w: 60,
          h: 12,
        },
      ],
    },
  });
  expect(refused.status).toBe(422);
  await page.getByRole('checkbox', { name: '방향 있음' }).click();
  await expect
    .poll(
      async () => (await api<{ directionEnabled: boolean }>(`/projects/${id}`)).directionEnabled,
    )
    .toBe(true);
  await box.focus();
  await page.getByRole('button', { name: /머리 방향 정하기/ }).click();
  await expect.poll(async () => (await list())[0]?.boxes[0]?.rotated?.direction).toBe(true);
  await page.getByRole('button', { name: /머리 방향 뒤집기/ }).click();
  await expect.poll(async () => (await list())[0]?.boxes[0]?.rotated?.direction).toBe(false);
  await expect(page.locator('.head-arrow.back').first()).toBeVisible();
  await shot(page, 'oriented-2-direction');
  // 그린 것만으로는 확인되지 않는다. C로 확인해야 이 사진도 학습에 쓰인다.
  expect((await list())[0]!.reviewed).toBe(false);
  await page.keyboard.press('c');
  await expect.poll(async () => (await list())[0]!.reviewed).toBe(true);

  // 내보내기: 서버의 DOTA·YOLO OBB zip을 내려받고 안을 본다
  await openTool(page, '이름표 내보내기');
  const dl = page.waitForEvent('download');
  await page.getByRole('button', { name: 'DOTA로 내보내기' }).click();
  const file = await (await dl).path();
  const names = (listZip(new Uint8Array(readFileSync(file!))) ?? []).map((e) => e.name);
  expect(names.some((n) => n.startsWith('labelTxt/'))).toBe(true);
  expect(names).toContain('photos.json');
  await shot(page, 'oriented-3-exchange');

  // 학습: 확인한 사진이 10장 이상이고 모든 박스가 회전 박스다. 첫 사진도 확인 완료 상태다.
  const job = await api<{ id: string }>(`/projects/${id}/training`, {
    confirmations: ['pretrained_required'],
    advanced: { model: 'oriented_yolox_tiny', epochs: 40 },
  });
  const done = await until(
    '회전 모델 학습',
    () => api<{ state: string; error?: string }>(`/projects/${id}/jobs/${job.id}`),
    (j) => ['done', 'failed', 'stopped'].includes(j.state),
    780_000,
  );
  expect(done.state, done.error).toBe('done');

  // 결과: 회전 박스 지표와 겹쳐 그린 오검출
  await page.goto(`/p/${id}/result`);
  await expect(page.getByRole('heading', { name: '회전 박스 지표' })).toBeVisible({
    timeout: 60_000,
  });
  await expect(page.locator('.result-title')).toContainText('회전 박스 검출 (실험용)');
  const model = (await api<{ latestModelId: string }>(`/projects/${id}`)).latestModelId;
  const server = await api<{
    split: 'val' | 'test';
    orientedMetrics: { photos: number; budgets: { budget: number; angleMedian: number | null }[] };
  }>(`/projects/${id}/models/${model}/results`);
  expect(server.split).toBe('test');
  expect(server.orientedMetrics.photos).toBe(6);
  const panel = page.getByRole('heading', { name: '회전 박스 지표' }).locator('xpath=..');
  await expect(panel).toContainText(`시험 사진 ${server.orientedMetrics.photos}장`);
  await expect(panel).not.toContainText('검사 정책의 점수 하한');
  await expect(page.getByText('비교하려면 학습을 한 번 더 진행하십시오.')).toBeVisible();
  await expect(page.getByRole('button', { name: '학습 기록과 비교' })).toHaveCount(0);
  const row = server.orientedMetrics.budgets.find((r) => r.budget === 3)!;
  const tr = page
    .getByRole('heading', { name: '회전 박스 지표' })
    .locator('xpath=..')
    .locator('tr', { hasText: '3개 이하' });
  if (row.angleMedian !== null)
    await expect(tr).toContainText(`${(Math.round(row.angleMedian * 10) / 10).toFixed(1)}°`);
  const decision = page.getByTestId('decision-strip');
  // 놓친 불량이 있으면 큰 글자는 그 수를 말하고 금지는 옆의 `운영 검사 불가`가 말한다
  await expect(decision).toContainText(
    /운영 검사 불가|이 모델로 검사하지 마십시오\.|비운영 검사만 가능합니다\./,
  );
  await expect(decision).toContainText('승인된 사전 학습 파일을 사용하는 위치 검출 모델');
  await expect(page.locator('.usebar')).toContainText(
    '이 회전 박스 모델은 사전 학습을 지원하지 않아 운영 모델로 지정할 수 없습니다.',
  );
  await expect(page.getByRole('link', { name: '사전 학습 파일 등록' })).toHaveCount(0);
  await expect(page.getByTestId('dense-reading')).not.toContainText(
    /사전 학습을 꺼|사전 학습을 켜/,
  );
  await page
    .locator('#pass-evidence')
    .getByRole('button', { name: /근거 보기/ })
    .click();
  await expect(page.getByTestId('routing-forecast')).toContainText('사전 학습을 지원하지 않아');
  await expect(page.getByTestId('routing-forecast')).not.toContainText('가장 빠른 방법');
  await page
    .locator('#pass-evidence')
    .getByRole('button', { name: /근거 보기/ })
    .click();
  await shot(page, 'oriented-4-results');
  const chart = page.getByTestId('threshold-preview');
  // 놓친 불량이 없는 모델이면 판정 기준이 한 줄로 접혀 있다
  await expect(chart).toBeAttached();
  const folded = page.getByTestId('threshold-fold').locator('summary');
  if (await folded.count()) await folded.click();
  const range = chart.getByRole('slider', { name: '판정 기준' });
  await range.press('End');
  const scores = page.locator('.tp-cost-photos button > span:last-child');
  const missed = Number.parseInt(await chart.locator('[data-cell="defect-pass"]').innerText(), 10);
  await expect(chart.locator('[data-tile="missed"] .tp-num')).toHaveText(`${missed}장`);
  await expect(scores).toHaveCount(missed);
  for (const score of await scores.all()) {
    await expect(score).toHaveText(/^(최고 박스 확신도 .+%.*|박스 없음)$/);
    expect(
      await score.evaluate(
        (e) => e.scrollWidth <= e.clientWidth && e.scrollHeight <= e.clientHeight,
      ),
    ).toBe(true);
  }
  if (missed > 0) {
    const lane = chart.locator('g[data-lane]').first();
    const counts = lane.locator('.sh-missed-mark text');
    const values = (await counts.allTextContents()).map(Number);
    expect(values.reduce((sum, n) => sum + n, 0)).toBe(missed);
    const zoneBottom = await lane
      .locator('.sh-zone-label')
      .evaluateAll((nodes) =>
        Math.max(...nodes.map((node) => node.getBoundingClientRect().bottom)),
      );
    expect(Number.isFinite(zoneBottom)).toBe(true);
    for (const count of await counts.all()) {
      expect((await count.boundingBox())!.y).toBeGreaterThan(zoneBottom);
    }
    // 검증 사진 6장은 점수까지 한 번에 보인다.
    expect(
      await chart.locator('.tp-cost-photos').evaluate((e) => e.scrollHeight <= e.clientHeight),
    ).toBe(true);
    await scores.first().scrollIntoViewIfNeeded();
    await shot(page, 'oriented-4-missed', false);
  }
  await chart.getByRole('button', { name: /^저장된 판정 기준 / }).click();

  // 새 사진 판정: 축 정렬 판정과 정방향 불가를 서버 응답대로 보인다
  const fresh = barImage(77);
  const form = new FormData();
  form.append('file', new Blob([new Uint8Array(fresh.buffer)]), 'fresh.png');
  const predicted = await fetch(
    `${process.env.MV_E2E_BACKEND_URL}/api/v2/projects/${id}/models/${model}/predict`,
    {
      method: 'POST',
      headers: { 'X-Vision-Token': process.env.MV_E2E_BACKEND_TOKEN! },
      body: form,
    },
  );
  const verdict = (await predicted.json()) as {
    boxes: { cls: string; confidence: number | null }[];
    truncated?: boolean;
    alignment: { verdict: string; reason?: string };
    upright: { verdict: string; reason: string };
  };
  // 정방향은 승인되지 않아 항상 재검이다. 후보를 하나로 확정할 수 없으면 one_part_required이다.
  expect(verdict.upright.verdict).toBe('REVIEW');
  expect(['direction_unverified', 'one_part_required']).toContain(verdict.upright.reason);
  const [chooser] = await Promise.all([
    page.waitForEvent('filechooser', { timeout: 30_000 }),
    page.locator('#testdrop').getByRole('button', { name: '사진 선택' }).click({ timeout: 30_000 }),
  ]);
  await chooser.setFiles({ name: 'fresh.png', mimeType: 'image/png', buffer: fresh.buffer });
  const section = page.getByRole('region', { name: '회전 박스 판정' });
  await expect(section).toBeVisible({ timeout: 60_000 });
  await expect(section.getByText('사용할 수 없음')).toBeVisible();
  const output = page.locator('#testres');
  const trial = output.getByText('비운영 검사 · 현장 판정 아님');
  await expect(trial).toBeVisible();
  const badge = (await trial.boundingBox())!;
  const image = (await output.locator('.ph').boundingBox())!;
  expect(badge.y).toBeGreaterThanOrEqual(64);
  expect(badge.y + badge.height).toBeLessThanOrEqual(image.y);
  const captions = output.locator('.photo-box-caption');
  await expect(captions).toHaveCount(verdict.boxes.length);
  await expect(output.locator('.ph .photo-box-caption')).toHaveCount(0);
  for (const [index, box] of verdict.boxes.entries()) {
    await expect(captions.nth(index)).toContainText(box.cls);
    await expect(captions.nth(index)).toContainText('확신도');
    if (box.confidence !== null) {
      const confidence = await section
        .locator('tbody tr')
        .nth(index)
        .locator('td')
        .first()
        .innerText();
      expect(confidence).toMatch(/%/);
      await expect(captions.nth(index)).toContainText(confidence);
    }
    const rect = (await captions.nth(index).boundingBox())!;
    expect(rect.y).toBeGreaterThanOrEqual(image.y + image.height - 1);
  }
  if (verdict.boxes.length > 1) {
    const choices = output
      .getByRole('list', { name: '검출한 불량 후보와 확신도' })
      .getByRole('button');
    await expect(choices).toHaveCount(verdict.boxes.length);
    await choices.nth(1).click();
    await expect(choices.nth(1)).toHaveAttribute('aria-pressed', 'true');
    await expect(output.locator('.ph polygon[stroke-dasharray="7 4"]')).toHaveCount(
      verdict.boxes.length - 1,
    );
    await choices.nth(1).press('Space');
    await expect(choices.nth(1)).toHaveAttribute('aria-pressed', 'false');
    await expect(output.locator('.ph polygon[stroke-dasharray]')).toHaveCount(0);
    await expect(output.locator('.ph polygon')).toHaveCount(verdict.boxes.length);
  }
  // 서버의 이유 코드는 화면에 보이지 않고, 사용자에게는 한국어 문장으로 보인다
  if (verdict.upright.reason === 'one_part_required') {
    await expect(
      section.getByText('정렬할 부품 하나를 확정할 수 없어 정방향을 만들 수 없습니다.'),
    ).toBeVisible();
    const reason = verdict.truncated
      ? '검출 후보 수가 한도를 넘어'
      : verdict.boxes.length === 0
        ? '검출 후보가 없습니다'
        : `검출 후보가 ${verdict.boxes.length}개입니다. 같은 부품에 박스가 겹쳤는지`;
    await expect(section.getByText(reason)).toBeVisible();
  } else {
    await expect(section.getByText(/머리·꼬리 방향을 확인하지 못해/)).toBeVisible();
  }
  await expect(section).not.toContainText(
    /one_part_required|direction_unverified|사진 가장자리에서 잘렸습니다/,
  );
  if (verdict.alignment.verdict === 'ALIGNED') {
    await expect(section.getByText('정렬됨')).toBeVisible();
    await expect(section.getByRole('img', { name: /축 정렬 크롭/ })).toBeVisible({
      timeout: 30_000,
    });
    const crop = page.waitForEvent('download');
    await section.getByRole('button', { name: /크롭 PNG 내려받기/ }).click();
    expect((await crop).suggestedFilename()).toBe('fresh-축정렬.png');
  } else {
    await expect(section.getByText('재검')).toBeVisible();
    const refusedCrop = await fetch(
      `${process.env.MV_E2E_BACKEND_URL}/api/v2/projects/${id}/models/${model}/aligned-crop`,
      {
        method: 'POST',
        headers: { 'X-Vision-Token': process.env.MV_E2E_BACKEND_TOKEN! },
        body: form,
      },
    );
    expect(refusedCrop.status).toBe(409);
  }
  // 정방향은 어느 경우에도 요청하면 거절한다
  const upright = await fetch(
    `${process.env.MV_E2E_BACKEND_URL}/api/v2/projects/${id}/models/${model}/aligned-crop?mode=upright`,
    {
      method: 'POST',
      headers: { 'X-Vision-Token': process.env.MV_E2E_BACKEND_TOKEN! },
      body: form,
    },
  );
  expect(upright.status).toBe(409);
  await shot(page, 'oriented-5-judgment');
  await page.goto(`/p/${id}/operate`);
  await expect(
    page.getByText('운영 모델로 지정할 수 있는 모델이 없습니다', { exact: true }),
  ).toBeVisible();
  await expect(
    page.getByText(/사전 학습을 지원하지 않아 운영 모델로 지정할 수 없습니다/).first(),
  ).toBeVisible();
  await expect(page.getByRole('link', { name: '사전 학습 파일 등록' })).toHaveCount(0);
  await page.goto(`/p/${id}/operate/model`);
  await page.getByRole('button', { name: '평가·설정 보기' }).click();
  await expect(page.getByText(/사전 학습을 지원하지 않아 처음부터 학습했습니다/)).toBeVisible();
  await expect(page.getByRole('button', { name: '운영 모델로 지정…' })).toHaveCount(0);
  await page.getByRole('button', { name: '지정 제한 확인…', exact: true }).first().click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog).toContainText('사전 학습을 지원하지 않아 운영 모델로 지정할 수 없습니다.');
  await expect(dialog.getByLabel('지정 사유', { exact: true })).toBeDisabled();
  await expect(
    dialog.getByRole('button', { name: '운영 모델로 지정', exact: true }),
  ).toBeDisabled();
  await dialog.getByText('자세히: 바뀌는 것과 판정 기준').click();
  await expect(dialog).not.toContainText('평가 사진의 불량 중 0장이 합격 후보입니다');
  const forecast = dialog.getByTestId('routing-forecast');
  // 지정할 수 없는 이유는 창 전체에서 한 번만 말한다.
  await expect(dialog.getByText(/사전 학습을 지원하지 않아/)).toHaveCount(1);
  await expect(forecast.locator('p').first()).toContainText(
    '회전 박스 모델에는 자동 합격을 제공하지 않으므로 합격 후보도 사람이 확인합니다.',
  );
  await expect(dialog).not.toContainText(/가장 빠른 방법|사유를 적으십시오|파일을 등록한 뒤/);
  expect(errors).toEqual([]);
});

test('회전 박스의 긴 이름과 각도는 맞춤과 100%에서 손잡이와 겹치지 않습니다', async ({ page }) => {
  const cls = '보호판 표면에 남은 푸른 얼룩';
  const { id } = await api<{ id: string }>('/projects', {
    name: '가장자리 회전 표시',
    task: 'detection',
  });
  await api(`/projects/${id}/labels`, { name: cls });
  const sample = barImage(2);
  await upload(id, [{ name: 'bar.png', buffer: sample.buffer }]);
  const {
    items: [photo],
  } = await api<{ items: Photo[] }>(`/projects/${id}/photos`);
  await api(
    `/projects/${id}/photos/${photo!.id}/annotation`,
    {
      revision: photo!.revision,
      reviewed: true,
      boxes: [{ id: 'bar', cls, rotated: sample.rotated, ...sample.envelope }],
    },
    'PUT',
  );
  await page.goto(`/p/${id}/data`);
  const stage = page.getByRole('group', { name: /마우스로 드래그/ });
  const box = stage.getByRole('button', { name: new RegExp(cls) });
  await box.click();
  await expect(page.locator('.boxlist .sel')).toContainText(cls);
  for (const mode of ['맞춤', '100%']) {
    await page.getByRole('button', { name: mode, exact: true }).click();
    if (mode === '100%')
      await expect
        .poll(async () => Math.round((await stage.boundingBox())!.width))
        .toBe(sample.size);
    await expect(box.locator('.bl')).toHaveText(cls);
    await expect(box.locator('.angle-badge')).toHaveText('-6°');
    await expect
      .poll(() =>
        box.evaluate((b) => {
          const stage = b.closest('.stage')!.getBoundingClientRect();
          const markers = Array.from(
            b.querySelectorAll('.bl,.angle-badge,.corner-handle,.rotate-handle'),
            (el) => el.getBoundingClientRect(),
          );
          return (
            markers.length === 7 &&
            markers
              .slice(0, 2)
              .every(
                (m, i) =>
                  m.left >= stage.left &&
                  m.right <= stage.right &&
                  m.top >= stage.top &&
                  m.bottom <= stage.bottom &&
                  markers
                    .slice(i + 1)
                    .every(
                      (n) =>
                        n.left >= m.right ||
                        n.right <= m.left ||
                        n.top >= m.bottom ||
                        n.bottom <= m.top,
                    ),
              )
          );
        }),
      )
      .toBe(true);
  }
});
