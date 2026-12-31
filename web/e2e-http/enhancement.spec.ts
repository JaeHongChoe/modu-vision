import { expect, test, type Page } from '@playwright/test';
import type {
  EnhancementAuditResponse,
  EvaluationCharts,
  PhotoResponse,
} from '../src/api/generated';
import { colourImage, partImage } from './images';
import {
  SHORT_DETECTOR,
  api,
  confirmScratchStart,
  fixture,
  resultWhileMoving,
  seedDetection,
  shot,
  trainFast,
  until,
  untilWhileMoving,
  upload,
} from './site-helpers';
import { chooseTask } from '../e2e/home';
import { reportTraining, watchTraining } from './training-evidence';

test.afterEach(reportTraining);

/**
 * 진짜 백엔드의 화질 개선: 방법 목록과 설치 상태, 원본과 파생 미리보기, 검사 전처리 설정, 사진 쌍 학습과 복원 전후 수치,
 * 검사 영향 확인. 화면의 숫자는 서버 응답과 같아야 한다. 사진은 모두 시험이 만든 합성 값이다.
 */
type Counts = { total: number; missed: number; falseRejects: number; review: number };
type Cmp = {
  before: Counts;
  after: Counts;
  newMisses: number;
  recoveredMisses: number;
  changed: number;
};
type Audit = { validation: Cmp; test: Cmp; recommended: boolean; reason: string };
type Catalogue = { models: { model: string; engineAvailable: boolean; trainable: boolean }[] };

const errorsOf = (page: Page) => {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  return errors;
};

test('일반 검출 학습에서 따로 둔 시험 사진도 모델 비교와 보정 확인 전에 사용 여부를 묻는다', async ({
  page,
}) => {
  test.setTimeout(1_500_000);
  // 결함이 없는 합성 배경은 12장마다 같아집니다. 독립 사진 40장(불량 30장)으로 학습 24장, 검증 8장, 시험 8장을 만듭니다.
  const { id, items } = await seedDetection('검출 시험 보호', 40, 30);
  expect(new Set(items.map(({ buffer }) => buffer.toString('base64'))).size).toBe(40);
  const base = '/projects/' + id;
  const read = watchTraining(page, id);
  for (const epochs of [80, 90]) {
    const job = await read<{ id: string }>(base + '/training', {
      speed: 'fast',
      confirmations: ['pretrained_required'],
      advanced: { ...SHORT_DETECTOR, epochs, splitRatios: [0.6, 0.2, 0.2] },
    });
    const training = await untilWhileMoving(
      '검출 학습',
      () =>
        read<{
          state: string;
          stage?: string;
          epoch?: number;
          step?: number;
          error?: string | null;
          failure?: { code: string } | null;
        }>(base + '/jobs/' + job.id),
      (v) => ['done', 'failed', 'stopped'].includes(v.state),
      (v) => [v.state, v.stage, v.epoch, v.step].join('|'),
      600_000,
    );
    expect(training.state, `${training.failure?.code} ${training.error}`).toBe('done');
  }
  const models = async () =>
    (
      await read<{
        items: {
          id: string;
          validationOnly: boolean;
          unreadResults?: string[];
          splitCounts: { test: number };
          metrics: { test: { total: number } | null };
          testPhotoUses?: string[];
        }[];
      }>(base + '/models')
    ).items;
  const current = await models();
  expect(current).toHaveLength(2);
  for (const item of current) {
    expect(item.metrics.test?.total).toBe(8);
    expect(item.testPhotoUses ?? []).toEqual([]);
  }
  // 이전 버전은 시험 사진을 따로 두어도 검증 성적만 보관했다. 이런 모델은 첫 사용 전에 묻는다.
  await fixture('legacy_detection_fixture', id, ...current.map((item) => item.id));
  const before = await models();
  expect(before).toHaveLength(2);
  for (const item of before) {
    expect(item.validationOnly).toBe(false);
    expect(item.unreadResults ?? []).toEqual([]);
    expect(item.splitCounts.test).toBe(8);
    expect(item.metrics.test).toBeNull();
    expect(item.testPhotoUses ?? []).toEqual([]);
  }
  const requests: string[] = [];
  page.on('request', (r) => {
    if (r.method() === 'POST' && /\/(?:enhancement\/audit|models\/compare)/.test(r.url()))
      requests.push(r.url());
  });
  await page.goto(`/p/${id}/result/enhancement`);
  const run = page.getByRole('button', { name: '검사 영향 확인 실행' });
  await run.click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog).toContainText('시험 사진 8장');
  await dialog.getByRole('button', { name: '취소' }).click();
  await expect(run).toBeFocused();
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto(`/p/${id}/operate/model`);
  const numbers = page.locator('.model-table .model-fact').filter({ hasText: /번호 \w{6}/ });
  await expect(numbers).toHaveCount(2);
  await page.getByRole('button', { name: '평가·설정 보기' }).first().click();
  await expect(page.getByText('별도 시험 사진 8장 · 시험 기록 없음')).toBeVisible();
  const counts = page
    .locator('.model-table .metric-part')
    .filter({ hasText: '별도 시험 사진 8장' });
  await expect(counts).toHaveCount(1);
  for (const fact of await numbers.or(counts).all()) {
    expect(
      await fact.evaluate((el) => {
        const range = document.createRange();
        range.selectNodeContents(el);
        return new Set(Array.from(range.getClientRects(), ({ top }) => top)).size;
      }),
    ).toBe(1);
  }
  const boxes = page.getByRole('checkbox', { name: /비교에 넣기/ });
  await boxes.nth(0).check();
  await boxes.nth(1).check();
  const compare = page.getByRole('button', { name: '선택한 모델 비교' });
  await compare.click();
  await expect(dialog).toContainText('선택한 모델 중 2개는 목록에 시험 기록이 없습니다.');
  await dialog.getByRole('button', { name: '취소' }).click();
  await expect(compare).toBeFocused();
  expect(requests).toEqual([]);
  for (const item of await models()) {
    expect(item.testPhotoUses ?? []).toEqual([]);
    expect(item.metrics.test).toBeNull();
  }
});

test('화질 개선에서 후보를 고르거나 취소하면 시험 사진을 쓰지 않고 실행한 뒤에만 기록한다', async ({
  page,
}) => {
  test.setTimeout(2_700_000);
  const { id } = await api<{ id: string }>('/projects', {
    name: '보정 방법 대조 (여러 후보)',
    task: 'classification',
    variant: 'goodbad',
  });
  await upload(
    id,
    Array.from({ length: 64 }, (_, i) => ({
      name: `${i}.png`,
      path: (i < 32 ? '양품' : '불량') + '/' + i + '.png',
      buffer: colourImage(400 + i, i >= 32),
    })),
  );
  const read = watchTraining(page, id);
  const base = '/projects/' + id;
  await api(base, { normalLabel: '양품' }, 'PATCH');
  await page.goto(`/p/${id}/train`);
  await confirmScratchStart(page);
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await resultWhileMoving(page, 600_000);
  await expect(page).toHaveURL(/\/result$/);
  await expect(page.getByTestId('decision-strip')).toBeVisible({ timeout: 120_000 });
  type Item = {
    id: string;
    splitCounts: { test: number };
    metrics: { test: { total: number } | null; val: { missed: number; total: number } };
    testPhotoUses?: string[];
  };
  const list = async () => (await read<{ items: Item[] }>(base + '/models')).items;
  const { latestSearchId } = await read<{ latestSearchId: string }>(base);
  const search = await read<{
    candidates: { jobId: string; state: string; error?: string; validation: { missed: number } }[];
  }>(`${base}/jobs/${latestSearchId}`);
  // 모델 없이 끝난 후보가 있으면 서버가 적은 이유를 시험 결과에 남긴다
  expect(search.candidates.map((c) => c.error ?? c.state)).toEqual(['done', 'done']);
  const first = await list();
  expect(first).toHaveLength(2);
  const candidate = first.find((m) => !m.metrics.test)!;
  expect(candidate.metrics.test).toBeNull();
  expect(candidate.splitCounts.test).toBeGreaterThan(0);
  const candidateId = candidate.id;
  const number = '번호 ' + candidateId.replace(/^job_/, '').slice(0, 6);
  const record = async () => (await list()).find((m) => m.id === candidateId)!;
  const requests: string[] = [];
  page.on('request', (r) => {
    if (r.url().endsWith('/designation-preview')) requests.push('preview');
    if (r.url().endsWith('/enhancement/audit')) requests.push('audit');
  });
  await page.goto(`/p/${id}/result/enhancement`);
  const select = page.getByRole('combobox', { name: '비교할 검사 모델' });
  await expect(select).toHaveValue(first.find((m) => m.id !== candidateId)!.id);
  await select.selectOption(candidateId);
  await expect(select.locator('option:checked')).toContainText(number);
  const run = page.getByRole('button', { name: '검사 영향 확인 실행' });
  await expect(run).toBeEnabled();
  await run.click();
  expect(requests).toEqual([]);
  const warning = page.getByRole('alertdialog');
  await expect(warning).toContainText(number);
  await expect(warning).toContainText(`시험 사진 ${candidate.splitCounts.test}장`);
  await expect(warning).toContainText('독립적인 최종 성능 근거로 다시 쓸 수 없습니다.');
  const cancel = warning.getByRole('button', { name: '취소', exact: true });
  await expect(cancel).toBeFocused();
  await cancel.click();
  await expect(run).toBeFocused();
  expect(requests).toEqual([]);
  expect((await record()).metrics.test).toBeNull();
  expect((await record()).testPhotoUses ?? []).toEqual([]);
  await run.click();
  await warning.getByRole('button', { name: '시험 사진을 사용해 비교' }).click();
  await expect(page.locator('.enh-impact')).toBeVisible({ timeout: 240_000 });
  await expect(page.locator('.enh-impact')).toContainText(
    '양품으로 본 불량에는 판정 기준을 적용하면 합격 후보가 되는 불량과 양품으로 오분류해 재검으로 보낸 불량을 모두 포함합니다.',
  );
  await expect(page.locator('.enh-impact')).toContainText('보정 전후 각각 준비 판정 1장 제외');
  const firstTable = page.locator('.enh-impact table').first();
  const times = firstTable.getByRole('row', { name: /사진당 평균 시간/ }).getByRole('cell');
  await expect(times).toHaveCount(3);
  for (const i of [0, 1]) await expect(times.nth(i)).toHaveText(/^[\d,]+\.\d ms( 미만)?$/);
  await expect(times.last()).toHaveText('추천 기준에서 제외');
  expect(candidate.metrics.val.total).toBeGreaterThan(0);
  const misclassified = search.candidates.find((c) => c.jobId === candidateId)!.validation.missed;
  // 결과 화면을 새로 열어 시험 사진을 평가하지 않고 기존 검증 사진의 판정 기준을 대조한다.
  const { preview } = await read<EvaluationCharts>(
    `${base}/models/${candidateId}/evaluation-charts`,
  );
  const criterion = preview!.sweep.find((step) => step.threshold === preview!.currentThreshold)!;
  expect(candidate.metrics.val.missed).toBe(criterion.passCandidateDefects);
  expect(misclassified).toBeGreaterThanOrEqual(candidate.metrics.val.missed);
  const firstRow = firstTable.locator('tbody tr').first();
  await expect(firstRow).toContainText('양품으로 본 불량');
  await expect(firstRow).not.toContainText('놓친 불량');
  await expect(firstRow.getByRole('cell').first()).toHaveText(String(misclassified));
  expect(requests).toEqual(['audit']);
  expect((await record()).metrics.test).toBeNull();
  expect((await record()).testPhotoUses).toEqual(['enhancement']);
  await page.goto(`/p/${id}/operate/model`);
  const row = page.getByRole('row').filter({ hasText: number });
  await expect(row).toContainText('시험 사진 사용 · 검사 영향 확인');
  await expect(row).not.toContainText('시험 기록 없음');
  expect((await read<{ activeModelId: string | null }>(base)).activeModelId).toBeNull();
});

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

  const apply = page.getByRole('button', { name: '이 방법을 검사 전처리로 설정' });
  for (const [name, max] of [
    [/선명화/, 2],
    [/잡음 제거/, 16],
  ] as const) {
    await methods.getByRole('radio', { name }).check({ force: true });
    const strength = page.getByRole('spinbutton', { name: '강도' });
    await expect(strength).toHaveAccessibleDescription(`0 초과 ${max} 이하`);
    await strength.fill('0');
    await expect(strength).toHaveAttribute('aria-invalid', 'true');
    await expect(apply).toBeDisabled();
    for (const value of ['0.1', String(max)]) {
      await strength.fill(value);
      await expect(strength).toHaveAttribute('aria-invalid', 'false');
      await expect(apply).toBeEnabled();
    }
    await strength.fill(String(max + 1));
    await expect(apply).toBeDisabled();
  }

  // 미리보기: 원본과 파생 사진
  await page.getByRole('spinbutton', { name: '강도' }).fill('4');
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
  const viewport = page.viewportSize();
  await page.setViewportSize({ width: 1366, height: 768 });
  await compare.getByRole('radio', { name: '슬라이더' }).check({ force: true });
  await expect(compare.getByRole('slider', { name: '원본과 파생 사진의 경계' })).toBeVisible();
  // 파생 기록 표지는 원본과 겹치는 사진 영역 바깥이다. 원본은 표지까지 늘어나지 않는다.
  const [o, d] = await Promise.all([original.boundingBox(), derived.boundingBox()]);
  expect(o?.y).toBe(d?.y);
  expect(o!.height).toBeLessThan(d!.height);
  expect(o!.width).toBe(d!.width);
  expect(d!.height).toBeLessThanOrEqual(768 - 200);
  await compare.getByRole('button', { name: '크게 보기' }).click();
  expect((await derived.boundingBox())!.height).toBeGreaterThan(d!.height);
  await compare.getByRole('button', { name: '화면에 맞추기' }).click();
  expect((await derived.boundingBox())!.height).toBe(d!.height);
  if (viewport) await page.setViewportSize(viewport);
  await page.getByRole('combobox', { name: '미리볼 사진' }).selectOption({ index: 1 });
  await expect(compare).toHaveCount(0);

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
  await expect(status).not.toContainText('조명 보정 · 조명 보정');
  await expect(apply).toBeDisabled();
  await shot(page, 'enhancement-2-recipe');
  // 읽기 실패는 '꺼짐'과 다르다. 현재 값을 알 때까지 덮어쓰지 않는다.
  const recipePath = '**/enhancement/recipe';
  await page.route(recipePath, (route) => route.abort('connectionreset'));
  await page.reload();
  await expect(page.getByText('지금 설정된 검사 전처리를 읽지 못했습니다.')).toBeVisible();
  await expect(page.getByText('꺼짐 (기본)')).toHaveCount(0);
  await expect(page.getByRole('button', { name: '이 방법을 검사 전처리로 설정' })).toHaveCount(0);
  await page.unroute(recipePath);
  await page.getByRole('button', { name: '다시 시도' }).click();
  await expect(status).toContainText('감마 0.7');
  await methods.getByRole('radio', { name: /조명 보정/ }).check({ force: true });
  await expect(apply).toBeDisabled();
  await expect(page.getByText('이미 이 방법과 값으로 설정되어 있습니다.')).toBeVisible();
  const turnOff = status.getByRole('button', { name: '검사 전처리 끄기' });
  // 들어온 응답을 늦춰, 설정 도중에 다른 방법으로 바꾸거나 끄기를 눌러도 중복 저장이 안 되는지 본다.
  for (const clearing of [false, true]) {
    let release!: () => void;
    const ready = new Promise<void>((resolve) => {
      release = resolve;
    });
    await page.route(
      recipePath,
      async (route) => {
        const response = await route.fetch();
        await ready;
        await route.fulfill({ response });
      },
      { times: 1 },
    );
    try {
      if (clearing) {
        await turnOff.click();
        await expect(status.getByRole('button', { name: '끄는 중…' })).toBeDisabled();
      } else {
        await page.getByRole('spinbutton', { name: '감마' }).fill('1.2');
        await apply.click();
        await expect(turnOff).toBeDisabled();
      }
      await methods.getByRole('radio', { name: /잡음 제거/ }).check({ force: true });
      await expect(
        page.getByRole('button', {
          name: clearing ? '이 방법을 검사 전처리로 설정' : '설정하는 중…',
        }),
      ).toBeDisabled();
    } finally {
      release();
    }
    if (!clearing) {
      await expect(status).toContainText('감마 1.2');
      await methods.getByRole('radio', { name: /조명 보정/ }).check({ force: true });
      await page.getByRole('spinbutton', { name: '감마' }).fill('1.2');
      await expect(
        page.getByText('검사 전처리를 설정했습니다. 다음 학습부터 적용됩니다.'),
      ).toBeVisible();
    }
  }
  await expect(status.getByText('꺼짐 (기본)')).toBeVisible();
  await methods.getByRole('radio', { name: /조명 보정/ }).check({ force: true });
  await page.getByRole('spinbutton', { name: '감마' }).fill('1.2');
  await expect(page.getByText('검사 전처리를 설정했습니다. 다음 학습부터 적용됩니다.')).toHaveCount(
    0,
  );
  await expect(apply).toBeEnabled();
  expect((await api<{ recipe: unknown }>(`/projects/${id}/enhancement/recipe`)).recipe).toBeNull();

  // 저장은 끝났지만 응답이 다르면 성공으로 단정하지 않고 실제로 저장된 값을 다시 읽는다.
  await page.route(
    recipePath,
    async (route) => {
      const response = await route.fetch();
      const json = await response.json();
      json.recipe.gamma = 2;
      await route.fulfill({ response, json });
    },
    { times: 1 },
  );
  await apply.click();
  await expect(page.getByRole('alert')).toContainText(
    '저장 응답이 요청과 달라 설정을 다시 읽었습니다.',
  );
  await expect(status).toContainText('감마 1.2');
  await expect(apply).toBeDisabled();
  await expect(page.getByText('이미 이 방법과 값으로 설정되어 있습니다.')).toHaveCount(0);
  await expect(page.getByText('검사 전처리를 설정했습니다. 다음 학습부터 적용됩니다.')).toHaveCount(
    0,
  );
  await turnOff.click();
  await expect(status.getByText('꺼짐 (기본)')).toBeVisible();
  await expect(page.getByRole('alert')).toHaveCount(0);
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
    const server = await api<Audit & EnhancementAuditResponse>(
      `/projects/${id}/models/${modelId}/enhancement/audit`,
      body,
    );

    const verdict = page.locator('.enh-verdict');
    const increased = [server.validation, server.test].some(
      (s) => s.after.missed > s.before.missed,
    );
    if (server.recommended && !increased) await expect(verdict).toContainText('추천');
    else await expect(verdict).toContainText('이 보정을 추천하지 않습니다');
    if (increased)
      await expect(verdict).toContainText(
        '양품으로 본 불량이 늘었습니다. 한 장이라도 늘면 추천하지 않습니다.',
      );
    await expect(verdict).toHaveAttribute('title', `사유 코드 ${server.reason}`);

    for (const [i, split] of [server.validation, server.test].entries()) {
      const rows = report.locator('table').nth(i).locator('tbody tr');
      for (const [r, key] of (['missed', 'falseRejects', 'review'] as const).entries()) {
        const cells = rows.nth(r).locator('td');
        await expect(cells.nth(0)).toHaveText(String(split.before[key]));
        await expect(cells.nth(1)).toHaveText(String(split.after[key]));
      }
      await expect(report.locator('.enh-new')).toContainText(
        split.newMisses > 0
          ? `미검 위험이 커진 불량 ${split.newMisses}장`
          : '미검 위험이 커진 불량은 없습니다',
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
    const changes = server.validation.changed + server.test.changed;
    if (changes > 0) {
      await report.getByText(`판정이 바뀐 사진 ${changes.toLocaleString('ko-KR')}장 보기`).click();
      const picker = report.getByRole('combobox', { name: '판정이 바뀐 사진' });
      await expect(picker.getByRole('option')).toHaveCount(changes);
      if (server.validation.newMisses + server.test.newMisses > 0)
        await expect(picker.getByRole('option').first()).toContainText('미검 위험이 커진 불량');
      await report.getByRole('button', { name: '보정 전후 보기' }).click();
      await expect(report.getByRole('img', { name: /보정한 사진 \(파생\)/ })).toBeVisible();
    } else {
      await expect(report.getByText(/판정이 바뀐 사진 .*장 보기/)).toHaveCount(0);
    }
    if (method === 'illumination') {
      // 판정을 마친 뒤 응답만 손상시킨다. 다시 실행해 정상 응답을 받으면 표를 복구한다.
      const auditPath = '**/models/*/enhancement/audit';
      const run = page.getByRole('button', { name: '검사 영향 확인 실행' });
      const missing: EnhancementAuditResponse = structuredClone(server);
      delete missing.validation.after.missed;
      const broken = [
        [missing, '검사 장수가 빠졌거나'],
        [{ ...server, modelId: 'other' }, '요청한 모델 또는 보정 설정과 다릅니다'],
        [
          { ...server, recipe: { ...server.recipe, gamma: 1.9 } },
          '요청한 모델 또는 보정 설정과 다릅니다',
        ],
      ] as const;
      for (const [json, message] of broken) {
        await page.route(auditPath, (r) => r.fulfill({ json }), { times: 1 });
        const response = page.waitForResponse(auditPath);
        await run.click();
        await response;
        await expect(page.getByRole('alert')).toContainText(message);
        await expect(report).toHaveCount(0);
      }
      // 판정이 바뀐 사진이 없는 학습 결과에서도 조작을 확인한다. 장면만 고정하고 미리보기는 서버에 요청한다.
      const { items } = await api<{ items: PhotoResponse[] }>(`/projects/${id}/photos?limit=500`);
      const bad = items.find((photo) => photo.split === 'val' && photo.label === '불량')!;
      const good = items.find((photo) => photo.split === 'val' && photo.label === '양품')!;
      const pair: EnhancementAuditResponse = structuredClone(server);
      const counts = { ...pair.validation.before, missed: 0, falseRejects: 0, review: 1 };
      pair.validation = {
        before: counts,
        after: { ...counts, missed: 1, falseRejects: 1 },
        changed: 2,
        recoveredMisses: 0,
        newMisses: 1,
        changes: [
          {
            photoId: bad.id,
            before: 'NG',
            after: 'REVIEW',
            defective: true,
            missedBefore: false,
            missedAfter: true,
          },
          {
            photoId: good.id,
            before: 'REVIEW',
            after: 'NG',
            defective: false,
            missedBefore: false,
            missedAfter: false,
          },
        ],
      };
      pair.test = {
        before: server.test.before,
        after: server.test.before,
        changed: 0,
        recoveredMisses: 0,
        newMisses: 0,
        changes: [],
      };
      pair.recommended = false;
      pair.reason = 'missed_defects_increased';
      await page.route(auditPath, (r) => r.fulfill({ json: pair }), { times: 1 });
      await run.click();
      await report.getByText('판정이 바뀐 사진 2장 보기').click();
      await report.getByRole('button', { name: '보정 전후 보기' }).click();
      const next = report.getByRole('button', { name: '다음 사진' });
      const prev = report.getByRole('button', { name: '이전 사진' });
      const rowPositions = async () =>
        Promise.all(
          [prev, next].map((button) =>
            button.evaluate((el) => {
              const box = el.getBoundingClientRect();
              return [box.left, Math.round(box.top + window.scrollY)];
            }),
          ),
        );
      await report.getByRole('radio', { name: '슬라이더' }).check({ force: true });
      const cut = report.getByRole('slider');
      await cut.press('ArrowRight');
      await expect(cut).toHaveValue('51');
      const positions = await rowPositions();
      await next.click();
      await expect(report.getByRole('img').first()).toHaveAttribute(
        'alt',
        `${good.name} — 보정한 사진 (파생)`,
      );
      expect(await rowPositions()).toEqual(positions);
      await expect(cut).toHaveValue('51');
      await expect(next).toBeDisabled();
      await prev.click();
      await expect(report.getByRole('img').first()).toHaveAttribute(
        'alt',
        `${bad.name} — 보정한 사진 (파생)`,
      );
      await expect(cut).toHaveValue('51');
      await expect(prev).toBeDisabled();
      await run.click();
      await expect(report).toBeVisible({ timeout: 300_000 });
      await expect(page.getByRole('alert')).toHaveCount(0);
    }
  }
  expect(errors).toEqual([]);
});

test('사진 복원 프로젝트: 시작에서 만들고 기준 사진과 합성 열화로 학습해 복원 전후 수치를 서버 값 그대로 본다', async ({
  page,
}) => {
  test.setTimeout(900_000);
  const errors = errorsOf(page);
  await page.goto('/');
  await chooseTask(page, '사진 복원');
  await page.getByLabel('프로젝트 이름').fill('e2e 사진 복원');
  await page.locator('#main').getByRole('button', { name: '프로젝트 만들기', exact: true }).click();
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
  await expect(page.locator('.enh-photo img').first()).toHaveCSS('object-fit', 'contain');
  await shot(page, 'enhancement-5-restoration-data');
  await page.getByRole('button', { name: '다음: 학습에서 사진 쌍을 고릅니다' }).click();

  const section = page.getByRole('region', { name: '사진 쌍 학습' });
  await section.getByRole('radio', { name: /기준 사진 \+ 합성 열화/ }).check({ force: true });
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

  for (const [path, message] of [
    ['**/jobs/*', '복원 학습 상태를 확인하지 못했습니다.'],
    ['**/photos?limit=500*', '사진 목록을 읽지 못했습니다.'],
    ['**/models?kind=restoration*', '복원 모델 목록을 읽지 못했습니다.'],
  ] as const) {
    let release = () => {};
    const waitForModels = new Promise<void>((resolve) => {
      release = resolve;
    });
    const checkModels = path.includes('/models');
    if (checkModels)
      await page.route('**/jobs/*', async (route) => {
        await waitForModels;
        await route.continue();
      });
    let requests = 0;
    await page.route(path, (route) => {
      requests += 1;
      return route.abort('connectionreset');
    });
    await page.reload();
    await expect(page.getByText(message, { exact: false })).toBeVisible();
    if (path.includes('/jobs/'))
      await expect(section.getByRole('button', { name: '복원 학습 시작' })).toBeDisabled();
    if (path.includes('/models'))
      await expect(page.getByText('아직 학습한 복원 모델이 없습니다.')).toHaveCount(0);
    await page.unroute(path);
    if (checkModels) {
      release();
      await expect(section).toContainText('학습을 마쳤습니다');
      await page.unrouteAll({ behavior: 'wait' });
      expect(requests).toBe(1);
    }
    const retry = page.getByRole('button', { name: '다시 시도' });
    await expect(retry).toBeVisible();
    await retry.click({ timeout: 15_000 });
    await expect(section).toContainText('학습을 마쳤습니다');
    await expect(page.getByRole('combobox', { name: '학습한 복원 모델' })).toBeVisible();
  }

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
  await upload(id, [
    ...['기준_사진', '입력_사진'].flatMap((folder, f) =>
      Array.from({ length: 6 }, (_, i) => ({
        name: `pair-${i}.png`,
        path: `photos/${folder}/pair-${i}.png`,
        buffer: partImage(5300 + f * 10 + i, Boolean(f)),
      })),
    ),
    { name: 'solo.png', path: 'photos/기준_사진/solo.png', buffer: partImage(5350, false) },
  ]);
  await page.reload();
  await section.getByLabel('기준 사진 폴더').selectOption('기준_사진');
  await section.getByLabel('복원할 사진 폴더').selectOption('입력_사진');
  await section.getByRole('button', { name: '같은 이름의 사진 짝짓기' }).click();
  await expect(section.getByText('새 사진 쌍 6개를 추가했습니다.')).toBeVisible();
  await expect(
    section.getByRole('list').getByText('기준_사진_solo.png', { exact: true }),
  ).toBeVisible();
  await expect(section.locator('tbody img')).toHaveCount(12);
  await section.getByRole('button', { name: '같은 이름의 사진 짝짓기' }).click();
  await expect(section.getByText('새 사진 쌍 0개를 추가했습니다.')).toBeVisible();
  const realStarted = page.waitForRequest(
    (r) => r.method() === 'POST' && r.url().endsWith(`/projects/${id}/enhancement/training`),
  );
  await section.getByText('학습 설정', { exact: true }).click();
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

  // 복원 모델로 미리보기: 복원 모델이 있으면 첫 탭이 사진 쌍 복원을 펼쳐 골라 둔다
  await page.getByRole('tab', { name: '전처리·미리보기' }).click();
  await expect(page.getByRole('radio', { name: /사진 쌍 복원/ })).toBeChecked();
  await expect(page.getByText(/학습형 보정은 자동으로 합격·불합격을 정하지/)).toHaveCount(0);
  await expect(
    page.getByRole('combobox', { name: '미리볼 사진' }).locator('option:checked'),
  ).toContainText('입력_사진_');
  await page.getByRole('button', { name: '미리보기', exact: true }).click();
  const compare = page.getByRole('region', { name: '원본과 파생 사진 비교' });
  await expect(compare.getByRole('img', { name: /보정한 사진 \(파생\)/ })).toBeVisible({
    timeout: 120_000,
  });
  await expect(compare.getByText('파생', { exact: true }).first()).toBeVisible();

  // 결과 확인
  await page.getByRole('button', { name: '결과 확인으로 이동' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toContainText(
    '복원 후 기준 사진과의 차이가',
  );
  await expect(
    page.getByRole('region', { name: '복원 결과' }).getByRole('table').first(),
  ).toContainText(newestServer.restorationMetrics.test.after.psnrDb.toFixed(2));
  await page.getByRole('button', { name: '모델 결과 보고서' }).click();
  const csv = page.getByRole('button', { name: '모델 평가 집계 CSV 내려받기' });
  await expect(csv).toBeVisible();
  const downloading = page.waitForEvent('download');
  await csv.click();
  expect((await downloading).suggestedFilename()).toMatch(/\.csv$/);
  await shot(page, 'enhancement-7-restoration-result');

  // 같은 분에 완료했어도 결과·미리보기·패키지에서 번호와 요청 대상을 유지한다.
  if (!model) throw new Error('첫 복원 모델이 없습니다.');
  const number = model.id.replace(/^job_enhance_/, '').slice(0, 6);
  const select = page.getByRole('combobox', { name: '학습한 복원 모델' });
  await select.selectOption(model.id);
  await expect(select.locator('option:checked')).toContainText(`번호 ${number}`);
  await expect(results).toContainText('합성 열화로 학습했습니다');
  await expect(csv).toHaveCount(0);
  await page.getByRole('button', { name: '복원한 사진 미리보기' }).click();
  await expect(page.getByRole('combobox', { name: '복원 모델', exact: true })).toHaveValue(
    model.id,
  );
  await expect(page.getByText(/미리보기에서는 열화를 합성하지 않고/)).toBeVisible();
  const previewRequest = page.waitForRequest((r) => r.url().endsWith('/enhancement/preview'));
  await page.getByRole('button', { name: '미리보기', exact: true }).click();
  expect((await previewRequest).postDataJSON().recipe.modelId).toBe(model.id);
  await expect(compare).toBeVisible();
  await page.route('**/models/*/results*', (r) => r.abort('connectionreset'));
  await page.reload();
  await expect(page.getByText('복원 결과를 읽지 못했습니다.')).toBeVisible();
  await expect(page.getByRole('combobox', { name: '미리볼 사진' })).toHaveValue('');
  await expect(page.getByRole('button', { name: '미리보기', exact: true })).toBeDisabled();
  await page.unroute('**/models/*/results*');
  await page.getByRole('button', { name: '다시 시도' }).click();
  await expect(page.getByRole('button', { name: '미리보기', exact: true })).toBeEnabled();
  await expect(page.getByRole('combobox', { name: '복원 모델', exact: true })).toHaveValue(
    model.id,
  );
  await page.getByRole('tab', { name: '사진 쌍 복원 학습' }).click();
  await expect(select).toHaveValue(model.id);
  await page.getByRole('button', { name: '결과 확인으로 이동' }).click();
  await expect(select).toHaveValue(model.id);
  await expect(table).toContainText(server.restorationMetrics.test.after.psnrDb.toFixed(2));
  await page.getByRole('button', { name: '모델 패키지 열기' }).click();
  await expect(page.getByText(`번호 ${number}`, { exact: false }).first()).toBeVisible();
  await expect(page.getByText(/운영 모델로 지정/)).toHaveCount(0);
  const pkgRequest = page.waitForRequest((r) => r.url().endsWith('/package'));
  await page.getByRole('button', { name: '패키지 만들기' }).click();
  expect((await pkgRequest).url()).toContain(`/models/${model.id}/package`);
  await expect(
    page.getByText('python predict.py photo.jpg derived.png', { exact: true }),
  ).toBeVisible();
  await expect(page.getByTestId('package-contract')).toContainText('파생 표시');
  await expect(page.getByTestId('package-contract')).not.toContainText(
    /판정 기준|불량 종류|자동 합격|50%|알려 주지 않음/,
  );
  await expect(page.locator('.package-grid')).not.toContainText('기타');
  const filesTable = page.getByRole('table', { name: '패키지에 들어 있는 파일' });
  await expect(filesTable.getByRole('row').filter({ hasText: 'photo_format.py' })).toContainText(
    '사진의 밝기 단계와 장수 확인',
  );
  const file = page.waitForEvent('download');
  await page.getByRole('link', { name: 'zip 내려받기' }).click();
  expect((await file).suggestedFilename()).toBe(`model-${number}.zip`);
  await page.locator('#main').getByRole('button', { name: '결과 확인', exact: true }).click();
  await expect(select).toHaveValue(model.id);
  expect(errors).toEqual([]);
});

test('검사 프로젝트에서 학습한 복원 모델 한 개로 검사 영향을 확인할 수 있다', async ({ page }) => {
  test.setTimeout(900_000);
  const { id } = await api<{ id: string }>('/projects', {
    name: '검사 전처리 비교',
    task: 'classification',
    variant: 'goodbad',
  });
  const catalogue = await api<Catalogue>(`/projects/${id}/enhancement/catalogue`);
  test.skip(
    !catalogue.models.some((m) => m.model === 'restoration' && m.trainable),
    '이 서버에는 사진 쌍 복원 학습 환경이 없습니다',
  );
  await upload(
    id,
    Array.from({ length: 42 }, (_, i) => ({
      name: `sample-${i}.png`,
      path: `${i % 3 === 0 ? '불량' : '양품'}/sample-${i}.png`,
      buffer: partImage(5100 + i, i % 3 === 0),
    })),
  );
  await api(`/projects/${id}`, { normalLabel: '양품' }, 'PATCH');
  const classifier = await trainFast(id);
  await page.goto(`/p/${id}/train/enhancement`);
  await page.getByRole('tab', { name: '사진 쌍 복원 학습' }).click();
  const trainingOnly = page.getByRole('checkbox', { name: '검사 모델의 학습 사진만 보기' });
  await expect(trainingOnly).toBeChecked();
  const reference = page.getByRole('combobox', { name: '기준 사진 (목표)' });
  await expect(reference.getByRole('option', { name: /^(검증|시험) ·/ })).toHaveCount(0);
  await trainingOnly.uncheck();
  await reference.selectOption({ index: 0 });
  await expect(reference.getByRole('option', { name: /^(검증|시험) ·/ }).first()).toBeAttached();
  await page.getByRole('radio', { name: /기준 사진 \+ 합성 열화/ }).click();
  const pick = page.getByRole('group', { name: '여러 장 한꺼번에 추가' });
  await pick
    .getByRole('checkbox', { name: /^검증 ·/ })
    .first()
    .check();
  await page.getByRole('button', { name: '고른 1장 추가' }).click();
  await trainingOnly.check();
  await expect(pick.getByRole('checkbox', { name: /^(검증|시험) ·/ })).toHaveCount(0);
  await expect(page.getByRole('alert')).toContainText('검증·시험 사진이 있습니다');
  await page.getByRole('button', { name: '검증·시험 사진이 있는 쌍 빼기' }).click();
  await expect(page.getByText('검증·시험 사진이 있습니다', { exact: false })).toHaveCount(0);
  for (let i = 0; i < 8; i++) await pick.getByRole('checkbox').nth(i).check();
  await page.getByRole('button', { name: '고른 8장 추가' }).click();
  await page.getByText('학습 설정', { exact: true }).click();
  await page.getByLabel('회차').fill('1');
  await page.getByRole('button', { name: '복원 학습 시작' }).click();
  await expect(page.getByText('학습을 마쳤습니다')).toBeVisible({ timeout: 600_000 });
  const result = page.getByRole('region', { name: '복원 결과' });
  await expect(result).toContainText('합성 열화로 학습했습니다');
  const restoration = await result.getByRole('combobox').inputValue();
  expect(restoration).toBeTruthy();
  expect(restoration).not.toBe(classifier);
  await page.getByRole('tab', { name: '전처리·미리보기' }).click();
  await page.getByRole('button', { name: '검사 영향 확인 열기' }).click();
  await page.getByRole('combobox', { name: '보정 방법' }).selectOption('restoration');
  const restorationSelect = page.getByRole('combobox', { name: '복원 모델', exact: true });
  await expect(restorationSelect).toHaveValue(restoration);
  await page.getByText('복원 모델', { exact: true }).click();
  await expect(restorationSelect).toBeFocused();
  await expect(page.getByRole('combobox', { name: '비교할 검사 모델' })).toHaveValue(classifier);
  await expect(page.locator('#enh-impact-model option:checked')).toContainText(
    '번호 ' + classifier.replace(/^job_/, '').slice(0, 6),
  );
  const req = page.waitForRequest((r) =>
    r.url().endsWith(`/models/${classifier}/enhancement/audit`),
  );
  await page.getByRole('button', { name: '검사 영향 확인 실행' }).click();
  expect((await req).postDataJSON()).toMatchObject({ method: 'restoration', modelId: restoration });
  await expect(page.locator('.enh-impact')).toBeVisible({ timeout: 300_000 });
  await expect(page.locator('.enh-verdict')).toContainText('이 보정을 추천하지 않습니다');
  await expect(page.locator('.enh-impact')).toContainText(
    '학습형 보정을 적용한 모델로 실제 검사할 때는 모든 사진을 재검으로 보냅니다.',
  );
});
