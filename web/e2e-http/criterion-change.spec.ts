import { test, expect, type Page } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { join, resolve } from 'node:path';
import type { OperationsStatus, DesignationHistory } from '../src/api/generated';
import { api, call, trainFast, upload, until } from './site-helpers';
import { partImage } from './images';

const fresh = async () =>
  (await api<{ id: string }>('/projects', { name: '운영 기준 확인', task: 'classification' })).id;

const currentRevision = async (id: string) => {
  const view = await api<OperationsStatus>('/projects/' + id + '/operations-status');
  expect(view.passCriterionRevision).toMatch(/^[0-9a-f]{64}$/);
  return view.passCriterionRevision;
};

const start = async (page: Page, id: string) => {
  const path = '/projects/' + id;
  const view = () => api<OperationsStatus>(path + '/operations-status');
  const records = async () =>
    (await api<DesignationHistory>(path + '/designations')).passCriterionHistory ?? [];
  const other = async (minimumDefects: number) =>
    api(
      path + '/pass-criterion',
      {
        expectedModelId: null,
        expectedRevision: await currentRevision(id),
        minimumDefects,
        reason: '별도 확인',
      },
      'PUT',
    );
  await page.goto('/p/' + id + '/operate#op-pass-criterion');
  const card = page.locator('.card', { has: page.locator('#op-pass-criterion') });
  const edit = (await view()).activeModelId ? '기준 및 예외 변경' : '최소 불량 사진 수 변경';
  await card.getByText(edit, { exact: true }).click();
  const count = card.getByLabel('최소 불량 사진 수');
  const reason = card.getByLabel('변경 사유');
  const save = card.getByRole('button', { name: '저장', exact: true });
  const flag = card.getByRole('checkbox');
  const restart = card.getByRole('button', { name: '입력을 지우고 다시 작성' });
  const dialog = page.getByRole('alertdialog');
  const confirm = dialog.getByRole('button', { name: '확인하고 저장', exact: true });
  const typed = dialog.getByRole('textbox');
  const put = '**' + path + '/operations-status/pass-criterion';
  const history = card.getByRole('link', { name: '모델 화면에서 변경 이력 보기' });
  return {
    view,
    records,
    other,
    count,
    reason,
    flag,
    save,
    restart,
    card,
    dialog,
    confirm,
    typed,
    put,
    history,
  };
};

test('운영 기준 저장이 겹치면 강화한 값을 지키고 작성 중이던 장수와 사유를 보존한다', async ({
  page,
}) => {
  const id = await fresh();
  await page.clock.install();
  const { view, records, other, count, reason, save, restart, card, put, history } = await start(
    page,
    id,
  );
  await count.fill('60');
  await reason.fill('표본 추가');
  const revision = (await view()).passCriterionRevision;
  await page.route(
    put,
    async (route) => {
      expect(route.request().postDataJSON()).toEqual({
        expectedRevision: revision,
        expectedModelId: null,
        expectedRegionRevision: 0,
        expectedRuleRevision: 0,
        minimumDefects: 60,
        reason: '표본 추가',
      });
      await other(90);
      await route.continue();
    },
    { times: 1 },
  );
  const first = page.waitForResponse(
    (r) => r.url().endsWith('/pass-criterion') && r.request().method() === 'PUT',
  );
  // 충돌 뒤의 재조회와 다음 정기 조회가 각각 끝나야 다음 기준을 작성할 수 있다.
  const refetched = (minimum: number) =>
    page.waitForResponse(
      async (r) =>
        r.request().method() === 'GET' &&
        r.url().endsWith('/projects/' + id + '/operations-status') &&
        r.ok() &&
        ((await r.json()) as OperationsStatus).passCriterion?.minimumDefects === minimum,
    );
  const conflict = refetched(90);
  await save.click();
  expect((await first).status()).toBe(412);
  await conflict;
  await expect(card).toContainText('90장 이상');
  await expect(card).toContainText('입력할 때의 기준');
  await expect(save).toBeDisabled();
  await expect(count).toHaveValue('60');
  await expect(reason).toHaveValue('표본 추가');
  expect(await records()).toHaveLength(1);
  await restart.click();
  await expect(count).toHaveValue('');
  await expect(reason).toHaveValue('');
  await expect(count).toBeFocused();
  await reason.fill('강화 기준 검토');
  await other(120);
  const update = refetched(120);
  await page.clock.fastForward(16000);
  await update;
  await expect(card).toContainText('120장 이상');
  await expect(reason).toHaveValue('강화 기준 검토');
  await expect(count).toBeDisabled();
  await restart.click();
  await expect(count).toBeFocused();
  await count.fill('150');
  await reason.fill('추가로 확보한 사진 반영');
  await expect(save).toBeEnabled();
  await save.click();
  await expect(card).toContainText('자동 합격 기준을 저장했습니다.');
  await expect(card).toContainText('150장 이상');
  expect(await records()).toHaveLength(3);
  await history.click();
  await expect(
    page.getByRole('region', { name: '운영 모델 지정 이력', exact: true }),
  ).toContainText('추가로 확보한 사진 반영');
});

test('다른 사용자가 최소 장수를 바꾸면 이 화면에서 저장한 수와 현재 수를 구별한다', async ({
  page,
}) => {
  await page.clock.install();
  const { other, card, count, reason, save, history, records } = await start(page, await fresh());
  await count.fill('60');
  await reason.fill('검증 사진 추가');
  await save.click();
  const notice = card.getByRole('status').filter({ hasText: '이 화면에서 저장한 기준' });
  await expect(card).toContainText('자동 합격 기준을 저장했습니다.');
  await other(90);
  await page.clock.fastForward(16000);
  await expect(card).toContainText('90장 이상');
  await expect(card).not.toContainText('자동 합격 기준을 저장했습니다.');
  await expect(notice).toContainText('이 화면에서 저장한 기준 · 최소 60장 · 예외 없음');
  await expect(notice).toContainText('현재 기준 · 최소 90장 · 예외 없음');
  await expect(notice).toContainText('현재 기준과 다릅니다.');
  await expect(history).toBeVisible();
  await expect(history).not.toHaveAttribute('target', '_blank');
  expect(await records()).toHaveLength(2);
  await reason.fill('추가 확인');
  await expect(notice).toHaveCount(0);
});

test('다른 사용자가 예외 사유만 바꾸거나 해제해도 이 화면의 직전 저장과 구별한다', async ({
  page,
}) => {
  const { ids, model } = await projectWithModel();
  await page.clock.install();
  const { card, reason, save, flag, typed, confirm, records } = await start(page, ids.zero);
  const other = async (allowException: boolean) =>
    api(
      '/projects/' + ids.zero + '/pass-criterion',
      {
        expectedModelId: model,
        expectedRevision: await currentRevision(ids.zero),
        allowException,
        confirmation: allowException ? '예외 유지' : undefined,
        reason: '두 번째 서면 예외 확인',
      },
      'PUT',
    );
  await flag.check();
  await reason.fill('원래 서면 예외 확인');
  await save.click();
  await typed.fill('자동 합격 허용');
  await confirm.click();
  const notice = card.getByRole('status').filter({ hasText: '이 화면에서 저장한 기준' });
  await expect(card).toContainText('자동 합격 기준을 저장했습니다.');
  await expect(notice).toContainText('이 화면에서 저장한 기준 · 최소 30장 · 예외 허용');
  await expect(notice).not.toContainText('현재 기준과 다릅니다.');
  await other(true);
  await page.clock.fastForward(16000);
  await expect(card).toContainText('두 번째 서면 예외 확인');
  await expect(card).not.toContainText('자동 합격 기준을 저장했습니다.');
  await expect(notice).toContainText('현재 기준과 다릅니다.');
  const earlier = notice.getByText('저장 당시의 예외 사유 보기', { exact: true });
  await expect(notice).toContainText('예외 사유가 바뀌었습니다.');
  await earlier.click();
  await expect(notice.getByText('원래 서면 예외 확인', { exact: true })).toBeVisible();
  await other(false);
  await page.clock.fastForward(16000);
  await expect(flag).not.toBeChecked();
  await expect(card).not.toContainText('두 번째 서면 예외 확인');
  await expect(notice).toContainText('최소 30장 · 예외 허용');
  await expect(notice).toContainText('현재 기준 · 최소 30장 · 예외 없음');
  await expect(notice).not.toContainText('예외 사유가 바뀌었습니다.');
  await expect(notice).toContainText('현재 기준과 다릅니다.');
  expect(await records()).toHaveLength(3);
});

test('장수를 정확히 입력해야 하며 운영 모델 지정 전에도 완화는 다시 확인한다', async ({ page }) => {
  const { count, reason, save, dialog, confirm, typed, view, card, put, records } = await start(
    page,
    await fresh(),
  );
  await reason.fill('기준 수량 확인');
  for (const n of ['9007199254740993', '-5', '30.2', '1e3', '0', '1 0', '3장', '1.0']) {
    await count.fill(n);
    await expect(count).toHaveAttribute('aria-invalid', 'true');
    await expect(count).toHaveValue(n);
    await expect(save).toBeDisabled();
    await count.press('Enter');
    await expect(dialog).toHaveCount(0);
  }
  await count.fill('30');
  await expect(save).toBeDisabled();
  await count.fill('20');
  await save.click();
  await expect(dialog).toContainText('30장 → 20장');
  await expect(dialog).toContainText('다음 운영 모델');
  await expect(dialog).toHaveAttribute(
    'data-help',
    '/help/auto-pass#' + encodeURIComponent('저장-평가-기준과-예외-변경'),
  );
  await typed.fill('기준');
  await typed.press('Enter');
  await expect(confirm).toBeDisabled();
  await typed.press('Escape');
  await expect(save).toBeFocused();
  expect(await records()).toHaveLength(0);
  await save.click();
  await expect(typed).toHaveValue('');
  await typed.fill('기준 완화');
  await page.route(
    put,
    (route) => route.fulfill({ status: 507, json: { code: 'disk_nearly_full' } }),
    { times: 1 },
  );
  await confirm.click();
  await expect(card.getByRole('alert')).toContainText('저장 공간');
  await expect(reason).toHaveValue('기준 수량 확인');
  await expect(count).toHaveValue('20');
  expect((await view()).passCriterion?.minimumDefects).toBe(30);
  await save.click();
  await expect(typed).toHaveValue('');
  await typed.fill('기준 완화');
  const submitted = page.waitForRequest(put);
  await confirm.click();
  expect((await submitted).postDataJSON().confirmation).toBe('기준 완화');
  await expect(card).toContainText('20장 이상');
  expect(await records()).toHaveLength(1);
});

test('변경 사유를 자르지 않고 비어 보이는 사유와 500자 초과는 설명 후 저장을 막는다', async ({
  page,
}) => {
  const { count, reason, save, card, dialog, records } = await start(page, await fresh());
  await count.fill('20');
  const long = '근'.repeat(499) + '거';
  await reason.fill(long + '추가 확인');
  await expect(reason).toHaveValue(long + '추가 확인');
  await expect(reason).toHaveAttribute('aria-invalid', 'true');
  await expect(card).toContainText('500자 이내');
  await expect(save).toBeDisabled();
  await reason.fill('\u200b\u200b');
  await expect(reason).toHaveAttribute('aria-invalid', 'true');
  await expect(card).toContainText('읽을 수 있는');
  await expect(save).toBeDisabled();
  await reason.fill(long);
  await expect(reason).toHaveAttribute('aria-invalid', 'false');
  await save.click();
  const expand = dialog.getByText('변경 사유 전체 보기', { exact: true });
  await expect(expand).toBeVisible();
  await expand.click();
  await expect(dialog.getByText(long, { exact: true })).toBeVisible();
  expect(await records()).toHaveLength(0);
});

test('기준 저장 응답이 유실되면 이력은 새 탭에서 열고 작성 중인 사유와 한 번 저장된 이력을 대조한다', async ({
  page,
}) => {
  const { put, records, card, save, count, reason, history, restart } = await start(
    page,
    await fresh(),
  );
  await count.fill('60');
  await reason.fill('추가 입고분 대조 완료');
  let writes = 0;
  await page.route(put, async (route) => {
    writes++;
    const response = await route.fetch();
    expect(response.status()).toBe(200);
    await route.abort('connectionreset');
  });
  await save.click();
  await expect(card).toContainText('60장 이상');
  await expect(card).toContainText('저장 결과를 확인할 수 없습니다.');
  await expect(card).toContainText('입력할 때의 기준 · 최소 30장');
  await expect(card).toContainText('현재 기준 · 최소 60장');
  await expect(card.getByRole('alert')).toHaveCount(1);
  await expect(save).toBeDisabled();
  await expect(history).toHaveAttribute('target', '_blank');
  await expect(history).toHaveAccessibleName(/새 탭/);
  const popup = page.waitForEvent('popup');
  await history.click();
  const other = await popup;
  await expect(other.getByRole('region', { name: '운영 모델 지정 이력' })).toContainText(
    '추가 입고분 대조 완료',
  );
  await other.close();
  await expect(count).toHaveValue('60');
  await expect(reason).toHaveValue('추가 입고분 대조 완료');
  await expect(save).toBeDisabled();
  await restart.click();
  expect(writes).toBe(1);
  expect(await records()).toHaveLength(1);
  await expect(count).toHaveValue('');
  await expect(reason).toHaveValue('');
});

test('기준 저장 전에 연결이 끊기면 사유를 보존하고 다시 저장하기 전까지 요청하지 않는다', async ({
  page,
}) => {
  const { put, records, card, save, count, reason, history } = await start(page, await fresh());
  await count.fill('70');
  await reason.fill('추가 검증');
  await page.route(put, (route) => route.abort('connectionreset'), { times: 1 });
  await save.click();
  await expect(card).toContainText('저장 결과를 확인할 수 없습니다.');
  await expect(history).toHaveAttribute('target', '_blank');
  await expect(count).toHaveValue('70');
  await expect(reason).toHaveValue('추가 검증');
  await expect(save).toBeEnabled();
  expect(await records()).toHaveLength(0);
  await save.click();
  await expect(card).toContainText('자동 합격 기준을 저장했습니다.');
  await expect(history).not.toHaveAttribute('target', '_blank');
  expect(await records()).toHaveLength(1);
});

for (const failed of ['프로젝트', '운영 기준', '두 조회 모두'] as const) {
  test(`기준 저장을 마친 뒤 ${failed} 응답이 끊겨도 저장한 수와 이력 확인 경로가 남는다`, async ({
    page,
  }) => {
    const id = await fresh();
    const { records, count, reason, save, history, card } = await start(page, id);
    const project = '/api/v2/projects/' + id;
    const statuses: string[] = [];
    let writes = 0;
    const pattern = '**' + project + '**';
    await page.route(pattern, (route) => {
      const req = route.request(),
        name = new URL(req.url()).pathname;
      if (req.method() === 'PUT' && name.endsWith('/pass-criterion')) writes++;
      if (
        req.method() === 'GET' &&
        ((failed !== '운영 기준' && name === project) ||
          (failed !== '프로젝트' && name === project + '/operations-status'))
      ) {
        statuses.push(name);
        return route.abort('connectionreset');
      }
      return route.continue();
    });
    await count.fill('40');
    await reason.fill('처리 결과 대조');
    await save.click();
    await expect.poll(() => new Set(statuses).size).toBe(failed === '두 조회 모두' ? 2 : 1);
    await expect(card).toContainText('저장을 마쳤지만 현재 기준을 확인할 수 없습니다.');
    await expect(card).toContainText('이 화면에서 저장한 기준 · 최소 40장');
    await expect(card).not.toContainText('현재 기준을 확인하고 저장하십시오.');
    await expect(card).not.toContainText('자동 합격 기준을 저장했습니다.');
    await expect(history).toBeVisible();
    await expect(count).toBeDisabled();
    await expect(save).toBeDisabled();
    await page.unroute(pattern);
    await card.getByRole('button', { name: '근거 다시 확인' }).click();
    await expect(card).toContainText('40장 이상');
    await expect(card).toContainText('자동 합격 기준을 저장했습니다.');
    await expect(card).not.toContainText('저장을 마쳤지만');
    await expect(count).toBeEnabled();
    expect(writes).toBe(1);
    expect(await records()).toHaveLength(1);
  });
}

test('모델 지정 전 기준 저장 직후 프로젝트 조회가 507이면 공간 경고에서 상태만 다시 읽는다', async ({
  page,
}) => {
  const id = await fresh();
  const { records, count, reason, save, card } = await start(page, id);
  let writes = 0;
  page.on('request', (req) => {
    if (req.method() === 'PUT' && req.url().endsWith('/pass-criterion')) writes++;
  });
  await page.route(
    '**/api/v2/projects/' + id,
    (route) => route.fulfill({ status: 507, json: { code: 'disk_nearly_full' } }),
    { times: 1 },
  );
  await count.fill('60');
  await reason.fill('조회 실패 중 이력 확인');
  await save.click();
  const notice = page.getByRole('alert').filter({ hasText: '저장 공간' });
  await expect(notice.getByRole('link', { name: '저장 공간 확인 (새 탭)' })).toHaveAttribute(
    'href',
    '/admin/storage?project=' + id,
  );
  await expect(card).toContainText('저장을 마쳤지만 현재 기준을 확인할 수 없습니다.');
  await expect(save).toBeDisabled();
  await notice.getByRole('button', { name: '상태 다시 읽기' }).click();
  await expect(card).toContainText('자동 합격 기준을 저장했습니다.');
  await expect(card).toContainText('60장 이상');
  await expect(notice).toHaveCount(0);
  expect(writes).toBe(1);
  expect(await records()).toHaveLength(1);
});

test('기준 저장 뒤 변경 권한이 사라지면 저장 안내와 변경 양식도 닫는다', async ({ page }) => {
  const id = await fresh();
  const { count, reason, save, card, records, history } = await start(page, id);
  await count.fill('60');
  await reason.fill('저장 뒤 권한 변경 대조');
  await page.route('**/api/v2/projects/' + id, async (route) => {
    const response = await route.fetch(),
      data = await response.json();
    data.access = {
      role: 'viewer',
      canDesignate: false,
      canSetTeamDefault: false,
      teamDefaultRole: 'viewer',
      actions: ['read'],
    };
    await route.fulfill({ response, json: data });
  });
  await save.click();
  await expect(card).toContainText('60장 이상');
  await expect(card.getByText('기준 및 예외 변경', { exact: true })).toHaveCount(0);
  await expect(card.getByText('최소 불량 사진 수 변경', { exact: true })).toHaveCount(0);
  await expect(history).toHaveCount(0);
  await expect(card).not.toContainText('이 화면에서 저장한 기준');
  expect(await records()).toHaveLength(1);
});

test('이전 설치의 큰 최소 장수를 반올림하지 않고 완화 확인을 거쳐 바꾼다', async ({ page }) => {
  const id = await fresh();
  // JSON 숫자를 자바스크립트로 반올림하기 전에 이전 설치의 정수 원문을 보낸다.
  const stored = await call('/projects/' + id + '/pass-criterion', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: `{"minimumDefects":9007199254740993,"expectedModelId":null,"expectedRevision":"${await currentRevision(id)}","reason":"이전 설치의 기준"}`,
  });
  expect(stored.status).toBe(200);
  const { card, records, count, reason, save, dialog, typed, confirm, view } = await start(
    page,
    id,
  );
  await expect(card).toContainText('9,007,199,254,740,993장 이상');
  await expect(card).not.toContainText('9,007,199,254,740,992장');
  await expect(count).toHaveAttribute('placeholder', '9007199254740993');
  await expect(count).toBeEnabled();
  await count.fill('90');
  await reason.fill('최소 장수 재확인');
  await save.click();
  await expect(dialog).toContainText('9,007,199,254,740,993장 → 90장');
  await expect(confirm).toBeDisabled();
  await typed.fill('기준 완화');
  await confirm.click();
  await expect(card).toContainText('90장 이상');
  expect((await view()).passCriterion?.minimumDefects).toBe(90);
  expect(await records()).toHaveLength(2);
});

test('이전 기준이 브라우저의 숫자 범위를 넘으면 원문과 새 기준을 확인하고 바꾼다', async ({
  page,
}) => {
  const id = await fresh();
  const old = '1' + '0'.repeat(310);
  const result = await call('/projects/' + id + '/pass-criterion', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: `{"minimumDefects":${old},"expectedModelId":null,"expectedRevision":"${await currentRevision(id)}","reason":"이전 설정 대조"}`,
  });
  expect(result.status).toBe(200);
  const { card, count, reason, save, dialog, typed, confirm, view } = await start(page, id);
  const label = '최소 장수 전체 보기 (311자리)';
  await expect(card.getByText(label, { exact: true })).toBeVisible();
  await card.getByText(label, { exact: true }).click();
  await expect(card.getByText(old, { exact: true })).toBeVisible();
  await expect(card).not.toContainText(/Infinity|NaN/);
  await expect(card).toContainText('이력에서 끝자리가 달라질 수 있습니다.');
  await expect(count).toBeEnabled();
  await count.fill('90');
  await reason.fill('저장 기준과 복원 후 장수 확인');
  await save.click();
  await expect(dialog).toContainText('→ 90장');
  await expect(confirm).toBeDisabled();
  await dialog.getByText(label, { exact: true }).click();
  await expect(dialog.getByText(old, { exact: true })).toBeVisible();
  await typed.fill('기준 완화');
  await confirm.click();
  await expect(card).toContainText('90장 이상');
  expect((await view()).passCriterion?.minimumDefects).toBe(90);
});

test('사진 복원 프로젝트의 저장값은 남지만 합격 판정에 쓰이지 않음을 변경 전에 알려 준다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '복원 저장값 확인',
    task: 'image_enhancement',
  });
  const { card, save, count, reason, dialog, confirm, typed, view, records } = await start(
    page,
    id,
  );
  const overview = page.locator('.op-overview');
  await expect(overview).toContainText('복원 학습에 쓸 기준 사진을 추가하십시오.');
  await expect(overview).not.toContainText('이름표');
  await expect(overview.getByRole('button', { name: '사진 추가' })).toBeVisible();
  await expect(card).toContainText('최소 불량 사진 수 · 30장');
  await expect(card).toContainText('사진 복원 결과로 합격·불합격을 판정하지 않습니다.');
  await expect(card).not.toContainText('다음 운영 모델에도 적용됩니다.');
  await count.fill('20');
  await reason.fill('저장 항목 확인');
  await save.click();
  await expect(dialog).toContainText('30장 → 20장');
  await expect(dialog).toContainText('저장한 값은 사진 복원에 적용되지 않습니다.');
  await expect(dialog).not.toContainText('불량이 사람 확인 없이 통과');
  await expect(dialog).not.toContainText('다음 운영 모델에도 적용됩니다.');
  await expect(confirm).toBeDisabled();
  await typed.fill('기준 완화');
  await confirm.click();
  await expect(card).toContainText('최소 불량 사진 수 · 20장');
  expect((await view()).passCriterion).toMatchObject({ minimumDefects: 20, rule: 'held' });
  expect(await records()).toHaveLength(1);
});

test('복원 프로젝트의 운영 현황은 사진 쌍 학습과 이미 학습한 복원 모델의 결과를 구별한다', async ({
  page,
}) => {
  test.setTimeout(720000);
  const { id } = await api<{ id: string }>('/projects', {
    name: '복원 결과 안내 확인',
    task: 'image_enhancement',
  });
  const path = '/projects/' + id;
  const { models } = await api<{ models: { model: string; trainable: boolean }[] }>(
    path + '/training/catalogue',
  );
  test.skip(
    !models.some((m) => m.model === 'restoration' && m.trainable),
    '이 서버에는 사진 쌍 복원 학습 환경이 없습니다',
  );
  await upload(
    id,
    Array.from({ length: 8 }, (_, i) => ({
      name: 'scene-' + i + '.png',
      buffer: partImage(3000 + i, false),
    })),
  );
  const { items } = await api<{ items: { id: string }[] }>(path + '/photos');
  expect(items).toHaveLength(8);
  const visit = () => page.goto('/p/' + id + '/operate');
  const view = page.locator('.op-overview');
  await visit();
  await expect(view).toContainText('학습에서 사진 쌍을 고르십시오.');
  await expect(view).not.toContainText('운영 모델을 지정합니다.');
  await view.getByRole('button', { name: '학습으로' }).click();
  await expect(page.getByRole('region', { name: '사진 쌍 학습' })).toBeVisible();
  const job = await api<{ id: string }>(path + '/enhancement/training', {
    pairs: items.map(({ id }, i) => ({ highPhotoId: id, scene: String(i) })),
    degradation: { light: 0.65 },
    epochs: 2,
  });
  const ended = await until(
    '복원 학습',
    () => api<{ state: string }>(path + '/jobs/' + job.id),
    (j) => ['failed', 'done', 'stopped'].includes(j.state),
    600000,
  );
  expect(ended.state).toBe('done');
  await visit();
  await expect(view).toContainText('학습한 복원 모델이 있습니다');
  await expect(view).not.toContainText('학습을 마친 모델이 없습니다');
  await view.getByRole('button', { name: '결과 확인으로', exact: true }).click();
  await expect(
    page.getByRole('region', { name: '복원 결과' }).getByRole('table').first(),
  ).toContainText('SSIM');
});

test('운영 기준을 대조할 수 없는 서버에 이전 방식으로 변경을 보내지 않는다', async ({ page }) => {
  const id = await fresh();
  const pattern = '**/projects/' + id + '/operations-status';
  await page.route(pattern, async (route) => {
    const response = await route.fetch();
    const data = await response.json();
    delete data.passCriterionRevision;
    await route.fulfill({ response, json: data });
  });
  const { card, count, save, records } = await start(page, id);
  await expect(card).toContainText('기준의 변경 여부를 확인할 수 없습니다.');
  await expect(count).toBeDisabled();
  await expect(save).toBeDisabled();
  await page.unroute(pattern);
  const check = card.getByRole('button', { name: '근거 다시 확인' });
  await expect(check).toBeVisible();
  await check.click();
  await expect(count).toBeEnabled();
  expect(await records()).toHaveLength(0);
});

async function projectWithModel(method = 'binary') {
  const ids = JSON.parse(
    execFileSync(
      (process.env.MV_E2E_PYTHON ?? process.env.VISION_AI_PYTHON)!,
      ['-m', 'web.e2e-http.evaluation_fixture', join(process.env.MV_E2E_TMP!, 'projects'), method],
      { cwd: resolve('..'), encoding: 'utf8' },
    ),
  ) as { zero: string };
  const model = 'job_browser_saved_evaluation';
  await api(
    '/projects/' + ids.zero + '/models/' + model + '/active',
    { reason: '운영 평가 대조' },
    'PUT',
  );
  return { ids, model };
}

test('예외가 설정된 모델도 학습 사진을 확인할 수 없으면 상태에서 현재 보류를 분명히 알린다', async ({
  page,
}) => {
  const { ids, model } = await projectWithModel('detection');
  const id = ids.zero;
  const url = '/projects/' + id + '/pass-criterion';
  await api(
    url,
    {
      allowException: true,
      expectedModelId: model,
      expectedRevision: await currentRevision(id),
      confirmation: '자동 합격 허용',
      reason: '저장 평가 예외 설정',
    },
    'PUT',
  );
  const { card } = await start(page, id);
  const status = page.getByRole('region', { name: '상태', exact: true });
  await expect(status).toContainText('자동 합격을 보류합니다.');
  await expect(status).toContainText(
    '예외 설정이 있어도 지금은 합격 후보를 사람이 확인해야 합니다.',
  );
  await expect(status).not.toContainText('담당자 서면 예외 허용');
  await expect(card).toContainText('담당자 서면 예외 허용');
  await expect(card).toContainText('저장 평가 예외 설정');
  const rejected = await call<{ code: string }>(url, {
    method: 'PUT',
    json: {
      allowException: true,
      expectedModelId: model,
      expectedRevision: await currentRevision(id),
      confirmation: '예외 유지',
      reason: '\u200b',
    },
  });
  expect(rejected.status).toBe(422);
  expect(rejected.body.code).toBe('reason_required');
  // 현재 경로로는 쓸 수 없는 예전 사유를 시험 저장소에만 재현한다.
  execFileSync(
    (process.env.MV_E2E_PYTHON ?? process.env.VISION_AI_PYTHON)!,
    [
      '-m',
      'web.e2e-http.evaluation_fixture',
      join(process.env.MV_E2E_TMP!, 'projects'),
      'legacy-reason',
      id,
    ],
    { cwd: resolve('..') },
  );
  const legacy = await api<OperationsStatus>('/projects/' + id + '/operations-status');
  expect(legacy.passCriterion?.exceptionReason).toBe('\u200b');
  await page.reload();
  await expect(card).toContainText('사유에 읽을 수 있는 문자가 없습니다.');
  await expect(status).toContainText('지금은 합격 후보를 사람이 확인해야 합니다.');
  // 문자열 일치 검사는 폭 없는 공백을 지우므로 DOM 원문에서 대조한다.
  expect(await status.textContent()).not.toContain('\u200b');
});

test('예외 확인 중 운영 모델이 바뀌면 원래 모델과 초안을 지키고 새 모델에 적용하지 않는다', async ({
  page,
}) => {
  test.setTimeout(300_000);
  const { id } = await api<{ id: string }>('/projects', {
    name: '서면 예외 확인',
    task: 'classification',
    normalLabel: '양품',
  });
  const path = '/projects/' + id;
  await upload(
    id,
    Array.from({ length: 20 }, (_, i) => ({
      name: i + '.png',
      path: (i < 10 ? '양품' : '불량') + '/' + i + '.png',
      buffer: partImage(i + 35, i >= 10),
    })),
  );
  const designate = (model: string) =>
    api(path + '/models/' + model + '/active', { reason: '검사 대상 변경' }, 'PUT');
  const number = (m: string) => '모델 ' + m.replace(/^job_/, '').slice(0, 6);
  const first = await trainFast(id);
  await designate(first);
  const next = await trainFast(id);
  expect(next).not.toEqual(first);
  await page.clock.install();
  const { records, card, flag, count, reason, save, dialog, confirm, typed, restart } = await start(
    page,
    id,
  );
  await flag.check();
  await count.fill('25');
  await reason.fill('지정 모델 검토');
  await save.click();
  await typed.fill('자동 합격 허용');
  await expect(confirm).toBeEnabled();
  await expect(dialog).toContainText(number(first));
  await designate(next);
  await page.clock.fastForward(16000);
  await expect(confirm).toBeDisabled();
  await expect(dialog).toContainText(number(first));
  await expect(dialog).toContainText('운영 모델을 다시 확인');
  await expect(dialog).not.toContainText('계속하려면');
  await expect(typed).toHaveAttribute('readonly', '');
  await expect(typed).toHaveValue('자동 합격 허용');
  await typed.press('Enter');
  await expect(dialog).toBeVisible();
  await typed.press('Escape');
  await expect(card).toContainText('입력할 때의 모델 · ' + number(first));
  const warning = card.getByRole('alert');
  await expect(warning).toBeFocused();
  await expect(warning).toBeInViewport({ ratio: 1 });
  await expect(card).not.toContainText('30장 이상');
  await expect(reason).toHaveValue('지정 모델 검토');
  await expect(count).toHaveValue('25');
  await expect(flag).toBeChecked();
  await expect(save).toBeDisabled();
  await expect(restart).toHaveCount(0);
  const check = card.getByRole('button', { name: '근거 다시 확인' });
  const modelList = '**/api/v2' + path + '/models*';
  await page.route(modelList, (route) => route.abort('connectionreset'));
  await check.click();
  await expect(page.getByText('모델 목록을 불러오지 못했습니다.', { exact: true })).toBeVisible();
  await expect(reason).toHaveValue('지정 모델 검토');
  await expect(save).toBeDisabled();
  await page.unroute(modelList);
  await check.click();
  await expect(card).toContainText('현재 모델 · ' + number(next));
  await expect(warning).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(restart).toBeVisible();
  await expect(reason).toHaveValue('지정 모델 검토');
  await expect(count).toBeDisabled();
  await expect(save).toBeDisabled();
  await restart.click();
  await expect(reason).toHaveValue('');
  await expect(count).toHaveValue('');
  await expect(flag).not.toBeChecked();
  await expect(count).toBeFocused();
  expect(await records()).toHaveLength(0);
  await flag.check();
  await reason.fill('새 모델 재확인');
  await save.click();
  await expect(dialog).toContainText(number(next));
  await expect(typed).toHaveValue('');
  await expect(confirm).toBeDisabled();
});

test('예외 확인 중 기준이 바뀌면 저장을 막고 초안 옆에서 현재 기준을 확인한다', async ({
  page,
}) => {
  const { ids, model } = await projectWithModel();
  await page.clock.install();
  const { records, card, flag, count, reason, save, dialog, confirm, typed, restart } = await start(
    page,
    ids.zero,
  );
  await flag.check();
  await count.fill('15');
  await reason.fill('비교 사진 수 대조');
  await save.click();
  await typed.fill('자동 합격 허용');
  await expect(confirm).toBeEnabled();
  await api(
    '/projects/' + ids.zero + '/pass-criterion',
    {
      expectedModelId: model,
      expectedRevision: await currentRevision(ids.zero),
      minimumDefects: 90,
      reason: '추가 사진 대조',
    },
    'PUT',
  );
  await page.clock.fastForward(16500);
  await expect(confirm).toBeDisabled();
  await expect(dialog).toContainText('기준을 다시 확인');
  await typed.press('Enter');
  await typed.press('Escape');
  await expect(reason).toHaveValue('비교 사진 수 대조');
  await expect(count).toHaveValue('15');
  await expect(flag).toBeChecked();
  await expect(save).toBeDisabled();
  await expect(card.getByRole('alert')).toHaveCount(1);
  await expect(card).toContainText('입력할 때의 기준 · 최소 30장 · 예외 없음');
  const check = card.getByRole('button', { name: '근거 다시 확인' });
  await expect(check).toBeVisible();
  await check.click();
  await expect(card).toContainText('현재 기준 · 최소 90장 · 예외 없음');
  // 재확인 응답이 도착해도 두 번째 Enter가 같은 자리의 초안 삭제를 실행하지 않는다.
  await page.keyboard.press('Enter');
  await expect(reason).toHaveValue('비교 사진 수 대조');
  await expect(count).toHaveValue('15');
  await expect(flag).toBeChecked();
  await expect(save).toBeDisabled();
  await restart.click();
  await expect(flag).not.toBeChecked();
  await expect(count).toBeFocused();
  expect(await records()).toHaveLength(1);
});

test('자동 합격 예외를 허용하거나 유지할 때 대상과 불량 통과 위험을 확인하고 해제한다', async ({
  page,
}) => {
  const { ids } = await projectWithModel();
  const { view, records, card, flag, reason, count, save, dialog, confirm, typed } = await start(
    page,
    ids.zero,
  );
  await page.setViewportSize({ width: 1366, height: 768 });
  await flag.check();
  await count.fill('10');
  await reason.fill('긴'.repeat(500));
  await save.click();
  await expect(dialog.getByRole('heading')).toBeInViewport({ ratio: 1 });
  await expect(dialog.getByText(/불량이 사람 확인 없이 통과할 수 있습니다/)).toBeInViewport({
    ratio: 1,
  });
  await expect(confirm).toBeInViewport({ ratio: 1 });
  await expect(dialog).toContainText('30장 → 10장');
  await typed.press('Escape');
  await expect(reason).toHaveValue('긴'.repeat(500));
  await count.fill('');
  await reason.fill('담당자 확인 후 변경');
  await save.click();
  await expect(dialog).toContainText('불량이 사람 확인 없이 통과할 수 있습니다.');
  await expect(dialog).toContainText('비교한 불량 사진 1장');
  await expect(dialog).toContainText('최소 불량 사진 수 · 30장');
  await expect(dialog).toContainText('담당자 확인 후 변경');
  await expect(dialog).toContainText('평가 기록 binary zero');
  await expect(confirm).toBeDisabled();
  expect(await records()).toHaveLength(0);
  await typed.fill('자동 합격 허용');
  await confirm.click();
  await expect(card).toContainText('담당자 서면 예외 허용');
  await expect(flag).toBeChecked();
  expect((await view()).passCriterion?.exceptionEnabled).toBe(true);
  await count.fill('90');
  await expect(flag).not.toBeChecked();
  await flag.check();
  await reason.fill('최소 장수 강화');
  await save.click();
  await expect(dialog).toContainText('예외 유지');
  await typed.fill('예외 유지');
  await confirm.click();
  await expect(card).toContainText('90장 이상');
  expect((await view()).passCriterion?.exceptionReason).toBe('담당자 확인 후 변경');
  expect((await records()).at(-1)).toMatchObject({ minimumDefects: 90, allowException: null });
  await flag.uncheck();
  await reason.fill('예외 해제 확인');
  await save.click();
  await expect(card).not.toContainText('담당자 서면 예외 허용');
  await expect(flag).not.toBeChecked();
  expect((await view()).passCriterion?.rule).toBe('held');
  expect(await records()).toHaveLength(3);
});
