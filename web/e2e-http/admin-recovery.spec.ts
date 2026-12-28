import { expect, test } from '@playwright/test';
import { api } from './site-helpers';

test('CPU 학습의 전체 예약과 장치 사용을 구별하고 작업 상태와 순번을 한글로 표시한다', async ({
  page,
}) => {
  await page.route('**/server/gpus', (route) =>
    route.fulfill({
      json: {
        devices: [
          {
            index: 0,
            logicalIndex: null,
            uuid: 'device',
            name: '계산 장치',
            totalMiB: 4000,
            freeMiB: 2000,
            heldBy: ['train'],
            heldByProjects: {},
            externalProcess: false,
          },
        ],
        settings: {
          gpuCount: 1,
          defaultConcurrency: 1,
          maxConcurrentJobs: 1,
          allowedGpuIndices: null,
        },
        training: { state: 'cpu', preference: 'cpu' },
      },
    }),
  );
  const entries = [
    ['train', 'accepted', null],
    ['work', 'preparing', null],
    ['wait', 'queued', 'priority'],
    ['pause', 'queued', 'project_quota'],
    ['other', 'detached', null],
    ['line', 'disconnected', null],
    ['later', 'queued', 'future_reason'],
  ];
  await page.route(/\/server\/queue(?:\?.*)?$/, (route) =>
    route.fulfill({
      json: {
        items: entries.map(([id, state, waitReason], index) => ({
          id,
          state,
          waitReason,
          kind: index === 4 ? 'inspection' : 'training',
          position: waitReason ? index - 1 : null,
          gpuIndex: null,
          projectName: '작업 ' + index,
          projectId: 'project-' + index,
        })),
      },
    }),
  );
  await page.goto('/admin/gpus');
  const device = page.locator('.gpu-card');
  await expect(device).toContainText('학습에 사용하지 않음');
  await expect(device).not.toContainText('쓰고 있는 학습: 작업 0');
  await expect(device).toContainText('예약');
  await expect(device).not.toContainText('프로그램에는 보이지 않아');
  const queue = page.locator('[aria-labelledby="gpu-queue"]');
  await expect(queue.getByRole('row', { name: /작업 0/ })).toContainText('접수');
  await expect(queue.getByRole('row', { name: /작업 0/ })).not.toContainText('실행 중');
  await expect(queue.getByRole('row', { name: /작업 1/ })).toContainText('준비 중');
  await expect(queue.getByRole('row', { name: /작업 2/ })).toContainText('순서');
  await expect(queue.getByRole('row', { name: /작업 3/ })).toContainText('프로젝트');
  await expect(queue.getByRole('row', { name: /작업 4/ })).toContainText('검사');
  await expect(queue.getByRole('row', { name: /작업 5/ })).toContainText('연결');
  await expect(queue.getByRole('row', { name: /작업 6/ })).toContainText('이유 미확인');
  await expect(queue).not.toContainText(
    /accepted|preparing|project_quota|disconnected|future_reason|priority/,
  );
  await expect(page.getByText(/위의 동시 학습 수/)).toHaveCount(0);
});

test('대기열의 실제 이유와 전체 조치 안내를 구별하고 해당 작업에서 조치를 확인한다', async ({
  page,
}) => {
  const reasons = [
    ['priority', '실행 순서 대기', '순번'],
    ['project_quota', '프로젝트 동시 작업 수 제한', '같은 프로젝트'],
    ['capability_mismatch', '실행 조건 불일치', '실행 환경'],
    ['uncertain_reservation', '기존 예약 상태 미확인', '종료 여부'],
    ['device_reserved', '다른 작업이 장치 예약', '예약한 작업'],
    ['legacy_app_active', '이전 버전 작업 실행 중', '이전 버전'],
    ['external_reservation', '다른 프로그램이 예약', '담당자'],
    ['reservation_store_unavailable', '장치 예약 내역 조회 실패', '저장소'],
    ['reservation_lost', '장치 예약 해제', '다시 배정'],
    ['no_free_gpu', '배정할 GPU 없음', '허용한 장치'],
    ['insufficient_gpu_memory', 'GPU 메모리 부족', '남은 메모리'],
    ['gpu_concurrency_limit', '동시 학습 수 제한', '동시 학습'],
    ['gpu_inventory_unavailable', 'GPU 상태 읽기 실패', '장치 상태'],
  ];
  let busy = false;
  await page.route(/\/server\/queue(?:\?.*)?$/, (route) =>
    route.fulfill({
      json: {
        items: busy
          ? reasons.map(([waitReason], index) => ({
              id: 'work-' + index,
              projectId: 'part',
              projectName: '부품 검사',
              kind: 'training',
              state: 'queued',
              position: index + 1,
              waitReason,
              gpuIndex: null,
            }))
          : [],
      },
    }),
  );
  await page.goto('/admin/gpus');
  const queue = page.locator('[aria-labelledby="gpu-queue"]');
  await expect(queue.getByText('지금 실행 중이거나 대기 중인 작업이 없습니다.')).toBeVisible();
  await expect(page.getByText('배정할 GPU 없음', { exact: true })).not.toBeVisible();
  const rules = page
    .locator('details.adv')
    .filter({ has: page.getByText('대기 이유별 조치 보기', { exact: true }) });
  await rules.locator('summary').click();
  await expect(rules.getByRole('listitem')).toHaveCount(reasons.length);
  busy = true;
  await page.reload();
  const row = queue.locator('tbody tr');
  await expect(row).toHaveCount(reasons.length);
  for (const [index, [, label, action]] of reasons.entries()) {
    const cell = row.nth(index).locator('td').last();
    const button = cell.locator('summary');
    await expect(button).toHaveText(label!);
    await button.focus();
    await page.keyboard.press('Enter');
    await expect(cell.locator('p')).toBeVisible();
    await expect(cell.locator('p')).toContainText(action!);
    await page.keyboard.press('Enter');
    await expect(cell.locator('p')).toBeHidden();
  }
});

test('학습 대기열을 읽는 동안 순서가 바뀌면 서로 다른 시점의 작업을 합치지 않는다', async ({
  page,
}) => {
  let revision = 1;
  let changing = true;
  let drop = false;
  let duplicate = false;
  const offsets: number[] = [];
  await page.route(/\/server\/queue(?:\?.*)?$/, (route) => {
    const offset = Number(new URL(route.request().url()).searchParams.get('offset') ?? 0);
    offsets.push(offset);
    if (offset && changing) revision++;
    const ids = Array.from({ length: 102 }, (_, i) => i + 1);
    if (drop && offset) ids.shift();
    if (duplicate && offset) ids[offset] = ids[offset - 1]!;
    const items = ids.slice(offset, offset + 100).map((i, n) => ({
      id: 'job-long-0000' + i,
      projectId: 'sample',
      projectName: '부품 ' + i,
      position: offset + n + 1,
      kind: 'training',
      state: 'queued',
      waitReason: 'priority',
      gpuIndex: null,
    }));
    return route.fulfill({ json: { items, orderRevision: String(revision) } });
  });
  await page.goto('/admin/gpus');
  const queue = page.locator('[aria-labelledby="gpu-queue"]');
  const rows = queue.locator('tbody tr');
  await expect(queue.getByRole('alert')).toContainText('대기열의 순서가 바뀌어');
  await expect(rows).toHaveCount(0);
  expect(offsets).toEqual([0, 100, 0, 100]);
  changing = false;
  await queue.getByRole('button', { name: '다시 시도' }).click();
  await expect(rows).toHaveCount(102);
  await expect(rows.last()).toContainText('부품 102');
  const ticket = rows.last().locator('th details');
  await expect(ticket.locator('summary')).toHaveText('작업 번호 · …ng-0000102');
  await ticket.locator('summary').click();
  await expect(ticket.locator('span')).toHaveText('job-long-0000102');
  // 마지막 쪽의 한 작업이 빠져도 순서 판본이 다르면 누락을 알린다.
  drop = true;
  changing = true;
  await page.reload();
  await expect(queue.getByRole('alert')).toBeVisible();
  await expect(rows).toHaveCount(0);
  // 순서 판본이 같더라도 작업 번호가 겹치면 서로 다른 작업으로 세지 않는다.
  changing = false;
  drop = false;
  duplicate = true;
  offsets.length = 0;
  await page.reload();
  await expect(queue.getByRole('alert')).toContainText('대기열의 순서가 바뀌어');
  await expect(rows).toHaveCount(0);
  expect(offsets).toEqual([0, 100, 0, 100]);
  duplicate = false;
  await queue.getByRole('button', { name: '다시 시도' }).click();
  await expect(rows).toHaveCount(102);
  await expect(rows.first()).toContainText('부품 1');
});

test('보이지 않는 GPU를 고를 수 없고 대기 한도·저장 여부와 다른 관리자의 변경을 구별한다', async ({
  page,
}) => {
  const path = '/server/gpus/settings';
  const original = await api<{ allowedGpuIndices: number[] | null; maxConcurrentJobs: number }>(
    path,
  );
  const devices = [0, 1].map((index) => ({
    index,
    logicalIndex: index === 0 ? 0 : null,
    uuid: 'device-' + index,
    name: '학습 장치',
    totalMiB: 8192,
    freeMiB: 8000,
    heldBy: [],
    heldByProjects: {},
    externalProcess: false,
  }));
  let state = { maxConcurrentJobs: 2, allowedGpuIndices: null as number[] | null };
  let unavailable = false;
  const read = /\/server\/gpus(?:\?.*)?$/;
  await page.route(read, async (route) => {
    if (unavailable) return route.abort('connectionreset');
    await route.fulfill({
      json: {
        devices,
        training: { state: 'ok', preference: 'auto' },
        settings: { ...state, gpuCount: 2, defaultConcurrency: 2 },
      },
    });
  });
  let writes = 0;
  await page.route('**/server/gpus/settings', async (route) => {
    if (route.request().method() !== 'PUT') return route.continue();
    writes++;
    const prior = route.request().headers()['x-modu-gpu-previous'];
    if (prior !== JSON.stringify([state.allowedGpuIndices, state.maxConcurrentJobs]))
      return route.fulfill({ status: 409, json: { code: 'gpu_settings_changed' } });
    state = route.request().postDataJSON();
    return route.fulfill({ json: state });
  });
  await page.goto('/admin/gpus');
  const form = page.locator('[aria-labelledby="gpu-settings"]');
  const max = form.getByLabel('동시에 돌 학습 수');
  const save = form.getByRole('button', { name: '저장', exact: true });
  await expect(max).toHaveValue('2');
  await form.getByRole('radio', { name: '고른 GPU만 사용' }).check();
  await expect(form).toContainText('설정상 동시 학습 상한 0건');
  await expect(form.getByRole('checkbox', { name: /^GPU 1/ })).toBeDisabled();
  const choices = await form
    .locator('fieldset label')
    .evaluateAll((nodes) => nodes.map((el) => el.getBoundingClientRect().toJSON()));
  expect(choices).toHaveLength(2);
  expect(choices[1].top - choices[0].bottom).toBeGreaterThanOrEqual(4);
  await form.getByRole('checkbox', { name: /^GPU 0/ }).check();
  await expect(form).toContainText('설정상 동시 학습 상한 1건');
  await max.fill('1');
  await save.click();
  await expect(form).toContainText('저장했습니다.');
  expect(state).toEqual({ maxConcurrentJobs: 1, allowedGpuIndices: [0] });
  await max.fill('2');
  await expect(form).not.toContainText('저장했습니다.');
  await expect(form).toContainText('저장하지 않은 변경');
  state = { maxConcurrentJobs: 3, allowedGpuIndices: null };
  await save.click();
  await expect(form.getByRole('alert')).toContainText('다른 곳에서');
  await expect(form).not.toContainText('설정상 동시 학습 상한');
  await expect(save).toBeDisabled();
  expect(state.maxConcurrentJobs).toBe(3);
  expect(writes).toBe(2);
  await form.getByRole('button', { name: '저장된 설정 불러오기' }).click();
  await expect(max).toHaveValue('3');
  await max.fill('4');
  unavailable = true;
  await expect(page.getByRole('alert').filter({ hasText: 'GPU 상태' })).toBeVisible({
    timeout: 14000,
  });
  await expect(save).toBeDisabled();
  unavailable = false;
  await page.getByRole('button', { name: '다시 시도', exact: true }).click();
  await expect(max).toHaveValue('4');
  await expect(save).toBeEnabled();
  expect(writes).toBe(2);
  expect(await api(path)).toEqual(original);
});

test('관리 요약은 허용 장치가 없으면 배정 중지를 표시하고 장치 미확인과 구별한다', async ({
  page,
}) => {
  let state = 'ok';
  const devices = [
    {
      index: 1,
      logicalIndex: 0,
      uuid: 'visible',
      name: '학습 장치',
      totalMiB: 1024,
      freeMiB: 320,
      heldBy: [],
      heldByProjects: {},
      externalProcess: false,
    },
  ];
  await page.route('**/server/gpus', (r) =>
    r.fulfill({
      json: {
        devices,
        training: { state, preference: 'cuda' },
        settings: {
          maxConcurrentJobs: 2,
          allowedGpuIndices: [],
          gpuCount: 1,
          defaultConcurrency: 1,
        },
      },
    }),
  );
  await page.goto('/admin');
  const tile = page.locator('#summary-gpu').locator('../..');
  await expect(tile).toContainText('허용한 장치가 없어 GPU 배정이 중지되었습니다.');
  await expect(tile).not.toContainText('학습에 쓸 수 있는 GPU 1장');
  state = 'unchecked';
  await page.reload();
  await expect(tile).toContainText('확인하지 못');
  await expect(tile).toContainText('허용한 장치가 없어 GPU 배정이 중지되었습니다.');
  await expect(tile).not.toContainText('사용할 수 없습니다');
});

test('저장 후 사라진 GPU를 확인하고, 목록에서 보이는 장치만 남길 수 있다', async ({ page }) => {
  const device = {
    index: 1,
    logicalIndex: 0,
    uuid: 'primary',
    name: '학습 장치',
    totalMiB: 0,
    freeMiB: 0,
    heldBy: [],
    heldByProjects: {},
    externalProcess: false,
  };
  let allowed = [1, 2];
  await page.route('**/server/gpus', (r) =>
    r.fulfill({
      json: {
        devices: [device],
        training: { state: 'unavailable', preference: 'cuda', visibleDevices: 0 },
        settings: {
          maxConcurrentJobs: 2,
          allowedGpuIndices: allowed,
          gpuCount: 1,
          defaultConcurrency: 1,
        },
      },
    }),
  );
  await page.route('**/server/gpus/settings', (r) => {
    expect(r.request().headers()['x-modu-gpu-previous']).toBe('[[1,2],2]');
    allowed = r.request().postDataJSON().allowedGpuIndices;
    return r.fulfill({ json: r.request().postDataJSON() });
  });
  await page.goto('/admin/gpus');
  const form = page.locator('[aria-labelledby="gpu-settings"]');
  await expect(form).toContainText('GPU 2 · 현재 목록에 없는 장치');
  await expect(form).toContainText('학습 환경에서 장치를 확인할 때까지');
  await expect(page.locator('.gpu-card')).toContainText('메모리 사용량 미확인');
  await expect(page.locator('.gpu-card')).toContainText('학습 시작 불가');
  const save = form.getByRole('button', { name: '저장', exact: true });
  await expect(save).toBeDisabled();
  await form.getByRole('button', { name: '사용할 수 없는 선택 해제' }).click();
  await expect(form).toContainText('설정상 동시 학습 상한 1건');
  await save.click();
  await expect(form).toContainText('저장했습니다.');
  expect(allowed).toEqual([1]);
});

test('GPU에서 0이 아닌 메모리는 0으로 반올림하지 않고 장치 보고값과 사용 계산 기준을 밝힌다', async ({
  page,
}) => {
  const devices = [4, 4092, 0, 4097].map((freeMiB, index) => ({
    index,
    logicalIndex: index,
    uuid: 'card-' + index,
    name: '학습 장치',
    totalMiB: 4096,
    freeMiB,
    heldBy: [],
    heldByProjects: {},
    externalProcess: false,
  }));
  await page.route('**/server/gpus', (route) =>
    route.fulfill({
      json: {
        devices,
        training: { state: 'ok', preference: 'auto' },
        settings: {
          gpuCount: 4,
          defaultConcurrency: 4,
          maxConcurrentJobs: 4,
          allowedGpuIndices: null,
        },
      },
    }),
  );
  await page.goto('/admin/gpus');
  const cards = page.locator('.gpu-card');
  await expect(cards).toHaveCount(4);
  await expect(cards.nth(0)).toContainText('남음 4 MiB');
  await expect(cards.nth(0)).not.toContainText('남음 0.0 GB');
  await expect(cards.nth(0)).not.toContainText('남음 0.0 GiB');
  await expect(cards.nth(1)).toContainText('사용·예약 4 MiB');
  await expect(cards.nth(2)).toContainText('남음 0.0 GiB');
  await expect(cards.nth(3)).toContainText('메모리 사용량 미확인');
  await expect(cards.nth(3).getByRole('progressbar')).toHaveCount(0);
  await expect(cards.nth(3).locator('summary')).toHaveCount(0);
  const details = cards.nth(0).locator('details');
  await expect(details.locator('summary')).toHaveText('메모리 계산 기준');
  await details.locator('summary').click();
  await expect(details).toContainText('전체 4,096 MiB · 남음 4 MiB');
  await expect(details).toContainText('사용·예약 4,092 MiB');
  await expect(details).toContainText('시스템이 확보한 메모리');
  await expect(details).toContainText('1,024 MiB');
  await expect(cards.nth(0).getByRole('progressbar')).toHaveAccessibleName(/남음 4 MiB/);
});
