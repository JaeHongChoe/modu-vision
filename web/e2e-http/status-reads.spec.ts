import { expect, test, type Route } from '@playwright/test';
import type { SearchJob } from '../src/api/training';
import { colourImage, partImage, writeInspectionPhotos } from './images';
import {
  api,
  call,
  confirmScratchStart,
  pickStrength,
  resultWhileMoving,
  shot,
  trainFast,
  untilWhileMoving,
  upload,
} from './site-helpers';

// 약 20 GiB를 확보해야 하는 서버를 가정한다. 브라우저의 조회 응답만 바꾼다.
const storage = (route: Route) =>
  route.fulfill({
    status: 507,
    json: {
      code: 'disk_nearly_full',
      message: '서버 저장 공간이 부족합니다.',
      details: { freeBytes: 8 * 1024 ** 3, minimumFreeBytes: 20 * 1024 ** 3 },
    },
  });
async function classification(name: string, count = 40, image = partImage) {
  const { id } = await api<{ id: string }>('/projects', {
    name,
    task: 'classification',
    normalLabel: '양품',
  });
  await upload(
    id,
    Array.from({ length: count }, (_, i) => ({
      name: i + '.png',
      path: (i % 2 ? '양품' : '불량') + '/' + i + '.png',
      buffer: image(2810 + i, i % 2 === 0),
    })),
  );
  return id;
}

test('장치 예약 확인이 필요한 동안 남은 시간을 숨기고 조회 실패와 회복을 알린다', async ({
  page,
}) => {
  test.setTimeout(4_080_000);
  const id = await classification('장치 대기 확인 (여러 후보)');
  await page.goto(`/p/${id}/train`);
  await pickStrength(page, '빠르게');
  let mode = 'wait';
  // 작업 조회가 먼저 대기를 표시하고, 뒤늦게 도착한 프로젝트가 같은 작업을
  // 재확인할 때 507을 만나게 합니다. 두 조회의 순서를 서버 속도에 맡기지 않습니다.
  let release!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  let refreshing = false;
  let projectRetries = 0;
  await page.route(`**/projects/${id}`, async (route) => {
    if (route.request().method() === 'GET' && mode === 'full') projectRetries++;
    if (route.request().method() !== 'GET' || mode !== 'wait') return route.continue();
    const response = await route.fetch();
    if ((await response.json()).latestJob) {
      refreshing = true;
      await held;
    }
    await route.fulfill({ response });
  });
  let unavailable = 0;
  await page.route(`**/projects/${id}/jobs/*`, async (route) => {
    if (route.request().method() !== 'GET' || mode === 'resume') return route.continue();
    if (mode === 'full') {
      unavailable++;
      return storage(route);
    }
    const response = await route.fetch();
    expect(response.status()).toBe(200);
    await route.fulfill({
      response,
      json: {
        ...(await response.json()),
        state: 'queued',
        stage: 'waiting',
        waitReason: 'uncertain_reservation',
        timeEstimate: { remainingSeconds: 12, basis: 'recent' },
      },
    });
  });
  await confirmScratchStart(page);
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  const heading = page.getByRole('heading', { level: 1 });
  await expect(heading).toHaveText('학습 대기 중');
  await expect(page.getByText(/이전 학습의 종료를 확인하지 못해/)).toBeVisible();
  await expect(page.getByText(/이전 학습의 종료를 확인하지 못해/)).toContainText(
    '장치 예약을 유지하니 관리자에게 장치 사용 여부를 문의하십시오.',
  );
  await expect(page.getByTestId('training-time')).toContainText('장치가 배정되면');
  await expect(page.getByTestId('training-time')).not.toContainText('1분 미만');
  await expect.poll(() => refreshing).toBe(true);
  mode = 'full';
  release();
  const warning = page.getByRole('alert').filter({ hasText: '여유 공간은' });
  await expect(warning).toContainText('여유 공간은 8.0 GiB입니다. 최소 20.0 GiB보다 적습니다.');
  await expect(warning).toContainText('서버 관리자에게 공간 확보를 요청하십시오.');
  await expect(heading).toHaveText('학습 상태를 확인할 수 없습니다');
  await expect(page.getByText('서버에 학습 상태를 다시 확인하고 있습니다.')).toBeVisible();
  // 직접 누르지 않아도 프로젝트와 작업 조회가 모두 이어져야 합니다.
  await expect.poll(() => unavailable).toBeGreaterThanOrEqual(2);
  await expect.poll(() => projectRetries).toBeGreaterThan(0);
  await expect(page.getByTestId('training-time')).toHaveCount(0);
  await expect(page.getByRole('button', { name: '학습 시작', exact: true })).toHaveCount(0);
  mode = 'resume';
  await untilWhileMoving(
    '학습 완료 안내',
    async () => ({
      heading: await heading.textContent(),
      progress: await page
        .locator('#main [role="progressbar"]')
        .evaluateAll((bars) => bars.map((b) => b.getAttribute('aria-valuenow')).join(',')),
    }),
    (v) => v.heading?.trim() === '학습 완료',
    (v) => v.progress,
    480_000,
  );
  await expect(heading).toHaveText('학습 완료');
  await expect(page.getByText('학습한 모델의 평가 결과를 엽니다.')).toBeVisible();
  await expect(page.getByRole('button', { name: '학습 중지', exact: true })).toHaveCount(0);
  await expect(page.getByText(/cuda:\d/)).toHaveCount(0);
  await resultWhileMoving(page, 480_000);
  await expect(page).toHaveURL(/\/result$/);
  await expect(page.getByText(/관리자에게 공간 확보/)).toHaveCount(0);
});

test('학습 기록을 확인할 수 없으면 복구 안내를 보이고 빠진 검사 기록을 처음 검사로 오해시키지 않는다', async ({
  page,
}) => {
  test.setTimeout(300_000);
  writeInspectionPhotos(process.env.MV_E2E_INSPECT_IN as string, 1, false);
  const id = await classification('부분 복구');
  const model = await trainFast(id);
  await api(`/projects/${id}/models/${model}/active`, { reason: '복구 확인' }, 'PUT');
  await page.route(`**/projects/${id}`, async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...(await response.json()), unlinkedInspections: 6 } });
  });
  const results = `**/projects/${id}/models/*/results*`;
  const message = '저장된 학습 완료 기록을 확인할 수 없습니다. 관리자에게 복구를 요청하십시오.';
  await page.route(results, (route) =>
    route.fulfill({ status: 409, json: { code: 'training_history_unavailable', message } }),
  );
  for (const path of ['/watch', '']) {
    await page.goto(`/p/${id}/operate/inspect${path}`);
    const start = page.getByRole('button', {
      name: path ? '실시간 검사 시작' : '검사 시작',
      exact: true,
    });
    const retry = page.getByRole('button', { name: '검사 가능 여부 다시 확인' });
    await expect(retry).toBeVisible();
    await expect(page.getByText(message, { exact: true })).toBeVisible();
    await expect(start).toBeDisabled();
    if (path) continue;
    await expect(page.getByText('검사 시작 불가', { exact: true })).toBeVisible();
    await expect(page.getByText('운영 중', { exact: true })).toHaveCount(0);
    await expect(page.getByText(/작업 기록과 맞지 않는 검사 6건/)).toBeVisible();
    await expect(page.getByText('이 설치에서 열 수 있는 검사 기록이 없습니다.')).toBeVisible();
    await expect(page.getByText('아직 검사한 기록이 없습니다.')).toHaveCount(0);
    await page.getByRole('radio', { name: '서버 폴더' }).check();
    await page.getByLabel('서버에 등록된 입력 폴더').selectOption('라인 1 입고');
    await page.unroute(results);
    await retry.click();
    await expect(start).toBeEnabled();
    await expect(page.getByText('운영 중', { exact: true })).toBeVisible();
    await expect(page.getByText(message)).toHaveCount(0);
  }
});

test('검사 기록 조회를 저장 공간 부족으로 거절하면 이유를 알리고 다음 조회에서 복귀한다', async ({
  page,
}) => {
  test.setTimeout(300_000);
  const id = await classification('검사 조회와 복구');
  const listing = `**/projects/${id}/inspections?archive=**`;
  const warn = page.getByText(/관리자에게 공간 확보/);
  const retry = page.getByRole('button', { name: '다시 시도', exact: true });
  await page.route(listing, storage);
  await page.goto(`/p/${id}/operate/inspect`);
  await expect(page.getByText('학습을 마친 모델이 없습니다')).toBeVisible();
  await expect(warn).toContainText(/8.*20/);
  await expect(retry).toBeVisible();
  await retry.click();
  await page.unroute(listing, storage);
  await expect(page.getByText('아직 검사한 기록이 없습니다.')).toBeVisible();
  await expect(warn).toHaveCount(0);
  const model = await trainFast(id);
  await page.reload();
  await expect(page.getByRole('heading', { name: /비운영 검사 모델/ })).toBeVisible();
  await expect(page.getByRole('heading', { name: /운영 모델/ })).toHaveCount(0);
  await page.route(listing, storage);
  await page.reload();
  await expect(warn).toContainText(/8.*20/);
  const archived = page.getByRole('radio', { name: '보관함', exact: true });
  await archived.check({ force: true });
  await expect(archived).toBeChecked();
  await expect(warn).toHaveCount(1);
  await expect(retry).toHaveCount(1);
  await page.unroute(listing, storage);
  await expect(warn).toHaveCount(0);
  const form = new FormData();
  form.append('files', new Blob([new Uint8Array(partImage(7201, true))]), '검사.png');
  const start = await call<{ id: string }>(`/projects/${id}/models/${model}/inspections/upload`, {
    method: 'POST',
    body: form,
  });
  expect(start.status).toBeLessThan(300);
  const run = start.body.id;
  const endpoint = `**/projects/${id}/inspections/${run}`;
  await page.route(endpoint, storage);
  await page.goto(`/p/${id}/operate/inspect/${run}`);
  await expect(warn).toContainText(/8.*20/);
  await expect(page.getByText(/이 검사를 불러오지 못했습니다/)).toHaveCount(0);
  await page.unroute(endpoint, storage);
  await expect(warn).toHaveCount(0, { timeout: 20_000 });
  await expect(page.getByText(/검사 번호/).first()).toBeVisible({ timeout: 30_000 });
});

test('후보의 장치 대기는 전체와 후보 모두 남은 시간에서 제외하고 저장 공간 경고는 한 번 보인다', async ({
  page,
}) => {
  test.setTimeout(300_000);
  const id = await classification('후보의 진행 조회');
  const job = await api<{ id: string }>(`/projects/${id}/training`, {
    candidateBudget: 2,
    speed: 'fast',
  });
  const path = `**/projects/${id}/jobs/${job.id}`;
  let full = false;
  await page.route(path, async (route) => {
    if (route.request().method() !== 'GET') return route.continue();
    if (full) return storage(route);
    const response = await route.fetch();
    expect(response.status()).toBe(200);
    const body = await response.json();
    const timeEstimate = { basis: 'pace', remainingSeconds: 12 };
    await route.fulfill({
      response,
      json: {
        ...body,
        state: 'running',
        elapsedSeconds: 30,
        timeEstimate,
        selectedModelId: null,
        candidates: [
          {
            ...body.candidates[0],
            state: 'training',
            validation: undefined,
            progress: {
              state: 'queued',
              stage: 'waiting',
              waitReason: 'uncertain_reservation',
              elapsedSeconds: 30,
              timeEstimate,
            },
          },
          ...body.candidates.slice(1),
        ],
      },
    });
  });
  await page.goto(`/p/${id}/train/advanced/search`);
  await confirmScratchStart(page);
  const status = page.locator('.search-progress');
  await expect(status).toContainText('이전 학습의 종료를 확인하지 못해');
  await expect(status).not.toContainText('1분 미만');
  await expect(page.getByTestId('search-time')).toContainText('장치가 배정되면');
  full = true;
  const alert = page.getByText(/관리자에게 공간 확보/);
  await expect(alert).toHaveCount(1);
  await expect(status).toHaveCount(0);
  await page.unrouteAll({ behavior: 'wait' });
  await expect(alert).toHaveCount(0, { timeout: 30_000 });
  await expect(status).toBeVisible();
  await expect
    .poll(async () => (await api<{ state: string }>(`/projects/${id}/jobs/${job.id}`)).state, {
      timeout: 240_000,
      intervals: [1000],
    })
    .toBe('done');
});

test('후보 시험은 모델 목록을 기다리고, 예상 시간 조회를 다시 시도한 뒤 화면에 보인 조건으로 학습한다', async ({
  page,
}) => {
  // 두 후보를 처음부터 학습한다. 4코어 CPU에서 전체 625초가 걸렸고, 1.9배 느린 기계에서는 900초를 넘었다.
  test.setTimeout(4 * 900_000 + 300_000);
  const id = await classification('후보 직접 지정 확인', 320, colourImage);
  const route = `**/projects/${id}/training`;
  let release!: () => void;
  const hold = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route(route + '/catalogue', async (r) => {
    await hold;
    await r.continue();
  });
  let interrupted = true;
  await page.route(route + '/estimate?validationOnly=true', (r) =>
    interrupted ? r.abort('connectionreset') : r.continue(),
  );
  await page.goto(`/p/${id}/train/advanced/search`);
  await confirmScratchStart(page);
  const main = page.getByRole('region', { name: '후보 시험' });
  try {
    await expect(main.getByText('서버의 학습 설정을 불러오는 중…')).toBeVisible();
    await expect(main.getByRole('radio', { name: '직접 지정' })).toHaveCount(0);
  } finally {
    release();
  }
  await main.getByRole('radio', { name: '직접 지정' }).check({ force: true });
  const rows = main.locator('.candidate-row');
  await expect(rows).toHaveCount(2);
  const selected = async () =>
    Promise.all(
      [0, 1].map(async (i) => {
        const fields = rows.nth(i).locator('select');
        const model = await fields.first().inputValue();
        const size = await fields.last().inputValue();
        return { model, ...(size ? { inputSize: Number(size) } : {}) };
      }),
    );
  // 첫 후보는 이 프로젝트의 기본 모델이고, 두 후보는 서로 다르다 (R358)
  const { default: preferred } = await api<{ default: string }>(
    `/projects/${id}/training/catalogue`,
  );
  const opened = await selected();
  expect(opened[0]).toEqual({ model: preferred });
  expect(opened[1]!.model.length).toBeGreaterThan(0);
  expect(opened[0]).not.toEqual(opened[1]);
  // 아래는 입력 크기를 바꿀 수 있는 모델로 잇는다: 빠른 분류에는 고를 크기가 없다
  for (const i of [0, 1])
    await rows.nth(i).locator('select').first().selectOption('efficientnet_b0');
  await rows.nth(1).locator('select').last().selectOption('128');
  const visible = await selected();
  expect(visible).toEqual([
    { model: 'efficientnet_b0' },
    { model: 'efficientnet_b0', inputSize: 128 },
  ]);
  await expect(main.getByText(/후보별 예상 시간을 확인하지 못했습니다/)).toBeVisible();
  interrupted = false;
  await main.getByRole('button', { name: '예상 시간 다시 확인' }).click();
  await expect(main.getByText(/일부 후보는 같은 조건/)).toBeVisible();
  await rows.nth(1).locator('select').last().selectOption('');
  await expect(main.getByText(/같은 모델과 입력 크기/)).toBeVisible();
  await rows.nth(1).locator('select').last().selectOption(String(visible[1]!.inputSize));
  await expect(main.getByText(/같은 모델과 입력 크기/)).toHaveCount(0);
  const received = page.waitForResponse(
    (r) => r.request().method() === 'POST' && r.url().endsWith(`/projects/${id}/training/search`),
  );
  await main.getByRole('button', { name: '후보 시험 시작' }).click();
  const response = await received;
  expect(response.request().postDataJSON()).toEqual({ maxRuns: 2, candidates: visible });
  expect(response.status()).toBe(202);
  const search = await response.json();
  // 멈춘 학습은 900초에 실패하고, 서버가 새 회차를 알리는 동안에만 더 기다린다
  const ended = await untilWhileMoving(
    '후보 시험',
    () => api<SearchJob>(`/projects/${id}/jobs/${search.id}`),
    (j) => ['done', 'failed', 'stopped'].includes(j.state),
    (j) =>
      [
        j.state,
        ...j.candidates.map((c) =>
          [c.state, c.progress?.stage, c.progress?.epoch, c.progress?.step].join(' '),
        ),
      ].join('|'),
    900_000,
  );
  expect(ended.state).toBe('done');
  await expect(main.locator('.search-progress')).toContainText('후보 2개 중 2개 학습 완료', {
    timeout: 10_000,
  });
  await expect(main.locator('.search-progress')).toContainText('재검과 과검출을 합한 수');
  await api(`/projects/${id}`, { normalLabel: null }, 'PATCH');
  await page.reload();
  await expect(main).toContainText('현재 종류 분류');
  await expect(main.locator('.search-progress')).toContainText('당시 양품/불량 분류');
  const done = await api<{
    candidates: { validation: { missed: number | null } }[];
  }>(`/projects/${id}/jobs/${search.id}`);
  expect(done.candidates).toHaveLength(2);
  await expect(main.locator('.candidate')).toHaveCount(2);
  for (const [i, { validation }] of done.candidates.entries()) {
    expect(validation.missed).toBeGreaterThanOrEqual(0);
    const candidate = main.locator('.candidate').nth(i);
    await expect(candidate).toContainText(`불량을 양품으로 오분류 ${validation.missed}장`);
    await expect(candidate).not.toContainText('놓친 불량');
  }
});

for (const [width, height] of [
  [1366, 768],
  [1920, 1080],
] as const)
  test(`서버가 고르는 후보가 모두 파일 없이 시작하면 누르기 전에 까닭과 할 일을 알린다 (${width})`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height });
    const id = await classification('서버가 고르는 후보', 20);
    const { default: first, searchRefusal } = await api<{ default: string; searchRefusal: string }>(
      `/projects/${id}/training/catalogue`,
    );
    test.skip(first !== 'frozen_resnet18', '빠른 분류의 파일이 있는 서버에서만 나오는 안내다');
    test.skip(!searchRefusal, '분류 경량형의 파일도 있는 서버에서는 후보를 고른다');
    await page.goto(`/p/${id}/train/advanced/search`);
    const main = page.getByRole('region', { name: '후보 시험' });
    await expect(main).toContainText('서버가 고르는 후보로는 시작할 수 없습니다.');
    await expect(main).toContainText(searchRefusal);
    await expect(main.getByText('시작하기 전에: 학습 횟수')).toHaveCount(0);
    const start = main.getByRole('button', { name: '후보 시험 시작' });
    await expect(start).toBeDisabled();
    await shot(page, `search-refused-${width}`);
    // 화면이 묻지 않아도 서버의 답은 같다
    const refused = await call<{ message: string }>(`/projects/${id}/training/search`, {
      method: 'POST',
      json: { maxRuns: 2 },
    });
    expect(refused.status).toBe(422);
    expect(refused.body.message).toBe(searchRefusal);
    // 사람이 지정한 후보는 사람의 선택이다
    await main.getByRole('radio', { name: '직접 지정' }).check({ force: true });
    await expect(main).not.toContainText('서버가 고르는 후보로는 시작할 수 없습니다.');
    await expect(main.getByText('시작하기 전에: 학습 횟수')).toBeVisible();
    await expect(start).toBeEnabled();
    // 기본 모델로 시작하고, 파일이 없는 후보는 단일 학습과 같은 문장으로 알린다 (R358)
    const rows = main.locator('.candidate-row');
    await expect(rows.nth(0).locator('select').first()).toHaveValue('frozen_resnet18');
    await expect(rows.nth(1).locator('select').first()).toHaveValue('efficientnet_b0');
    // 빠른 분류의 256이 아니라 이 모델이 실제로 학습하는 크기
    await expect(rows.nth(1).locator('select').nth(1)).toContainText('기본값 (224픽셀)');
    const cause =
      /‘분류 경량형’ 모델의 사전 학습 파일이 없습니다|사전 학습 가중치를 쓰지 않도록 설정/;
    await expect(rows.nth(1)).toContainText(cause);
    await expect(rows.nth(0)).not.toContainText(cause);
    const note = main.getByTestId('scratch-candidates');
    await expect(note).toContainText('사전 학습 파일 없이 처음부터 학습하는 후보가 있습니다');
    await expect(note).toContainText('모두 사람이 확인해야 합니다');
    await shot(page, `search-named-${width}`);
    // 파일이 있는 모델만 남기면 안내도 사라진다
    await rows.nth(1).locator('select').first().selectOption('frozen_resnet18');
    await expect(note).toHaveCount(0);
  });

test('후보 시험을 중지하면 설정으로 돌아가며 기본 학습을 곧바로 요청하지 않는다', async ({
  page,
}) => {
  test.setTimeout(180_000);
  const id = await classification('후보 중지와 다시 학습');
  const train = `/p/${id}/train`;
  await page.goto(train + '/advanced/search');
  await confirmScratchStart(page);
  const main = page.getByRole('region', { name: '후보 시험' });
  await main.getByRole('radio', { name: '직접 지정' }).check({ force: true });
  await main.locator('.candidate-row select').last().selectOption('320');
  await main.getByRole('button', { name: '후보 시험 시작' }).click();
  await main.getByRole('button', { name: '후보 시험 중지' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '중지', exact: true }).click();
  await expect(main.getByRole('heading', { name: '후보 시험을 중지했습니다' })).toBeVisible({
    timeout: 120_000,
  });
  await expect(main.locator('.search-progress').getByRole('progressbar')).toHaveCount(0);
  await page.goto(train);
  const starts: string[] = [];
  page.on('request', (request) => {
    if (request.method() === 'POST' && /\/training(\/search)?$/.test(request.url()))
      starts.push(request.url());
  });
  await expect(page.getByRole('button', { name: /^새 학습 시작/ })).toBeEnabled();
  await page.getByRole('button', { name: '후보 시험 설정 확인' }).click();
  await expect(page).toHaveURL(/\/train\/advanced\/search$/);
  await expect(main.getByRole('heading', { name: '후보 시험을 중지했습니다' })).toBeVisible();
  await expect(main.getByText(/직전 시험의 모델과 입력 크기를 불러왔습니다/)).toBeVisible();
  await expect(main.locator('.candidate-row select').last()).toHaveValue('320');
  expect(starts).toHaveLength(0);
});

test('종류 분류 후보를 자동으로 고르면 오분류와 검증 사진 수를 보이며 현재 판정과 구분한다', async ({
  page,
}) => {
  test.setTimeout(1_500_000);
  const id = await classification('종류 분류 후보 선택 (여러 후보)');
  await api(`/projects/${id}`, { normalLabel: null }, 'PATCH');
  const train = `/p/${id}/train`;
  await page.goto(train);
  await confirmScratchStart(page);
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await resultWhileMoving(page, 360_000);
  await expect(page).toHaveURL(/\/result$/);
  const project = await api<{ latestSearchId: string }>(`/projects/${id}`);
  const job = await api<{
    candidates: { validation: { missed: number | null; wrong: number; total: number } }[];
  }>(`/projects/${id}/jobs/${project.latestSearchId}`);
  expect(job.candidates).toHaveLength(2);
  await page.goto(train + '/advanced/search');
  await confirmScratchStart(page);
  const main = page.getByRole('region', { name: '후보 시험' });
  const history = main.locator('.search-progress');
  await expect(history).toContainText('오분류가 가장 적은 후보');
  await expect(main).not.toContainText(/놓친 불량|과검출/);
  for (const [i, { validation }] of job.candidates.entries()) {
    expect(validation.missed).toBeNull();
    await expect(history.locator('.candidate').nth(i)).toContainText(
      `오분류 ${validation.wrong}장`,
    );
    await expect(history).toContainText(`검증 사진 ${validation.total}장`);
  }
  await api(`/projects/${id}`, { normalLabel: '양품' }, 'PATCH');
  await page.reload();
  await expect(history).toContainText('당시 종류 분류');
  await expect(history).toContainText('현재 양품/불량 분류');
  await expect(history).not.toContainText(/놓친 불량|과검출/);
});

test('진행 중인 검사에서 요약보다 늦은 빈 목록은 새로 고치는 중으로 보이며 목록 조회를 재시도할 수 있다', async ({
  page,
}) => {
  test.setTimeout(240_000);
  const id = await classification('검사 목록 지연 확인');
  const model = await trainFast(id);
  const form = new FormData();
  for (let i = 0; i < 8; i++)
    form.append(
      'files',
      new Blob([new Uint8Array(partImage(8020 + i, i % 2 === 0))]),
      `측정-${i}.png`,
    );

  const r = await call<{ id: string }>(`/projects/${id}/models/${model}/inspections/upload`, {
    method: 'POST',
    body: form,
  });
  expect(r.status).toBeLessThan(300);
  const run = r.body.id;
  const base = `/projects/${id}/inspections/${run}`;
  await expect
    .poll(async () => (await api<{ processed: number }>(base)).processed, { timeout: 120_000 })
    .toBe(8);
  // 첫 조회는 처리 0장일 때의 요약과 목록으로 고정한다. 다음 요약은 실측값을 쓰고 목록만 지연한다.
  let early = true;
  let blocked = true;
  let resume!: () => void;
  const wait = new Promise<void>((resolve) => {
    resume = resolve;
  });
  const list = page.locator('.run-table-wrap');
  await page.route('**' + base, async (route) => {
    if (!early) return route.continue();
    const response = await route.fetch();
    await route.fulfill({
      response,
      json: {
        ...(await response.json()),
        state: 'running',
        processed: 0,
        reviewCount: 0,
        counts: { OK: 0, NG: 0, REVIEW: 0 },
      },
    });
  });
  await page.route('**' + base + '/photos?**', async (route) => {
    if (early) return route.fulfill({ json: { items: [], total: 0, nextCursor: null } });
    if (blocked) {
      await wait;
      return storage(route);
    }
    return route.continue();
  });
  try {
    await page.goto(`/p/${id}/operate/inspect/${run}`);
    await expect(list.getByRole('radio', { name: '재검·불합격 0' })).toBeVisible();
    await expect(list.locator('.state-block')).toHaveCount(0);
    early = false;
    await expect(list.getByRole('radio', { name: '재검·불합격 8' })).toBeVisible();
    await expect(list).toContainText('검사한 사진 목록을 갱신하는 중');
    await expect(list).not.toContainText('이 판정의 사진이 없습니다');
  } finally {
    resume();
  }
  await expect(list).toContainText('관리자에게 공간 확보');
  await expect(list).not.toContainText('이 판정의 사진이 없습니다');
  blocked = false;
  await list.getByRole('button', { name: '다시 시도' }).click();
  await expect(list.locator('tbody tr')).toHaveCount(8);
  await expect(list).not.toContainText('관리자에게 공간 확보');
});

test('학습 중에 따로 연 결과 화면도 새로고침 없이 완료한 모델을 표시한다', async ({ page }) => {
  test.setTimeout(300_000);
  const id = await classification('결과 화면에서 기다리기');
  await api(`/projects/${id}/training`, { speed: 'fast', candidateBudget: 2 });
  await page.goto(`/p/${id}/result`);
  await expect(page.getByRole('link', { name: '학습 진행 확인' })).toBeVisible();
  await expect
    .poll(
      async () => (await api<{ latestModelId: string | null }>(`/projects/${id}`)).latestModelId,
      { timeout: 240_000, intervals: [1000] },
    )
    .toBeTruthy();
  await expect(page.locator('.result-page')).toBeVisible({ timeout: 20_000 });
  await expect(page.getByText('학습을 마친 모델이 없습니다')).toHaveCount(0);
  await expect(page.getByRole('button', { name: '운영', exact: true })).toBeEnabled();
});
