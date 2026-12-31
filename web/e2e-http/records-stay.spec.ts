import { expect, test } from '@playwright/test';
import { api } from './site-helpers';

// R798: 열어 둔 이력은 뒤에서 다시 읽는 한 번이 실패해도 남아 있고, 닫은 사진의 초점은 연 단추로 돌아온다.
test('결정 기록: 뒤에서 다시 읽기가 실패해도 열린 이력, 입력하던 검색어, 읽어 둔 목록이 남는다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: `e2e 기록 유지 (${test.info().repeatEachIndex + 1})`,
    task: 'classification',
  });
  const run = 'a'.repeat(32);
  const record = {
    decisionId: `${run}-1`,
    time: new Date().toISOString(),
    project: id,
    source: 'run',
    name: '넓은.png',
    photoHash: null,
    modelId: 'model1',
    verdict: '합격',
    reasons: ['OK'],
    regions: [],
    overrideHistory: [{ revision: 1, decision: 'OK', reviewer: 'x', at: new Date().toISOString() }],
  };
  let failing = 0;
  await page.route(`**/api/v2/projects/${id}/decisions?*`, (route) =>
    failing
      ? route.fulfill({
          status: 503,
          json: { code: 'record_file_in_use', message: '잠시 사용 중' },
        })
      : route.fulfill({ json: { items: [record], nextCursor: null } }),
  );
  let days = 0;
  await page.route(`**/api/v2/projects/${id}/operation-day`, (route) => {
    if (!failing) return route.continue();
    days++;
    return route.fulfill({ status: failing, json: { code: `http-${failing}`, message: '실패' } });
  });
  await page.goto(`/p/${id}/operate/records`);
  const search = page.getByRole('searchbox', { name: '검색어' });
  await page
    .getByRole('button', { name: /^넓은\.png .*이력 보기$|^넓은\.png .*상세 보기$/ })
    .click();
  const history = page.getByRole('dialog', { name: '판정 이력' });
  const openPhoto = history.getByRole('button', { name: '검사 사진 보기' });
  await openPhoto.click();
  const viewer = page.getByRole('dialog', { name: '넓은.png' });
  await expect(viewer).toBeVisible();

  // 창으로 돌아오면 서버의 날짜를 다시 읽는다. 그 한 번이 실패한다.
  failing = 503;
  await page.evaluate(() => window.dispatchEvent(new Event('visibilitychange')));
  await expect.poll(() => days).toBeGreaterThan(0);
  await page.keyboard.press('Escape');
  await expect(viewer).toBeHidden();
  await expect(openPhoto).toBeFocused();
  await history.getByRole('button', { name: '판정 이력 닫기' }).click();
  await expect(history).toBeHidden();

  // 같은 쪽을 다시 읽다가 실패하면 까닭을 알리고, 읽어 둔 목록은 언제의 것인지 말하며 남긴다.
  await page.getByRole('button', { name: '조회', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText(
    '아래에는 마지막으로 읽은 결정 기록을 표시합니다.',
  );
  await expect(page.locator('table.decision-table tbody tr')).toHaveCount(1);
  await search.fill('입력하던 말');
  const before = days;
  await page.evaluate(() => window.dispatchEvent(new Event('visibilitychange')));
  await expect.poll(() => days).toBeGreaterThan(before);
  await expect(search).toHaveValue('입력하던 말');

  // 권한을 잃은 사람에게는 읽어 둔 기록도 보이지 않는다.
  failing = 403;
  await page.evaluate(() => window.dispatchEvent(new Event('visibilitychange')));
  await expect(page.getByRole('alert')).toContainText('이 프로젝트의 기록을 열 수 없습니다.');
  await expect(page.locator('table.decision-table')).toHaveCount(0);
});
