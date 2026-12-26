import { expect, test } from '@playwright/test';
import { listZip } from '../src/domain/zip';
import { partImage } from './images';
import {
  api,
  backend,
  call,
  confirmScratchStart,
  shot,
  token,
  until,
  upload,
} from './site-helpers';
import { openTool } from '../e2e/home';

/**
 * 진짜 백엔드의 결함 생성: 사진과 이름표의 미리보기(SYNTHETIC 표지, 마스크), 합성 사진이 실제 사진·이름표에 세어지지 않음,
 * 고급 학습의 합성 전용 모드, 서버가 기록한 사진 수. 사진은 모두 시험이 만든 합성 값이다.
 */
test('결함 생성: 양품에 만든 미리보기는 실제 사진에 세지 않고, 합성 전용으로 학습한 모델의 수를 서버 값 그대로 보인다', async ({
  page,
}) => {
  test.setTimeout(900_000);
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const { id } = await api<{ id: string }>('/projects', {
    name: 'e2e 결함 생성',
    task: 'classification',
    variant: 'goodbad',
  });
  const files = [
    ...Array.from({ length: 28 }, (_, i) => ({
      name: `ok-${i}.png`,
      path: `양품/ok-${i}.png`,
      buffer: partImage(1000 + i, false),
    })),
    ...Array.from({ length: 14 }, (_, i) => ({
      name: `ng-${i}.png`,
      path: `불량/ng-${i}.png`,
      buffer: partImage(2000 + i, true),
    })),
  ];
  await upload(id, files);
  await api(`/projects/${id}`, { normalLabel: '양품' }, 'PATCH');
  const before = await api<{ items: { id: string; name: string; label: string | null }[] }>(
    `/projects/${id}/photos?limit=500`,
  );
  expect(before.items.length).toBe(42);

  await page.goto(`/p/${id}/data`);
  await openTool(page, '불량 사진 합성');
  const panel = page.getByRole('dialog', { name: '불량 사진 합성' });
  await expect(panel).toContainText('실제 불량을 대신하지 않습니다');

  // 검증·시험용 사진도 수에 들어가지만, 직접 생성할 수는 없다.
  const select = panel.getByLabel('양품 사진');
  await expect(select.locator('option')).toHaveCount(28);
  const held = await select
    .locator('option:disabled')
    .evaluateAll((os) => os.map((o) => (o as HTMLOptionElement).value));
  expect(held.length).toBeGreaterThan(0);
  for (const photoId of held) {
    const response = await call<{ code: string }>(`/projects/${id}/synthetic`, {
      method: 'POST',
      json: { photoId, options: {}, seed: 42 },
    });
    expect(response.status).toBe(422);
    expect(response.body.code).toBe('held_out_photo');
  }
  const options = await select
    .locator('option')
    .evaluateAll((os) => os.map((o) => (o as HTMLOptionElement).value));
  expect(options.length).toBe(28);
  const ready = options.filter((value) => !held.includes(value));
  expect(ready.length).toBeGreaterThan(0);
  let made = false;
  let refused = 0;
  for (const value of ready.slice(0, 14)) {
    await select.selectOption(value);
    // 이번 클릭의 응답으로 가른다: 앞 시도의 알림이 아직 화면에 있어도 이번 결과로 읽지 않는다.
    const answered = page.waitForResponse(
      (r) => r.request().method() === 'POST' && r.url().endsWith(`/projects/${id}/synthetic`),
      { timeout: 60_000 },
    );
    await panel.getByRole('button', { name: '미리보기 만들기' }).click();
    const response = await answered;
    if (response.ok()) {
      await expect(panel.getByRole('region', { name: '합성 미리보기' })).toBeVisible();
      made = true;
      break;
    }
    // 서버가 학습 분할이 아니라고 거절한 이유를 그대로 말한다
    await expect(panel.getByRole('alert')).toContainText('학습 분할의 사진만 선택하십시오');
    refused += 1;
  }
  expect(made, `거절 ${refused}번`).toBe(true);
  expect(refused).toBe(0);
  const preview = panel.getByRole('region', { name: '합성 미리보기' });
  await expect(preview.getByText('합성', { exact: true }).first()).toBeVisible();
  const src = (await preview.getByRole('img', { name: /SYNTHETIC 표시/ }).getAttribute('src'))!;
  // 서버가 준 PNG: 미리보기와 마스크가 같은 비율이고 마스크에 달라진 픽셀이 있다
  const fetchAsset = async (url: string) =>
    new Uint8Array(
      await (
        await fetch(`${backend()}${url}`, { headers: { 'X-Vision-Token': token() } })
      ).arrayBuffer(),
    );
  const png = await fetchAsset(src);
  expect(Array.from(png.slice(0, 4))).toEqual([0x89, 0x50, 0x4e, 0x47]);
  await preview.getByRole('checkbox', { name: '달라진 픽셀 보이기' }).check();
  await expect(preview.locator('.synthetic-mask')).toBeVisible({ timeout: 20_000 });
  await shot(page, 'synthetic-1-preview');

  // 합성 사진은 실제 사진·이름표에 세어지지 않는다
  const after = await api<{ items: unknown[] }>(`/projects/${id}/photos?limit=500`);
  expect(after.items.length).toBe(42);
  const exported = await fetch(`${backend()}/api/v2/projects/${id}/label-exports/coco`, {
    headers: { 'X-Vision-Token': token() },
  });
  const entries = (listZip(new Uint8Array(await exported.arrayBuffer())) ?? []).map((e) => e.name);
  expect(entries.some((n) => /synthetic/i.test(n))).toBe(false);

  // 서버 규칙: 불량 사진으로는 만들 수 없다
  const defect = before.items.find((p) => p.label === '불량')!;
  const bad = await call<{ code: string }>(`/projects/${id}/synthetic`, {
    json: { photoId: defect.id, options: {}, seed: 1 },
    method: 'POST',
  });
  expect(bad.status).toBe(422);
  expect(['good_photo_required', 'held_out_photo']).toContain(bad.body.code);

  // 고급 학습: 패치 모델의 합성 전용 모드 (실제 불량은 기본적으로 평가에만 쓰인다)
  await page.goto(`/p/${id}/train/advanced/settings`);
  await confirmScratchStart(page);
  const main = page.locator('#main');
  await main.getByText(/실험용 모델 \d+개 보기/).click();
  await main.getByRole('radio', { name: /원본 패치 경량형/ }).check({ force: true });
  const section = main.locator('.synthesis-training');
  await expect(section).toContainText('실제 불량은 기본적으로 평가에만 쓰입니다.');
  await section.getByRole('radio', { name: /합성 전용/ }).check({ force: true });
  const rate = section.getByLabel('양품 타일 하나당 생성 수');
  const originalRate = await rate.inputValue();
  await rate.fill('0.01');
  await expect(section).toContainText('학습용 양품 타일이 있으면 한 번 이상 합성을 시도합니다.');
  await rate.fill(originalRate);
  await main.getByText('학습 설정 바꾸기').click();
  // 배운 것이 없으면 모델이 남지 않는다. 1회차로는 늘 모자라고 5회차로는 가끔 모자랐다.
  await main.getByLabel('최대 회차').fill('30');
  await shot(page, 'synthetic-2-train');
  const started = page.waitForRequest(
    (r) => r.method() === 'POST' && r.url().endsWith(`/projects/${id}/training`),
  );
  await main.getByRole('button', { name: '이 설정으로 학습' }).click();
  const body = JSON.parse((await started).postData() ?? '{}') as {
    advanced: { model: string; synthesis: { mode: string } };
  };
  expect(body.advanced.model).toBe('patch_resnet18');
  expect(body.advanced.synthesis.mode).toBe('syntheticOnly');
  const project = await until(
    '학습',
    () =>
      api<{ latestModelId: string | null; latestJob: { state: string } | null }>(`/projects/${id}`),
    (p) => p.latestJob?.state === 'done' || p.latestJob?.state === 'failed',
    780_000,
  );
  expect(project.latestJob?.state).toBe('done');

  // 서버가 센 수와 화면이 같다
  const result = await api<{
    synthesisCounts: { goodPhotos: number; realDefectPhotos: number; syntheticDefects: number };
  }>(`/projects/${id}/models/${project.latestModelId}/results`);
  expect(result.synthesisCounts.syntheticDefects).toBeGreaterThan(0);
  expect(result.synthesisCounts.realDefectPhotos).toBe(0);
  await page.goto(`/p/${id}/operate/model`);
  await page
    .getByRole('button', { name: /기록된 설정 보기/ })
    .first()
    .click();
  const record = page.getByRole('region', { name: '불량 사진 합성 기록' }).first();
  await expect(record).toContainText('합성 전용');
  await expect(record).toContainText(
    `${result.synthesisCounts.goodPhotos.toLocaleString('ko-KR')}장`,
  );
  await expect(record).toContainText(
    `${result.synthesisCounts.syntheticDefects.toLocaleString('ko-KR')}개`,
  );
  await shot(page, 'synthetic-3-record');
  expect(errors).toEqual([]);
});

test('합성 미리보기는 요청할 때의 원본과 설정에만 붙고, 끊긴 사진과 파일을 다시 받는다', async ({
  page,
}) => {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const { id } = await api<{ id: string }>('/projects', {
    name: '합성 미리보기 원본 확인',
    task: 'classification',
    variant: 'goodbad',
  });
  await upload(
    id,
    Array.from({ length: 16 }, (_, i) => ({
      name: `ok-${i}.png`,
      path: `양품/ok-${i}.png`,
      buffer: partImage(3000 + i, false),
    })),
  );
  await api(`/projects/${id}`, { normalLabel: '양품' }, 'PATCH');
  await page.goto(`/p/${id}/data`);
  await openTool(page, '불량 사진 합성');
  const panel = page.getByRole('dialog', { name: '불량 사진 합성' });
  const select = panel.getByLabel('양품 사진', { exact: true });
  const make = panel.getByRole('button', { name: '미리보기 만들기' });
  const preview = panel.getByRole('region', { name: '합성 미리보기' });
  const mask = preview.getByRole('checkbox', { name: '달라진 픽셀 보이기' });
  const endpoint = `**/projects/${id}/synthetic`;
  await expect(make).toBeEnabled();
  const options = await select
    .locator('option:enabled')
    .evaluateAll((os) => os.map((o) => (o as HTMLOptionElement).value));
  expect(options.length).toBeGreaterThan(1);
  const usable: string[] = [];
  for (const value of options) {
    const response = await call(`/projects/${id}/synthetic`, {
      method: 'POST',
      json: { photoId: value, options: {}, seed: 42 },
    });
    if (response.status === 200) usable.push(value);
    if (usable.length === 2) break;
  }
  expect(usable).toHaveLength(2);
  await select.selectOption(usable[0]!);
  await make.click();
  const marked = preview.getByRole('img', { name: /SYNTHETIC 표시/ });
  await expect(marked).toBeVisible();
  const markedBox = (await marked.boundingBox())!;
  expect(markedBox.width).toBeGreaterThanOrEqual(240);
  expect(markedBox.height).toBe(markedBox.width);
  const frame = (await preview.locator('figure').boundingBox())!;
  expect(Math.abs(markedBox.x + markedBox.width / 2 - (frame.x + frame.width / 2))).toBeLessThan(1);
  expect(markedBox.height).toBeLessThanOrEqual((page.viewportSize()?.height ?? 0) * 0.55);
  await page.route('**/synthetic/*/image', (route) => route.abort('connectionreset'), { times: 1 });
  await mask.check();
  await expect(preview.getByRole('alert')).toContainText(
    '합성 사진과 마스크를 겹쳐 볼 수 없습니다.',
  );
  await expect(preview.locator('.synthetic-mask')).toHaveCount(0);
  await expect(marked).toBeVisible();
  await mask.uncheck();
  await mask.check();
  const changed = preview.locator('.synthetic-mask');
  const clean = preview.getByRole('img', { name: '합성 사진에 달라진 픽셀을 표시한 모습' });
  await expect(changed).toBeVisible();
  await expect(clean).toBeVisible();
  await expect(clean).toHaveAttribute('src', /\/image$/);
  await expect(preview.getByText('합성', { exact: true }).first()).toBeVisible();
  await expect(preview.locator('.synthetic-stage .synthetic-tag')).toHaveCount(0);
  expect(await clean.boundingBox()).toEqual(await changed.boundingBox());
  expect((await changed.boundingBox())!.width).toBe(markedBox.width);
  expect(
    await clean.evaluate((image: HTMLImageElement) => [image.naturalWidth, image.naturalHeight]),
  ).toEqual([64, 64]);
  expect(
    await changed.evaluate((image: HTMLImageElement) => [image.naturalWidth, image.naturalHeight]),
  ).toEqual([64, 64]);
  await expect(preview.getByText(/달라진 픽셀 [1-9][0-9,]*개/)).toBeVisible();
  await expect(preview.locator('figcaption')).toContainText('원본 64×64픽셀');
  await preview.getByRole('button', { name: '달라진 부분 확대' }).click();
  const zoom = preview.locator('.zs-viewport');
  await expect(zoom).toBeVisible();
  await expect.poll(async () => Number(await zoom.getAttribute('data-zoom'))).toBeGreaterThan(1);
  await expect(preview.locator('.zs-overlay img')).toBeVisible();
  await mask.uncheck();
  await expect(preview.locator('.zs-overlay img')).toHaveCount(0);
  await expect(zoom).toBeVisible();
  await mask.check();
  await expect(preview.locator('.zs-overlay img')).toBeVisible();
  await preview.getByRole('button', { name: '전체 미리보기로 돌아가기' }).click();
  await expect(zoom).toHaveCount(0);
  await expect(clean).toBeVisible();
  await mask.uncheck();
  await expect(preview.locator('.synthetic-mask')).toHaveCount(0);
  await expect(marked).toBeVisible();
  await select.selectOption(usable[1]!);
  await expect(preview).toHaveCount(0);

  let release!: () => void;
  const pending = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route(
    endpoint,
    async (route) => {
      await pending;
      await route.continue();
    },
    { times: 1 },
  );
  const request = page.waitForRequest(endpoint);
  const response = page.waitForResponse(endpoint);
  await make.click();
  try {
    await request;
    await select.selectOption(usable[0]!);
  } finally {
    release();
  }
  expect((await response).status()).toBe(200);
  await expect(make).toBeEnabled();
  await expect(preview).toHaveCount(0);

  await page.route('**/synthetic/*/preview', (route) => route.abort('connectionreset'), {
    times: 1,
  });
  await make.click();
  await expect(preview.getByRole('alert')).toContainText('미리보기 사진을 불러오지 못했습니다.');
  await expect(mask).toBeDisabled();
  await preview.getByRole('button', { name: '다시 시도' }).click();
  await mask.check();
  await expect(preview.locator('.synthetic-mask')).toBeVisible();
  await expect(preview).toContainText((await select.locator('option:checked').innerText()).trim());

  const download = preview.getByRole('button', { name: '마스크 PNG' });
  const files: string[] = [];
  page.on('download', (item) => files.push(item.suggestedFilename()));
  for (const status of [503, 200]) {
    await page.route(
      '**/synthetic/*/mask',
      (route) => route.fulfill({ status, contentType: 'text/plain', body: 'error' }),
      { times: 1 },
    );
    const sent = page.waitForResponse('**/synthetic/*/mask');
    await download.click();
    expect((await sent).status()).toBe(status);
    await expect(preview.getByRole('alert')).toContainText('PNG 파일을 내려받지 못했습니다.');
  }
  expect(files).toEqual([]);
  const saved = page.waitForEvent('download');
  await download.click();
  expect((await saved).suggestedFilename()).toMatch(/^synthetic-[a-f0-9]+-mask\.png$/);
  await expect(preview.getByRole('alert')).toHaveCount(0);
  await page.route(endpoint, (route) => route.abort('connectionreset'), { times: 1 });
  await make.click();
  await expect(panel.getByRole('alert')).toBeVisible();
  await expect(preview).toHaveCount(0);
  expect(errors).toEqual([]);
});

test('합성 원본은 전체에서 찾고 검증·시험 사진은 고를 수 없으며 정상 역할이 없으면 안내한다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '합성 원본 찾기',
    task: 'classification',
    variant: 'goodbad',
  });
  const path = `/projects/${id}`;
  await upload(
    id,
    Array.from({ length: 164 }, (_, i) => ({
      name: `part-${i}.png`,
      path: `양품/part-${i}.png`,
      buffer: partImage(1800 + i, false),
    })),
  );
  await api(path, { normalLabel: '양품' }, 'PATCH');
  await page.goto(`/p/${id}/data`);
  await openTool(page, '불량 사진 합성');
  const panel = page.getByRole('dialog', { name: '불량 사진 합성' });
  const select = panel.getByLabel('양품 사진', { exact: true });
  const make = panel.getByRole('button', { name: '미리보기 만들기' });
  await expect(select.locator('option')).toHaveCount(120);
  await expect(panel).toContainText('확인한 양품 164장');
  const outside = select.locator('option:enabled').nth(61);
  const label = await outside.innerText();
  const value = (await outside.getAttribute('value'))!;
  await panel.getByRole('button', { name: '다음 쪽' }).click();
  await expect(select.locator('option')).toHaveCount(44);
  await expect(select.locator('option:enabled')).toHaveCount(0);
  await expect(make).toHaveCount(0);
  const held = select.locator('option:disabled').last();
  await expect(held).toContainText('검증·시험용');
  await panel.getByRole('button', { name: '이전 쪽' }).click();
  const search = panel.getByLabel('원본 이름 검색');
  await search.fill('없음');
  await expect(panel.getByRole('status')).toHaveText('이름이 일치하는 양품 사진이 없습니다.');
  await expect(make).toHaveCount(0);
  await page.route('**/photo-search', (route) => route.abort('connectionreset'), { times: 1 });
  await search.fill(label);
  await expect(panel.getByRole('alert')).toBeVisible();
  await panel.getByRole('button', { name: '다시 시도' }).click();
  await expect(select.locator('option')).toHaveCount(1);
  await expect(select).toHaveValue(value);
  await make.click();
  const preview = panel.getByRole('region', { name: '합성 미리보기' });
  await expect(preview).toContainText(label);
  await search.clear();
  await expect(preview).toHaveCount(0);
  await expect(select.locator('option')).toHaveCount(120);

  await api(path, { normalLabel: null }, 'PATCH');
  await page.reload();
  await openTool(page, '불량 사진 합성');
  await expect(panel.getByRole('status')).toContainText('양품 이름표');
  await expect(panel.getByRole('status')).toContainText(
    '양품에 해당하는 이름표를 지정하지 않았습니다.',
  );
  await expect(make).toHaveCount(0);
});
