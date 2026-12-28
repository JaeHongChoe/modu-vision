import { expect, test, type Page } from '@playwright/test';
import { pasteText } from './pasteText';

const owner = {
  jobId: 'job_1700000010_a12bcd',
  projectId: '1234abcd',
  projectName: '종료한 이전 검사',
  revision: 'c'.repeat(64),
  state: 'ready',
  gpuIndex: 2,
};
const waiting = {
  id: 'job_1700000020_111111',
  projectId: 'bbbbbbbb',
  projectName: '다음 검사',
  kind: 'training',
  state: 'queued',
  gpuIndex: null,
  waitReason: 'uncertain_reservation',
  position: 1,
};

async function incoming(page: Page) {
  const data = {
    orderRevision: 'view',
    items: [waiting],
    unconfirmedReservations: [
      owner,
      ...['active', 'remote', 'unverified'].map((state, i) => ({
        ...owner,
        state,
        gpuIndex: null,
        jobId: 'held-' + i,
        projectName: '예약 ' + i,
      })),
    ],
  };
  let reads = 0;
  await page.route('**/server/queue', (route) => {
    reads++;
    return route.fulfill({ json: data });
  });
  await page.goto('/admin/gpus');
  const queue = page.locator('[aria-labelledby="gpu-queue"]');
  await expect(queue).toContainText('확인이 필요한 장치 예약');
  await expect(queue).toContainText('대기 순번에는 다른 작업 공간의 작업도 포함');
  await expect(queue).toContainText('다음 검사');
  await expect(queue).toContainText('기존 예약 상태 미확인');
  await expect(queue).toContainText('종료한 이전 검사');
  await expect(queue).toContainText(owner.jobId);
  await expect(queue).toContainText('아직 실행 중');
  await expect(queue).toContainText('원격');
  await expect(queue).toContainText('종료를 확인할 수 없');
  const open = queue.getByRole('button', { name: '예약 해제 검토' });
  await expect(open).toHaveCount(1);
  await open.click();
  const dialog = page.getByRole('dialog', { name: '장치 예약 해제' });
  await expect(dialog).toContainText(owner.projectName);
  await expect(dialog).toContainText(owner.jobId);
  await expect(dialog).toContainText('GPU 2');
  await expect(dialog).not.toContainText('다음 검사');
  const reason = dialog.getByLabel('확인 근거');
  const confirm = dialog.getByRole('checkbox');
  const submit = dialog.getByRole('button', { name: '예약 해제', exact: true });
  return { queue, data, open, dialog, reason, confirm, submit, reads: () => reads };
}

const reasonText = '작업 종료와 장치 사용 상태 확인';

test('예약 해제의 근거는 붙여 넣은 끝과 한 줄 조건을 확인한 뒤 보낸다', async ({ page }) => {
  const calls: unknown[] = [];
  await page.route('**/queue/reservations/*/confirm-release', async (route) => {
    calls.push(route.request().postDataJSON());
    state.data.unconfirmedReservations.shift();
    await route.fulfill({ json: { jobId: owner.jobId, released: true, outcomeRecorded: true } });
  });
  const state = await incoming(page);
  const { dialog, reason, confirm, submit } = state;
  const valid = '종료한 작업을 대조했습니다. '.repeat(40).slice(0, 498) + '🟡끝';
  expect([...valid]).toHaveLength(500);
  await confirm.check();
  for (const [input, error] of [
    ['종료 기록\n장치 확인', /한 줄/],
    ['확인\u200b 근거', /보이지 않는 문자/],
    ['\u115f\u3164\u2800', /읽을 수 있는 문자/],
    [valid + '자', /501자.*500자/],
  ] as const) {
    await pasteText(reason, input);
    await expect(reason).toHaveValue(input);
    await expect(reason).toHaveAccessibleDescription(error);
    await expect(reason).toHaveAttribute('aria-invalid', 'true');
    await expect(submit).toBeDisabled();
    await reason.press('Enter');
    await expect(dialog).toBeVisible();
    await expect(reason).toHaveValue(input);
    expect(calls).toHaveLength(0);
  }
  await pasteText(reason, '  ' + valid + '  ');
  await expect(reason).not.toHaveAttribute('aria-invalid', 'true');
  await expect(reason).toHaveValue('  ' + valid + '  ');
  await expect(submit).toBeEnabled();
  await submit.click();
  await expect(dialog).toBeHidden();
  expect(calls).toEqual([{ revision: owner.revision, reason: valid, confirm: true }]);
});

test('예약을 보유한 이전 작업의 종료 근거를 입력하고 해제한 뒤 대기열을 다시 읽는다', async ({
  page,
}) => {
  const calls: unknown[] = [];
  await page.route('**/queue/reservations/*/confirm-release', async (route) => {
    calls.push(route.request().postDataJSON());
    expect(route.request().method()).toBe('POST');
    expect(new URL(route.request().url()).pathname).toBe(
      '/api/v2/projects/' +
        owner.projectId +
        '/queue/reservations/' +
        owner.jobId +
        '/confirm-release',
    );
    state.data.unconfirmedReservations.shift();
    await route.fulfill({ json: { jobId: owner.jobId, released: true, outcomeRecorded: true } });
  });
  const state = await incoming(page);
  const { queue, dialog, open, reason, confirm, submit } = state;
  await expect(submit).toBeDisabled();
  await confirm.check();
  await reason.fill('\u200b'.repeat(3));
  await expect(submit).toBeDisabled();
  await reason.fill('가😊');
  await expect(submit).toBeDisabled();
  await reason.fill(' 가 ');
  await expect(submit).toBeDisabled();
  await reason.fill('  ' + reasonText + '  ');
  await expect(submit).toBeEnabled();
  await dialog.getByRole('button', { name: '예약 유지' }).click();
  await expect(dialog).toBeHidden();
  expect(calls).toHaveLength(0);
  await open.click();
  await expect(reason).toHaveValue('');
  await expect(confirm).not.toBeChecked();
  await reason.fill('  ' + reasonText + '  ');
  await expect(submit).toBeDisabled();
  await confirm.check();
  const previous = state.reads();
  await submit.click();
  await expect(dialog).toBeHidden();
  await expect.poll(state.reads).toBeGreaterThan(previous);
  await expect(open).toHaveCount(0);
  await expect(queue).toContainText('예약을 해제했습니다');
  expect(calls).toEqual([{ revision: owner.revision, reason: reasonText, confirm: true }]);
});

test('바뀐 예약의 확인을 재사용하지 않고 해제 결과 기록 실패를 구별한다', async ({ page }) => {
  const revisions: string[] = [];
  const next = 'd'.repeat(64);
  await page.route('**/queue/reservations/*/confirm-release', async (route) => {
    revisions.push(route.request().postDataJSON().revision);
    if (revisions.length === 1) {
      state.data.unconfirmedReservations[0] = { ...owner, revision: next };
      await route.fulfill({
        status: 409,
        json: { code: 'reservation_changed', message: '확인한 예약이 바뀌었습니다.' },
      });
    } else {
      state.data.unconfirmedReservations.shift();
      await route.fulfill({ json: { jobId: owner.jobId, released: true, outcomeRecorded: false } });
    }
  });
  const state = await incoming(page);
  const { queue, dialog, open, reason, confirm, submit } = state;
  await reason.fill(reasonText);
  await confirm.check();
  const previous = state.reads();
  await submit.click();
  await expect.poll(state.reads).toBeGreaterThan(previous);
  await expect(dialog).toContainText(/예약.*바뀌/);
  await expect(submit).toBeDisabled();
  await dialog.getByRole('button', { name: '예약 유지' }).click();
  await open.click();
  await expect(reason).toHaveValue('');
  await expect(confirm).not.toBeChecked();
  await reason.fill('다시 확인한 뒤 해제');
  await confirm.check();
  await submit.click();
  await expect(dialog).toBeHidden();
  await expect(queue.getByRole('alert')).toContainText('해제 결과를 기록하지 못했습니다');
  await expect(queue).not.toContainText('예약을 해제했습니다');
  expect(revisions).toEqual([owner.revision, next]);
});

test('상태를 다시 읽는 동안 해제 대상이 달라지면 확인 창을 유지하고 전송을 막는다', async ({
  page,
}) => {
  let posted = 0;
  await page.route('**/queue/reservations/*/confirm-release', (route) => {
    posted++;
    return route.abort();
  });
  const { data, reads, dialog, reason, confirm, submit } = await incoming(page);
  await reason.fill(reasonText);
  await confirm.check();
  await expect(submit).toBeEnabled();
  const before = reads();
  data.unconfirmedReservations[0] = { ...owner, state: 'active' };
  await expect.poll(reads, { timeout: 9000 }).toBeGreaterThan(before);
  await expect(dialog).toContainText(/예약.*바뀌/);
  await expect(submit).toBeDisabled();
  await expect(reason).toHaveValue(reasonText);
  const changed = reads();
  data.unconfirmedReservations[0] = owner;
  await expect.poll(reads, { timeout: 9000 }).toBeGreaterThan(changed);
  await expect(dialog).toContainText(/예약.*바뀌/);
  await expect(confirm).not.toBeChecked();
  await expect(submit).toBeDisabled();
  await page.keyboard.press('Escape');
  await expect(dialog).toBeHidden();
  expect(posted).toBe(0);
});

test('예약 검토 중 공간 부족으로 대기열을 읽지 못하면 확인을 무효화하고 저장을 요청하지 않는다', async ({
  page,
}) => {
  let posted = 0;
  await page.route('**/queue/reservations/*/confirm-release', (route) => {
    posted++;
    return route.abort();
  });
  const { dialog, reason, confirm, submit, open } = await incoming(page);
  await reason.fill(reasonText);
  await confirm.check();
  await expect(submit).toBeEnabled();
  await page.route(
    '**/server/queue',
    (route) => route.fulfill({ status: 507, json: { code: 'disk_nearly_full' } }),
    { times: 1 },
  );
  await expect(dialog.getByRole('alert')).toContainText('저장 공간', { timeout: 9000 });
  await expect(dialog.getByRole('alert')).toContainText('직접 정리할 수 없으면');
  await expect(dialog.getByRole('alert')).toContainText(
    '설치 관리자에게 공간 확보를 요청하십시오.',
  );
  await expect(dialog.getByRole('alert')).toContainText(
    '공간을 확보한 뒤 창을 닫고 대기열을 다시 읽으십시오.',
  );
  const storage = dialog.getByRole('link', { name: '저장 공간 확인 (새 탭)' });
  await expect(storage).toHaveAttribute('href', '/admin/storage?project=' + owner.projectId);
  await expect(storage).toHaveAttribute('target', '_blank');
  await expect(storage).toHaveAttribute('rel', 'noopener');
  await expect(submit).toBeDisabled();
  await expect(confirm).not.toBeChecked();
  await expect(reason).toHaveValue(reasonText);
  await expect(page.locator('[aria-labelledby="gpu-queue"]')).toContainText('종료한 이전 검사', {
    timeout: 12000,
  });
  await expect(submit).toBeDisabled();
  await dialog.getByRole('button', { name: '예약 유지' }).click();
  await open.click();
  await expect(reason).toHaveValue('');
  await expect(confirm).not.toBeChecked();
  expect(posted).toBe(0);
});

test('장치 예약 해제 중 공간이 부족하면 작업 기록을 대조하기 전에는 다시 해제하지 않는다', async ({
  page,
}) => {
  let posted = 0;
  await page.route('**/queue/reservations/*/confirm-release', (route) => {
    posted++;
    return route.fulfill({ status: 507, contentType: 'text/plain', body: 'No space' });
  });
  const { queue, dialog, reason, confirm, submit } = await incoming(page);
  await reason.fill(reasonText);
  await confirm.check();
  await submit.click();
  const problem = dialog.getByRole('alert');
  await expect(problem).toContainText('예약 해제 결과를 확인하지 못했습니다.');
  await expect(problem).toContainText('직접 정리할 수 없으면');
  await expect(problem).toContainText('설치 관리자에게 공간 확보를 요청하십시오.');
  const link = problem.getByRole('link', { name: '저장 공간 확인 (새 탭)' });
  await expect(link).toHaveAttribute('href', '/admin/storage?project=' + owner.projectId);
  await expect(link).toHaveAttribute('target', '_blank');
  await expect(submit).toBeDisabled();
  await expect(confirm).not.toBeChecked();
  await expect(reason).toHaveValue(reasonText);
  await dialog.getByRole('button', { name: '예약 유지' }).click();
  const outcome = queue.getByRole('alert');
  await expect(outcome).toContainText(owner.jobId);
  await expect(outcome).toContainText('다시 요청하기 전에 대기열과 작업 기록을 확인하십시오.');
  await expect(outcome.getByRole('link')).toHaveAttribute(
    'href',
    '/admin/storage?project=' + owner.projectId,
  );
  await expect(queue).not.toContainText('예약을 해제했습니다.');
  expect(posted).toBe(1);
});

test('현재 목록에 없는 예약 장치를 확인란 옆에서 구별하고 확인 문구와 선택 상자를 같은 줄에서 읽는다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.route('**/server/gpus', (route) =>
    route.fulfill({
      json: {
        devices: [],
        settings: {
          gpuCount: 0,
          defaultConcurrency: 1,
          maxConcurrentJobs: 1,
          allowedGpuIndices: null,
        },
        training: { state: 'cpu', preference: 'cpu' },
      },
    }),
  );
  const { dialog, confirm } = await incoming(page);
  await expect(dialog).toContainText('예약 장치');
  await expect(dialog).toContainText('GPU 2 · 현재 목록에 없는 장치');
  const aligned = await confirm.evaluate((el) => {
    const label = el.closest('label')!;
    const range = document.createRange();
    range.selectNodeContents(label.lastChild!);
    const first = range.getClientRects()[0]!;
    const box = el.getBoundingClientRect();
    return box.top < first.bottom && box.bottom > first.top && box.right < first.left;
  });
  expect(aligned).toBe(true);
});

test('여러 장치와 전체 장치의 예약 범위가 목록과 확인 창에서 일치한다', async ({ page }) => {
  const scopes = [
    ['entire', '모든 장치'],
    ['group', '여러 장치'],
    ['identified', '장치 식별자로 예약'],
  ] as const;
  await page.route('**/server/queue', (route) =>
    route.fulfill({
      json: {
        items: [],
        orderRevision: 'stable',
        unconfirmedReservations: scopes.map(([deviceScope], i) => ({
          ...owner,
          gpuIndex: null,
          deviceScope,
          jobId: 'held-' + i,
        })),
      },
    }),
  );
  await page.goto('/admin/gpus');
  const card = page.locator('[aria-labelledby="gpu-queue"]');
  const buttons = card.getByRole('button', { name: '예약 해제 검토' });
  await expect(buttons).toHaveCount(scopes.length);
  await expect(card).toContainText(
    '대기열에 표시할 작업이 없습니다. 위의 장치 예약은 별도로 확인하십시오.',
  );
  await expect(card).not.toContainText('지금 실행 중이거나 대기 중인 작업이 없습니다.');
  const dialog = page.getByRole('dialog', { name: '장치 예약 해제' });
  for (const [i, [, label]] of scopes.entries()) {
    const button = buttons.nth(i);
    await expect(button).toHaveAccessibleDescription(new RegExp(label + '.*held-' + i));
    await button.click();
    await expect(dialog).toContainText(label);
    await expect(dialog).toContainText('held-' + i);
    await expect(dialog).not.toContainText('장치 번호 미확인');
    await expect(dialog.getByRole('checkbox')).not.toBeChecked();
    await dialog.getByRole('button', { name: '예약 유지' }).click();
    await expect(dialog).toBeHidden();
  }
});

test('장치에 남은 예약은 대기열과 같은 프로젝트만 표시하고 실행 중인 학습으로 세지 않는다', async ({
  page,
}) => {
  const device = {
    index: 0,
    logicalIndex: 0,
    uuid: 'one',
    name: '연산 장치',
    totalMiB: 8192,
    freeMiB: 6000,
    heldBy: [owner.jobId],
    heldByProjects: { [owner.jobId]: owner.projectId },
    externalProcess: false,
  };
  await page.route('**/server/gpus', (route) =>
    route.fulfill({
      json: {
        devices: [
          device,
          {
            ...device,
            uuid: 'two',
            index: 1,
            logicalIndex: 1,
            heldByProjects: { [owner.jobId]: waiting.projectId },
          },
        ],
        training: { state: 'ok', preference: 'auto' },
        settings: {
          gpuCount: 2,
          defaultConcurrency: 2,
          maxConcurrentJobs: 2,
          allowedGpuIndices: null,
        },
      },
    }),
  );
  await page.route('**/server/queue', (route) =>
    route.fulfill({
      json: {
        items: [waiting],
        orderRevision: 'known',
        unconfirmedReservations: [{ ...owner, gpuIndex: null, deviceScope: 'entire' }],
      },
    }),
  );
  await page.goto('/admin/gpus');
  const cards = page.locator('.gpu-card');
  await expect(page.locator('[aria-labelledby="gpu-queue"]')).toContainText(owner.projectName);
  await expect(cards.nth(0)).toContainText('작업 예약: ' + owner.projectName);
  await expect(cards.nth(0)).not.toContainText('프로젝트 미확인');
  await expect(cards.nth(0)).not.toContainText('쓰고 있는 학습');
  await expect(cards.nth(1)).toContainText('프로젝트 미확인');
  await expect(cards.nth(1)).not.toContainText(owner.projectName);
  await expect(cards.nth(1)).not.toContainText(waiting.projectName);
});
