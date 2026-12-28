import { expect, test, type Page } from '@playwright/test';
import { join } from 'node:path';
import type { RoutingForecast } from '../src/api/generated';
import { call, fixture } from './site-helpers';

// 진짜 백엔드의 "자동 합격까지 남은 조건": 화면의 수가 자동 합격을 막는 서버 규칙의 수와 같고,
// 예상값은 근거가 있을 때만 예상으로 표시한다. 열린 뒤에는 남은 조건을 말하지 않는다.

const card = (page: Page) => page.getByRole('region', { name: '자동 합격', exact: true });
const row = (page: Page, key: string) => page.locator(`[data-condition="${key}"]`);

const seed = async (...args: string[]) =>
  JSON.parse(await fixture('calibration_fixture', '--held-out', ...args)) as {
    project: string;
    model: string;
  };
const catches = (
  s: { project: string; model: string },
  n: number,
  days: number,
  ...more: string[]
) =>
  fixture(
    'open_gate_fixture',
    s.project,
    s.model,
    '--catches',
    String(n),
    '--days',
    String(days),
    ...more,
  );
const forecast = async (s: { project: string; model: string }) =>
  (await call<RoutingForecast>(`/projects/${s.project}/models/${s.model}/routing-forecast`)).body;

const open = async (page: Page, project: string) => {
  await page.goto(`/p/${project}/result`);
  await card(page)
    .getByRole('button', { name: /근거 보기/ })
    .click();
};

const capture = async (page: Page, name: string) => {
  if (!process.env.MV_CAPTURE_DIR) return;
  for (const [width, theme] of [
    [1366, 'light'],
    [1366, 'dark'],
    [390, 'light'],
  ] as const) {
    await page.setViewportSize({ width, height: 1000 });
    await page.emulateMedia({ colorScheme: theme });
    await card(page).screenshot({
      path: join(process.env.MV_CAPTURE_DIR, `pass-progress-${name}-${theme}-${width}.png`),
    });
  }
};

test('남은 조건과 예상값을 서버의 수 그대로 보이고, 조건을 채우면 남은 조건을 말하지 않는다', async ({
  page,
}) => {
  const s = await seed('--caught');
  await catches(s, 20, 10, '--passing');
  const f = await forecast(s);
  const p = f.progress!;
  const field = p.conditions.find((c) => c.key === 'field_defects')!;
  expect(f.held).toBe(true);
  expect([field.required, field.has, field.remaining]).toEqual([97, 20, 77]);
  expect(p.pace).toMatchObject({ status: 'estimate', parts: 20 });
  // 허용 뒤의 양은 지금보다 적지만 표본 확인이 남으므로 0이 아니다.
  expect(p.opened!.personShare).toBeGreaterThan(0);
  expect(p.opened!.personShare).toBeLessThan(f.evaluation!.personShare);

  await page.goto(`/p/${s.project}/result`);
  const line = card(page).getByTestId('pass-progress-line');
  const met = p.conditions.filter((c) => c.state === 'met').length;
  await expect(line).toContainText(`자동 합격 조건 ${p.conditions.length}개 중 ${met}개 충족`);
  await expect(line).toContainText(`예상 시점: 약 ${p.pace!.days}일 뒤`);
  await capture(page, 'collapsed');
  await open(page, s.project);
  await expect(row(page, 'field_defects')).toContainText('97개 이상');
  await expect(row(page, 'field_defects')).toContainText('77개');
  await expect(page.getByTestId('pass-pace')).toContainText('최근 10일 동안 확정한 불량 부품 20개');
  await expect(page.getByTestId('pass-pace')).toContainText('허용한다는 뜻이 아닙니다');
  await expect(page.getByTestId('pass-opened')).toContainText(/허용 후 약 [\d,]+장\(예상\)/);
  await expect(page.getByTestId('pass-opened')).toContainText('자동 합격 허용 가정');
  await expect(page.getByTestId('pass-opened')).toContainText('시험 사진 50장');
  await expect(card(page)).toContainText('0개부터 다시 셉니다');
  // 충족한 조건은 접어 두며 펼치면 같은 표로 보인다.
  await page.getByText(`충족한 조건 ${met}개`).click();
  await expect(row(page, 'stored_missed')).toContainText('0장');
  await capture(page, 'collecting');

  await catches(s, 97, 0);
  expect((await forecast(s)).held).toBe(false);
  await page.reload();
  await expect(card(page).getByText('자동 합격 조건')).toHaveCount(0);
  await expect(page.getByTestId('pass-progress')).toHaveCount(0);
});

test('불량 부품이 모자라면 예상 시점을 자료 부족으로 표시한다', async ({ page }) => {
  const s = await seed('--caught');
  await catches(s, 2, 10, '--passing', '--audit-all');
  const f = await forecast(s);
  expect(f.auditPercent).toBe(100);
  expect(f.progress!.opened!.personShare).toBe(f.evaluation!.personShare);
  expect((await forecast(s)).progress!.pace).toMatchObject({ status: 'not_enough', parts: 2 });
  await open(page, s.project);
  await expect(page.getByTestId('pass-pace')).toContainText('자료 부족');
  await expect(page.getByTestId('pass-pace')).not.toContainText(/약 [\d,]+일/);
  // 표본 확인이 100%이면 자동 합격을 허용해도 확인할 양이 줄지 않는다.
  await expect(page.getByTestId('pass-opened')).toContainText('지금 판정 기준에서는 줄지 않습니다');
  await capture(page, 'not-enough');
});

test('평가에서 놓친 불량이 있으면 이 모델로 충족할 수 없다고 알리고 예상값을 보이지 않는다', async ({
  page,
}) => {
  const s = await seed();
  const p = (await forecast(s)).progress!;
  expect(p.conditions.find((c) => c.key === 'stored_misclassified')).toMatchObject({
    state: 'blocked',
  });
  expect(p.opened).toBeNull();
  expect(p.openedUnavailable).toBe('evaluation_missed');
  expect(p.pace).toMatchObject({ status: 'other_conditions' });
  await open(page, s.project);
  await expect(row(page, 'stored_misclassified')).toContainText('이 모델로 충족 불가');
  await expect(page.getByTestId('pass-pace')).toContainText('계산하지 않음');
  await expect(page.getByTestId('pass-opened')).toContainText(
    '불량을 놓치거나 잘못 판정해 계산하지 않습니다',
  );
  await expect(card(page)).not.toContainText('허용 후 약');
  await capture(page, 'blocked');
});
