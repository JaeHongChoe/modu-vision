import { expect, test } from '@playwright/test';
import { api, fixture } from './site-helpers';

test('D24 다른 담당자가 바꾼 설정을 다시 읽으면 선택한 보류 시점도 갱신된다', async ({ page }) => {
  const { zero } = JSON.parse(await fixture('evaluation_fixture', 'binary')) as { zero: string };
  const path = '/projects/' + zero;
  await api(
    path + '/models/job_browser_saved_evaluation/active',
    { reason: '운영 평가 대조' },
    'PUT',
  );
  await page.clock.install();
  await page.goto('/p/' + zero + '/operate');
  const card = page.getByRole('region', { name: '변화 감지' });
  await card.getByText('자세히', { exact: true }).click();
  await expect(card.getByRole('radio', { name: /크게 달라졌을 때/ })).toBeChecked();
  await api(path + '/drift/watch/settings', { holdAt: 'off', revision: 0 }, 'PUT');
  const received = page.waitForResponse((r) => r.url().endsWith(path + '/drift/watch'));
  await page.clock.fastForward(31_000);
  const payload = await (await received).json();
  expect(payload.settings).toEqual({ holdAt: 'off', revision: 1 });
  await expect(card.getByRole('radio', { name: '보류하지 않고 알리기만' })).toBeChecked();
});
