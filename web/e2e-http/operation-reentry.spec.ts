import { expect, test } from '@playwright/test';
import { partImage } from './images';
import { api, trainFast, upload } from './site-helpers';

test('운영 현황에 지정한 모델 번호와 재지정 이후의 독립 확인 조건을 표시한다', async ({ page }) => {
  test.setTimeout(300_000);
  const { id } = await api<{ id: string }>('/projects', {
    name: '운영 모델 재지정',
    task: 'classification',
    normalLabel: '양품',
  });
  const path = '/projects/' + id;
  await upload(
    id,
    Array.from({ length: 20 }, (_, i) => ({
      name: i + '.png',
      path: (i < 10 ? '양품' : '불량') + '/' + i + '.png',
      buffer: partImage(i + 10, i >= 10),
    })),
  );
  const designate = async (model: string) =>
    api(path + '/models/' + model + '/active', { reason: '재지정 후 자동 합격 보류 확인' }, 'PUT');
  const first = await trainFast(id);
  await designate(first);
  const last = await trainFast(id);
  expect(last).not.toEqual(first);
  await designate(last);
  // 키 이름과 번호로 상태 영역의 설명 너비가 좁아져도 링크를 두 줄로 나누지 않는다.
  await api(path + '/inference-keys', { name: '수신 대조', monitor: false });
  const status = page.getByRole('region', { name: '상태', exact: true });
  const number = (m: string) => '모델 ' + m.replace(/^job_/, '').slice(0, 6);
  const overview = '/p/' + id + '/operate';
  await page.clock.install();
  await page.goto(overview);
  await expect(status).toBeVisible();
  await expect.soft(status).toContainText(number(last));
  await expect(status).not.toContainText('재지정');
  const initial = page.viewportSize()!;
  const evidence = status.getByRole('link', { name: '근거 보기', exact: true });
  await expect(evidence).toBeVisible();
  for (const width of [1366, 1050, 1170, 1280, 1440]) {
    await page.setViewportSize({ width, height: 768 });
    expect
      .soft(
        await evidence.evaluate((el) => {
          const label = document.createRange();
          label.selectNodeContents(el);
          return label.getClientRects().length;
        }),
        '근거 보기 너비 ' + width,
      )
      .toBe(1);
  }
  await page.setViewportSize(initial);
  await designate(first);
  await page.clock.fastForward(16_000);
  const changed = page.getByRole('alert').filter({ hasText: '운영 모델이 변경되었습니다' });
  await expect(changed).toBeVisible();
  await expect.soft(status).not.toContainText(number(last));
  await expect.soft(status.getByRole('link', { name: '근거 보기' })).toHaveCount(0);
  await changed.getByRole('button', { name: '다시 시도' }).click();
  await expect(changed).toHaveCount(0);
  await expect(status).toContainText(number(first));
  await expect(status).toContainText('재지정 후');
  await page.reload();
  await expect(status).toBeVisible();
  await expect.soft(status).toContainText(number(first));
  await expect(status).toContainText('보류');
  await expect(status).toContainText('재지정 후');
  await expect(status).toContainText('불량 97묶음');
  await expect(status).toContainText('양품 1묶음');
  await expect(status.getByRole('link', { name: '누적 근거 보기' })).toHaveAttribute(
    'href',
    '/p/' + id + '/result#pass-evidence',
  );
  await status.getByRole('link', { name: '재지정 확인 기준' }).click();
  const section = page.getByRole('heading', { name: '이전 운영 모델을 다시 지정할 때' });
  await expect(section).toBeFocused();
  await expect(section).toBeInViewport();
  // 별도 세션의 재검을 반영하되 새 조회가 실패하면 오래된 합격 근거를 현재 상태로 보이지 않는다.
  await page.goto(overview);
  await expect(status).toContainText('불량 97묶음');
  await expect(page.locator('[aria-labelledby="op-todo"]')).toContainText('확인할 사진이 없습니다');
  const projectUrl = '**/api/v2' + path;
  const runsUrl = '**/api/v2' + path + '/inspections?archive=available';
  let interrupted = false;
  await page.route(projectUrl, async (route) => {
    if (interrupted) return route.abort('connectionreset');
    const response = await route.fetch();
    const data = await response.json();
    Object.assign(data.validationPolicy.reentryEvidence, { missed: 1, missRateUpper95: 1 });
    Object.assign(data.validationPolicy.fieldEvidence, { missed: 9, approximateUnits: true });
    await route.fulfill({ response, json: data });
  });
  await page.route(runsUrl, async (route) => {
    const response = await route.fetch();
    const data = await response.json();
    data.items = [{ id: 'review', state: 'needs_review', reviewCount: 4 }];
    await route.fulfill({ response, json: data });
  });
  await page.clock.fastForward(31_000);
  await expect.soft(status).toContainText('놓친 불량이 있어');
  await expect(status).toContainText('놓친 불량 1');
  await expect(status).not.toContainText('현장 확인 누적');
  await expect.soft(page.locator('[aria-labelledby="op-todo"]')).toContainText('재검 4장');
  interrupted = true;
  await page.clock.fastForward(31_000);
  const retryEvidence = status
    .getByRole('alert')
    .filter({ hasText: '자동 합격 근거를 다시 읽지 못했습니다' });
  await expect.soft(retryEvidence).toBeVisible();
  await expect.soft(status).not.toContainText('불량 97묶음');
  await expect(status.locator('a[href*="#pass-evidence"]')).toHaveCount(0);
  interrupted = false;
  await retryEvidence.getByRole('button', { name: '다시 시도' }).click();
  await expect(retryEvidence).toHaveCount(0);
  await expect(status).toContainText('놓친 불량이 있어');
  await page.unroute(projectUrl);
  await page.unroute(runsUrl);
  for (const role of ['viewer', 'inspector'] as const) {
    await page.route(projectUrl, async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      data.access = {
        role,
        canDesignate: false,
        canSetTeamDefault: false,
        teamDefaultRole: 'viewer',
        actions: role === 'viewer' ? ['read'] : ['read', 'inspect', 'review', 'export'],
      };
      await route.fulfill({ response, json: data });
    });
    await page.goto(overview);
    await expect(status).toContainText('재지정 후');
    await expect(status.getByRole('link', { name: '누적 근거 보기' })).toHaveCount(0);
    await status.locator('summary').filter({ hasText: '누적 근거 보기' }).click();
    await expect(status).toContainText('현장에서 확인한 불량');
    await expect(status).toContainText('놓칠 수 있는 비율');
    await expect(status).toContainText('계산할 수 없음');
    await expect(status.getByRole('link', { name: '자동 합격 기준 읽기' })).toHaveAttribute(
      'href',
      /\/help\/auto-pass#/,
    );
    await expect(page.getByText('기준 및 예외 변경', { exact: true })).toHaveCount(0);
    await page.unroute(projectUrl);
  }

  for (const [change, message] of [
    [
      { caught: 2, missed: 1, confirmedGood: 1, additionalZeroMissDefectsNeeded: 200 },
      '놓친 불량이 있어',
    ],
    [{ missed: null }, '확인 수를 불러오지 못했습니다'],
    [{ caught: 97, additionalZeroMissDefectsNeeded: 0, missRateUpper95: 0.0499 }, '양품 1묶음'],
  ] as const) {
    await page.route('**/api/v2' + path, async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      Object.assign(data.validationPolicy.reentryEvidence, change);
      await route.fulfill({ response, json: data });
    });
    await page.goto(overview);
    await expect(status).toContainText(message);
    await expect(status).toContainText('보류');
    await expect(status).not.toContainText(/불량 (97|200)묶음을 더/);
    await page.unroute('**/api/v2' + path);
  }
});
