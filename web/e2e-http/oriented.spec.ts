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

  // 숫자로 각도: 30°. 서버가 저장한 값과 같다
  await box.focus();
  await page.getByLabel('각도 (도)').fill('30');
  await page.getByRole('button', { name: '적용' }).click();
  await expect
    .poll(async () => (await list())[0]?.boxes[0]?.rotated?.angle, { timeout: 20_000 })
    .toBe(30);
  await expect(box).toHaveAttribute('data-angle', '30');

  // 키보드: 마침표 1°, Shift+마침표 15°
  await box.focus();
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
  const model = (await api<{ latestModelId: string }>(`/projects/${id}`)).latestModelId;
  const server = await api<{
    orientedMetrics: { budgets: { budget: number; angleMedian: number | null }[] };
  }>(`/projects/${id}/models/${model}/results`);
  const row = server.orientedMetrics.budgets.find((r) => r.budget === 3)!;
  const tr = page
    .getByRole('heading', { name: '회전 박스 지표' })
    .locator('xpath=..')
    .locator('tr', { hasText: '3개 이하' });
  if (row.angleMedian !== null)
    await expect(tr).toContainText(`${(Math.round(row.angleMedian * 10) / 10).toFixed(1)}°`);
  await shot(page, 'oriented-4-results');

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
    alignment: { verdict: string; reason?: string };
    upright: { verdict: string; reason: string };
  };
  // 정방향은 승인되지 않아 항상 재검이다. 이유는 후보를 못 찾았으면 one_part_required, 찾았으면 direction_unverified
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
  // 서버의 이유 코드는 화면에 보이지 않고, 사용자에게는 한국어 문장으로 보인다
  await expect(
    section.getByText(/머리·꼬리 방향을 확인하지 못해|부품 하나를 찾지 못해/),
  ).toBeVisible();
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
  expect(errors).toEqual([]);
});
