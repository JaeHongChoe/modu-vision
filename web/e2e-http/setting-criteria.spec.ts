import { expect, test, type Page } from '@playwright/test';
import { api, call } from './site-helpers';

test('종류 분류에서 자동 합격 기준 링크는 저장한 표본과 기한을 확인할 수 있다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '저장한 기준',
    task: 'classification',
    variant: 'kinds',
    missRateTarget: 0.03,
  });
  const path = '/projects/' + id + '/review/field-settings';
  const saved = {
    fieldPendingHours: 36,
    fieldAuditPercent: 17,
    goodOnlyStartingMode: 'hold_until_verified',
  };
  await api(path, saved, 'PUT');
  // 서버는 정해진 시작 방식만 저장하고 돌려준다. 잘못된 값은 서버가 보내지 않으므로, 화면이 그런 응답을 거절하는지는
  // 응답을 바꿔 확인한다.
  const refused = await call<{ code: string }>(path, {
    method: 'PUT',
    json: { ...saved, goodOnlyStartingMode: 'invalid' },
  });
  expect(refused.status).toBe(422);
  expect(await api(path)).toEqual(saved);
  const route = '**/api/v2' + path;
  const card = page.getByRole('region', { name: '자동 합격 기준' });
  let state = 'missing';
  await page.route(route, (r) =>
    state === 'space'
      ? r.fulfill(space)
      : r.fulfill({ json: { ...saved, goodOnlyStartingMode: 'invalid' } }),
  );
  await page.goto('/p/' + id + '/settings#pass-targets');
  await expect(card).toBeFocused();
  await expect(card).toContainText('저장한 표본 확인 기준을 읽지 못했습니다.');
  await expect(card).not.toContainText('17%');
  state = 'space';
  const retry = card.getByRole('button', { name: '다시 시도' });
  await retry.click();
  await expect(card).toContainText('저장 공간');
  await page.unroute(route);
  await retry.click();
  for (const text of [
    '목표 미검률 · 3%',
    '표본 확인 비율 · 17%',
    '표본 확인 기한 · 36시간',
    '모델과 양품 이름표 설정에 따라 다릅니다.',
    '이상 영역 검사에서만 씁니다.',
  ])
    await expect(card).toContainText(text);
  await expect(card.getByRole('button', { name: '저장', exact: true })).toHaveCount(0);
  expect(await api(path)).toEqual(saved);
});

test('양품만으로 학습한 모델의 시작 방식은 보류 하나이고 합격 허용이 없는 이유를 말한다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', { name: '시작 방식', task: 'anomaly' });
  await page.goto('/p/' + id + '/settings#pass-targets');
  const group = page.getByRole('radiogroup', { name: '양품만으로 학습한 모델의 시작' });
  const pass = group.getByRole('radio', { name: '불량 검증 없음 · 합격 허용', exact: true });
  const hold = group.getByRole('radio', { name: '합격 후보를 사람이 확인 (기본)', exact: true });
  await expect(hold).toBeChecked();
  await expect(pass).toHaveCount(0);
  await expect(hold).toHaveAccessibleDescription(/양품으로 본 사진도 모두 사람이 확인합니다/);
  await expect(group).toContainText('불량 검증 없이 합격을 허용하는 시작 방식은 제공하지 않습니다');
  for (const width of [1366, 1920, 2560]) {
    await page.setViewportSize({ width, height: 768 });
    expect(
      await hold.evaluate((input) => {
        const name = document
          .getElementById(input.getAttribute('aria-labelledby')!)!
          .getBoundingClientRect();
        const hint = document
          .getElementById(input.getAttribute('aria-describedby')!)!
          .getBoundingClientRect();
        return hint.top > name.bottom && Math.abs(hint.left - name.left) < 10;
      }),
    ).toBe(true);
  }
  // 서버도 같은 값을 받지 않는다
  const refused = await call<{ code: string }>('/projects/' + id + '/review/field-settings', {
    method: 'PUT',
    json: {
      fieldPendingHours: 24,
      fieldAuditPercent: 5,
      goodOnlyStartingMode: 'pass_while_unverified',
    },
  });
  expect(refused.status).toBe(409);
  expect(refused.body.code).toBe('exception_unavailable');
});
async function criteria(page: Page) {
  const { id } = await api<{ id: string }>('/projects', {
    name: '현장 목표 확인',
    task: 'classification',
    variant: 'goodbad',
    missRateTarget: 0.01234,
    targetReviewShare: 0.12345,
  });
  const base = '/projects/' + id;
  const field = base + '/review/field-settings';
  const card = page.getByRole('region', { name: '자동 합격 기준' });
  return {
    base,
    field,
    card,
    path: '/p/' + id + '/settings#pass-targets',
    miss: card.getByLabel('목표 미검률 (%)'),
    audit: card.getByLabel('표본 확인 비율 (%)'),
    submit: card.getByRole('button', { name: '저장', exact: true }),
  };
}
const space = { status: 507, json: { code: 'disk_nearly_full' } };

test('소수점 기준은 그대로 읽고 표본만 바꾸면 기존 목표를 그대로 둔다', async ({ page }) => {
  const { base, card, path, miss, audit, submit } = await criteria(page);
  await page.goto(path);
  await expect(card).toContainText('현장 목표 확인');
  await expect(miss).toHaveValue('1.234');
  await expect(miss).toHaveAttribute('max', '5');
  await miss.fill('5.1');
  await expect(miss).toHaveAttribute('aria-invalid', 'true');
  await expect(submit).toBeDisabled();
  await miss.fill('1.234');
  await expect(card).toContainText('지금 목표 1.234%');
  await expect(card).toContainText('12.345%');
  await expect(card).toContainText('빠른 분류');
  await expect(submit).toBeDisabled();
  await audit.fill('6');
  await submit.click();
  await expect(card).toContainText('저장했습니다: 표본 확인 비율.');
  expect(await api(base)).toMatchObject({ missRateTarget: 0.01234, targetReviewShare: 0.12345 });
  await miss.fill('1.2345');
  await expect(submit).toBeDisabled();
  await miss.fill('1.2');
  await expect(card).toContainText('불량 1,000개 중 합격으로 빠져나갈 수 있는 수를 12개 이하로');
  await submit.click();
  await expect(card).toContainText('지금 목표 1.2%');
  expect(await api(base)).toMatchObject({ missRateTarget: 0.012 });
});

test('저장 직전에 다른 사람이 바꾼 미검률과 표본 비율을 덮지 않는다', async ({ page }) => {
  const { base, field, card, path, miss, audit, submit } = await criteria(page);
  await page.goto(path);
  await expect(audit).toHaveValue('5');
  await miss.fill('4');
  await api(base, { missRateTarget: 0.01 }, 'PATCH');
  await submit.click();
  const reset = card.getByRole('button', { name: '현재 기준 불러오기' });
  await expect(reset).toBeVisible();
  await expect(submit).toBeDisabled();
  await expect(miss).toHaveValue('4');
  expect(await api(base)).toMatchObject({ missRateTarget: 0.01 });
  await reset.click();
  await expect(miss).toHaveValue('1');
  await audit.fill('7');
  const settings = await api<Record<string, unknown>>(field);
  await api(field, { ...settings, fieldAuditPercent: 20 }, 'PUT');
  await submit.click();
  await expect(reset).toBeVisible();
  await expect(submit).toBeDisabled();
  await expect(audit).toHaveValue('7');
  await reset.click();
  await expect(audit).toHaveValue('20');
  expect(await api(field)).toMatchObject({ fieldAuditPercent: 20 });
});

test('표본이나 두 사람 확인 설정을 읽지 못하면 입력을 보존하고 먼저 조회한다', async ({ page }) => {
  for (const endpoint of ['field-settings', 'settings']) {
    const { base, card, path, miss, audit, submit } = await criteria(page);
    const url = '**/api/v2' + base + '/review/' + endpoint;
    await page.route(url, (r) => r.fulfill(space));
    const failed = page.waitForResponse(url);
    await page.goto(path);
    expect((await failed).status()).toBe(507);
    await miss.fill('2');
    await expect(card).toContainText('저장 공간');
    await expect(submit).toBeDisabled();
    await page.unroute(url);
    await card.getByRole('button', { name: '다시 시도' }).click();
    await expect(miss).toHaveValue('2');
    await expect(audit).toHaveValue('5');
    await expect(submit).toBeEnabled();
    expect(await api(base)).toMatchObject({ missRateTarget: 0.01234 });
  }
});

test('표본 저장만 실패하면 먼저 저장한 목표를 알리고 표본만 다시 저장한다', async ({ page }) => {
  const { base, field, card, path, miss, audit, submit } = await criteria(page);
  let saves = 0;
  await page.route('**/api/v2' + base, async (r) => {
    if (r.request().method() === 'PATCH') saves++;
    await r.continue();
  });
  await page.goto(path);
  await miss.fill('3');
  await submit.click();
  await expect(card).toContainText('저장했습니다: 목표 미검률.');
  await audit.fill('8');
  const url = '**/api/v2' + field;
  await page.route(url, (r) => (r.request().method() === 'PUT' ? r.fulfill(space) : r.continue()));
  await submit.click();
  await expect(card).toContainText('저장 공간');
  await expect(card).toContainText('목표 미검률을 저장했습니다.');
  await expect(card).toContainText('표본 확인 비율 저장 여부를 확인하지 못했습니다.');
  expect(await api(base)).toMatchObject({ missRateTarget: 0.03 });
  expect(await api(field)).toMatchObject({ fieldAuditPercent: 5 });
  await expect(audit).toHaveValue('8');
  await page.unroute(url);
  await submit.click();
  await expect(card).toContainText('저장했습니다: 표본 확인 비율.');
  expect(saves).toBe(1);
  expect(await api(field)).toMatchObject({ fieldAuditPercent: 8 });
});

test('목표와 표본을 함께 바꾸면 한 요청이 실패해도 어느 한쪽만 저장되지 않는다', async ({
  page,
}) => {
  const { base, field, card, path, miss, audit, submit } = await criteria(page);
  const writes: string[] = [];
  page.on('request', (request) => {
    if (request.url().endsWith(base) && request.method() === 'PATCH') writes.push('PATCH');
    if (request.url().endsWith(field) && request.method() === 'PUT') writes.push('PUT');
  });
  await page.goto(path);
  await audit.fill('8');
  await miss.fill('3');
  const url = '**/api/v2' + base;
  await page.route(url, (r) =>
    r.request().method() === 'PATCH' ? r.fulfill(space) : r.continue(),
  );
  await submit.click();
  await expect(card).toContainText('저장 공간');
  await expect(card).toContainText('목표 미검률, 표본 확인 비율 저장 여부를 확인하지 못했습니다.');
  await expect(card).not.toContainText('목표 미검률을 저장했습니다.');
  expect(await api(base)).toMatchObject({ missRateTarget: 0.01234 });
  expect(await api(field)).toMatchObject({ fieldAuditPercent: 5 });
  await expect(miss).toHaveValue('3');
  await expect(audit).toHaveValue('8');
  expect(writes).toEqual(['PATCH']);
  await page.unroute(url);
  await submit.click();
  await expect(card).toContainText('저장했습니다: 목표 미검률, 표본 확인 비율.');
  expect(writes).toEqual(['PATCH', 'PATCH']);
  expect(await api(base)).toMatchObject({ missRateTarget: 0.03 });
  expect(await api(field)).toMatchObject({ fieldAuditPercent: 8 });
});
