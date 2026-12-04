import { expect, test } from '@playwright/test';
import { listZip } from '../src/domain/zip';
import { partImage } from './images';
import { api, backend, call, shot, token, until, upload } from './site-helpers';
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
  await openTool(page, '결함 사진 생성');
  const panel = page.getByRole('dialog', { name: '결함 사진 생성' });
  await expect(panel).toContainText('실제 불량을 대신하지 않습니다');

  // 서버는 학습 분할의 양품만 허용한다: 허용될 때까지 양품을 바꿔 가며 만든다
  const select = panel.getByLabel('양품 사진');
  const options = await select
    .locator('option')
    .evaluateAll((os) => os.map((o) => (o as HTMLOptionElement).value));
  expect(options.length).toBe(28);
  let made = false;
  let refused = 0;
  for (const value of options.slice(0, 14)) {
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
  const main = page.locator('#main');
  await main.getByText(/실험용 모델 \d+개 보기/).click();
  await main.getByRole('radio', { name: /원본 패치 경량형/ }).check({ force: true });
  const section = main.locator('.synthesis-training');
  await expect(section).toContainText('실제 불량은 기본적으로 평가에만 쓰입니다.');
  await section.getByRole('radio', { name: /합성 전용/ }).check({ force: true });
  await main.getByText('학습 설정 바꾸기').click();
  await main.getByLabel('최대 회차').fill('1');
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
  await page.goto(`/p/${id}/train/advanced/models`);
  await page
    .getByRole('button', { name: /기록된 설정 보기/ })
    .first()
    .click();
  const record = page.getByRole('region', { name: '결함 생성 기록' }).first();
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
