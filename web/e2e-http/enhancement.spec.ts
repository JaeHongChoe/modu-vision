import { expect, test, type Page } from '@playwright/test';
import { partImage } from './images';
import { api, shot, trainFast, until, upload } from './site-helpers';
import { chooseTask } from '../e2e/home';

/**
 * 진짜 백엔드의 화질 개선: 방법 목록과 설치 상태, 원본과 파생 미리보기, 검사 전처리 설정, 사진 쌍 학습과 복원 전후 수치,
 * 검사 영향 확인. 화면의 숫자는 서버 응답과 같아야 한다. 사진은 모두 시험이 만든 합성 값이다.
 */
type Counts = { total: number; missed: number; falseRejects: number; review: number };
type Cmp = { before: Counts; after: Counts; newMisses: number; recoveredMisses: number };
type Audit = { validation: Cmp; test: Cmp; recommended: boolean; reason: string };
type Catalogue = { models: { model: string; engineAvailable: boolean; trainable: boolean }[] };

const errorsOf = (page: Page) => {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  return errors;
};

test('검사 프로젝트: 미리보기, 검사 전처리 설정·끄기, 검사 영향 확인이 서버 값과 같다', async ({
  page,
}) => {
  test.setTimeout(900_000);
  const errors = errorsOf(page);
  const { id } = await api<{ id: string }>('/projects', {
    name: 'e2e 화질 개선',
    task: 'classification',
    variant: 'goodbad',
  });
  await upload(id, [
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
  ]);
  await api(`/projects/${id}`, { normalLabel: '양품' }, 'PATCH');
  const modelId = await trainFast(id);

  // 학습 → 고급 → 화질 개선 (첫 모델 뒤에만 입구가 있다)
  await page.goto(`/p/${id}/train`);
  await page.getByRole('button', { name: '고급', exact: true }).click({ timeout: 60_000 });
  await page
    .getByRole('navigation', { name: '고급 학습 구역' })
    .getByRole('link', { name: '화질 개선' })
    .click();
  await expect(page).toHaveURL(/\/train\/enhancement$/);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('화질 개선');

  // 방법 목록과 설치 상태는 서버 카탈로그 그대로
  const catalogue = await api<Catalogue>(`/projects/${id}/enhancement/catalogue`);
  const methods = page.getByRole('group', { name: '방법과 미리보기' });
  // 확대·학습형 방법은 접혀 있다
  await page.getByText('확대·학습형 방법').click();
  await expect(methods.getByRole('radio')).toHaveCount(catalogue.models.length);
  const learned = catalogue.models.find((m) => m.model === 'realesrnet');
  const radio = methods.getByRole('radio', { name: /RealESRNet 4배 확대/ });
  if (learned?.engineAvailable) await expect(radio).toBeEnabled();
  else {
    await expect(radio).toBeDisabled();
    await expect(methods).toContainText('이 서버에 설치되어 있지 않습니다');
  }
  // 사진 쌍 복원은 이 프로젝트에 복원 모델이 없으면 고를 수 없다
  await expect(methods.getByRole('radio', { name: /사진 쌍 복원/ })).toBeDisabled();

  // 검사 전처리: 기본은 꺼짐
  const status = page.getByRole('region', { name: '검사 전처리' });
  await expect(status.getByText('꺼짐 (기본)')).toBeVisible();
  expect((await api<{ recipe: unknown }>(`/projects/${id}/enhancement/recipe`)).recipe).toBeNull();

  // 미리보기: 원본과 파생 사진
  await methods.getByRole('radio', { name: /잡음 제거/ }).check({ force: true });
  await page.getByRole('button', { name: '미리보기', exact: true }).click();
  const compare = page.getByRole('region', { name: '원본과 파생 사진 비교' });
  const original = compare.getByRole('img', { name: /원본/ }).first();
  const derived = compare.getByRole('img', { name: /보정한 사진 \(파생\)/ });
  await expect(derived).toBeVisible({ timeout: 60_000 });
  await expect
    .poll(() => original.evaluate((i: HTMLImageElement) => i.naturalWidth))
    .toBeGreaterThan(0);
  await expect
    .poll(() => derived.evaluate((i: HTMLImageElement) => i.naturalWidth))
    .toBeGreaterThan(0);
  expect(await derived.getAttribute('src')).toMatch(/^data:image\/png/);
  await expect(compare.locator('p[title*="화질 개선 · 파생 사진"]')).toHaveCount(1);
  await expect(compare.getByText('파생', { exact: true }).first()).toBeVisible();
  await shot(page, 'enhancement-1-preview');
  await compare.getByRole('radio', { name: '슬라이더' }).check({ force: true });
  await expect(compare.getByRole('slider', { name: '원본과 파생 사진의 경계' })).toBeVisible();

  // 검사 전처리 설정 → 서버가 같은 설정을 돌려준다 → 끄기
  await methods.getByRole('radio', { name: /조명 보정/ }).check({ force: true });
  await page.getByRole('button', { name: '이 방법을 검사 전처리로 설정' }).click();
  await expect(
    page.getByText('검사 전처리를 설정했습니다. 다음 학습부터 적용됩니다.'),
  ).toBeVisible();
  const set = await api<{ recipe: { method: string; gamma: number; name: string } }>(
    `/projects/${id}/enhancement/recipe`,
  );
  expect(set.recipe).toMatchObject({ method: 'illumination', gamma: 0.7, name: '조명 보정' });
  await expect(status).toContainText('조명 보정');
  await shot(page, 'enhancement-2-recipe');
  await status.getByRole('button', { name: '검사 전처리 끄기' }).click();
  await expect(status.getByText('꺼짐 (기본)')).toBeVisible();
  expect((await api<{ recipe: unknown }>(`/projects/${id}/enhancement/recipe`)).recipe).toBeNull();

  // 서버가 거절하는 설정은 서버의 이유를 문장으로 보인다 (설치하지 않은 학습형)
  if (!learned?.engineAvailable) {
    const refused = await fetch(
      `${process.env.MV_E2E_BACKEND_URL}/api/v2/projects/${id}/enhancement/recipe`,
      {
        method: 'PUT',
        headers: {
          'X-Vision-Token': process.env.MV_E2E_BACKEND_TOKEN as string,
          'Content-Type': 'application/json',
        },
        body: JSON.stringify({ recipe: { name: 'x', method: 'realesrnet' } }),
      },
    );
    expect(refused.status).toBe(409);
    expect(((await refused.json()) as { code: string }).code).toBe('enhancement_graph_unavailable');
  }

  // 검사 영향 확인: 같은 모델·같은 보정을 서버에 직접 물어 본 값과 화면이 같다
  for (const [method, body] of [
    ['illumination', { name: '조명 보정', method: 'illumination', gamma: 0.7 }],
    ['clahe', { name: '국소 대비 보정', method: 'clahe', clipLimit: 2 }],
  ] as const) {
    await page.goto(`/p/${id}/result/enhancement`);
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('검사 영향 확인', {
      timeout: 60_000,
    });
    await page.getByRole('radio', { name: /다른 방법 고르기/ }).check({ force: true });
    await page.getByRole('combobox', { name: '보정 방법' }).selectOption(method);
    await page.getByRole('button', { name: '검사 영향 확인 실행' }).click();
    const report = page.locator('.enh-impact');
    await expect(report).toBeVisible({ timeout: 300_000 });
    const server = await api<Audit>(`/projects/${id}/models/${modelId}/enhancement/audit`, body);

    const verdict = page.locator('.enh-verdict');
    const increased = [server.validation, server.test].some(
      (s) => s.after.missed > s.before.missed,
    );
    if (server.recommended && !increased) await expect(verdict).toContainText('추천');
    else await expect(verdict).toContainText('이 보정을 추천하지 않습니다');
    if (increased) await expect(verdict).toContainText('놓친 불량(미검)이 늘었습니다');
    await expect(verdict).toHaveAttribute('title', `사유 코드 ${server.reason}`);

    for (const [i, split] of [server.validation, server.test].entries()) {
      const rows = report.locator('table').nth(i).locator('tbody tr');
      for (const [r, key] of (['missed', 'falseRejects', 'review'] as const).entries()) {
        const cells = rows.nth(r).locator('td');
        await expect(cells.nth(0)).toHaveText(String(split.before[key]));
        await expect(cells.nth(1)).toHaveText(String(split.after[key]));
      }
      await expect(report.locator('.enh-new')).toContainText(
        split.newMisses > 0 ? `새로 놓친 불량 ${split.newMisses}장` : '새로 놓친 불량은 없습니다',
      );
    }
    const newBeforeTable = await report.evaluate((el) =>
      Boolean(
        el.querySelector('.enh-new')!.compareDocumentPosition(el.querySelector('table')!) &
        Node.DOCUMENT_POSITION_FOLLOWING,
      ),
    );
    expect(newBeforeTable).toBe(true);
    if (method === 'illumination') await shot(page, 'enhancement-4-impact');
  }
  expect(errors).toEqual([]);
});

test('사진 복원 프로젝트: 시작에서 만들고 좋은 사진과 합성 열화로 학습해 복원 전후 수치를 서버 값 그대로 본다', async ({
  page,
}) => {
  test.setTimeout(900_000);
  const errors = errorsOf(page);
  await page.goto('/');
  await chooseTask(page, '사진 복원');
  await page.getByLabel('프로젝트 이름').fill('e2e 사진 복원');
  await page.locator('#main').getByRole('button', { name: '시작', exact: true }).click();
  await expect(page).toHaveURL(/\/p\/[^/]+\/data$/);
  const id = page.url().split('/p/')[1]?.split('/')[0] as string;
  const project = await api<{ task: string }>(`/projects/${id}`);
  expect(project.task).toBe('image_enhancement');

  const catalogue = await api<Catalogue>(`/projects/${id}/training/catalogue`);
  const restoration = catalogue.models.find((m) => m.model === 'restoration');
  test.skip(!restoration?.trainable, '이 서버에는 사진 쌍 복원 학습 환경이 없습니다');

  await upload(
    id,
    Array.from({ length: 12 }, (_, i) => ({
      name: `scene-${i}.png`,
      buffer: partImage(3000 + i, false),
    })),
  );
  await page.reload();
  await expect(page.getByText('올린 사진 12장')).toBeVisible({ timeout: 60_000 });
  await shot(page, 'enhancement-5-restoration-data');
  await page.getByRole('button', { name: '다음: 학습에서 사진 쌍을 고릅니다' }).click();

  const section = page.getByRole('region', { name: '사진 쌍 학습' });
  await section.getByRole('radio', { name: /좋은 사진 \+ 합성 열화/ }).check({ force: true });
  const pick = section.getByRole('group', { name: '여러 장 한꺼번에 추가' });
  for (let i = 0; i < 8; i++) await pick.getByRole('checkbox').nth(i).check({ force: true });
  await section.getByRole('button', { name: '고른 8장 추가' }).click();
  await expect(section.getByRole('heading', { name: '고른 쌍 8개 · 장면 8개' })).toBeVisible();
  await section.getByText('학습 설정', { exact: true }).click();
  await section.getByLabel('회차').fill('2');
  const started = page.waitForRequest(
    (r) => r.method() === 'POST' && r.url().endsWith(`/projects/${id}/enhancement/training`),
  );
  await section.getByRole('button', { name: '복원 학습 시작' }).click();
  const sent = JSON.parse((await started).postData() ?? '{}') as {
    pairs: { highPhotoId: string; scene: string; lowPhotoId?: string }[];
    degradation: { light: number };
    epochs: number;
  };
  expect(sent.pairs).toHaveLength(8);
  expect(sent.pairs.every((p) => p.lowPhotoId === undefined)).toBe(true);
  expect(sent.degradation.light).toBe(0.65);
  expect(sent.epochs).toBe(2);
  await expect(section).toContainText(/학습하는 중|대기 중|학습을 마쳤습니다/, { timeout: 60_000 });
  await shot(page, 'enhancement-6-restoration-training');
  await expect(section).toContainText('학습을 마쳤습니다', { timeout: 600_000 });

  // 서버가 센 복원 전후와 화면이 같다
  const models = await api<{ items: { id: string; family: string }[] }>(`/projects/${id}/models`);
  const model = models.items.find((m) => m.family === 'image_enhancement');
  expect(model).toBeTruthy();
  const server = await api<{
    restorationMetrics: Record<
      'val' | 'test',
      { total: number; before: { psnrDb: number }; after: { psnrDb: number; ssim: number } }
    >;
  }>(`/projects/${id}/models/${model?.id}/results`);
  const results = page.getByRole('region', { name: '복원 결과' });
  await expect(results.getByText('합성 열화로 학습했습니다')).toBeVisible();
  const table = results.getByRole('table').first();
  await expect(table).toContainText(server.restorationMetrics.test.after.psnrDb.toFixed(2));
  await expect(table).toContainText(server.restorationMetrics.test.before.psnrDb.toFixed(2));
  await expect(table).toContainText(server.restorationMetrics.val.after.ssim.toFixed(4));
  await expect(results).toContainText('검사 정확도를 뜻하지 않습니다');

  // 실제 입력 사진으로 쌍을 지어 학습한다: 본문에 입력 사진이 있고 합성 열화는 없다
  await section.getByRole('radio', { name: /실제 입력 사진/ }).check({ force: true });
  for (let i = 0; i < 6; i++) {
    await section.getByLabel('좋은 사진 (목표)').selectOption({ label: `scene-${i}.png` });
    await section.getByLabel('나쁜 사진 (입력)').selectOption({ label: `scene-${i + 6}.png` });
    await section.getByRole('button', { name: '쌍 추가' }).click();
    await expect(
      section.getByRole('heading', { name: `고른 쌍 ${i + 1}개 · 장면 ${i + 1}개` }),
    ).toBeVisible();
  }
  const realStarted = page.waitForRequest(
    (r) => r.method() === 'POST' && r.url().endsWith(`/projects/${id}/enhancement/training`),
  );
  await section.getByLabel('회차').fill('1');
  await section.getByRole('button', { name: '복원 학습 시작' }).click();
  const realSent = JSON.parse((await realStarted).postData() ?? '{}') as {
    pairs: { lowPhotoId?: string }[];
    degradation?: unknown;
  };
  expect(realSent.pairs).toHaveLength(6);
  expect(realSent.pairs.every((p) => typeof p.lowPhotoId === 'string')).toBe(true);
  expect(realSent.degradation).toBeUndefined();
  await until(
    '두 번째 복원 모델',
    () => api<{ items: { family: string }[] }>(`/projects/${id}/models`),
    (m) => m.items.filter((x) => x.family === 'image_enhancement').length === 2,
    600_000,
  );
  await expect(results.getByText('실제 입력 사진으로 학습했습니다')).toBeVisible({
    timeout: 60_000,
  });
  // 화면은 가장 새 모델을 먼저 보인다: 그 모델의 서버 값과 같다
  const newest = (
    await api<{ items: { id: string; family: string; createdAt: number }[] }>(
      `/projects/${id}/models`,
    )
  ).items
    .filter((m) => m.family === 'image_enhancement')
    .sort((a, b) => b.createdAt - a.createdAt)[0];
  const newestServer = await api<{
    restorationMetrics: { test: { after: { psnrDb: number } } };
    trainingOptions: { degradation?: unknown };
  }>(`/projects/${id}/models/${newest?.id}/results`);
  expect(newestServer.trainingOptions.degradation ?? null).toBeNull();
  await expect(results.getByRole('table').first()).toContainText(
    newestServer.restorationMetrics.test.after.psnrDb.toFixed(2),
  );

  // 복원 모델로 미리보기: 파생 표지와 원본 (첫 탭의 접힌 방법 목록에 있다)
  await page.getByRole('tab', { name: '전처리·미리보기' }).click();
  await page.getByText('확대·학습형 방법').click();
  await page.getByRole('radio', { name: /사진 쌍 복원/ }).check({ force: true });
  await page.getByRole('button', { name: '미리보기', exact: true }).click();
  const compare = page.getByRole('region', { name: '원본과 파생 사진 비교' });
  await expect(compare.getByRole('img', { name: /보정한 사진 \(파생\)/ })).toBeVisible({
    timeout: 120_000,
  });
  await expect(compare.getByText('파생', { exact: true }).first()).toBeVisible();

  // 확인하고 쓰기
  await page.getByRole('button', { name: '확인하고 쓰기에서 결과 보기' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toContainText('복원 뒤 PSNR');
  await expect(
    page.getByRole('region', { name: '복원 결과' }).getByRole('table').first(),
  ).toContainText(newestServer.restorationMetrics.test.after.psnrDb.toFixed(2));
  await shot(page, 'enhancement-7-restoration-result');
  expect(errors).toEqual([]);
});
