import { expect, test } from '@playwright/test';
import { slowContinuation } from '../e2e/confirm';
import { api, fixture } from './site-helpers';

test('라인 재검에서 늦은 두 번째 클릭은 합격을 기록하지 않는다', async ({ page }) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '라인 재검 입력 확인',
    task: 'classification',
  });
  const [photo] = JSON.parse(await fixture('line_review_fixture', id, '1')) as [string];
  await page.goto(`/p/${id}/operate/inspect/line/${photo}`);
  const pass = page.getByRole('button', { name: '합격으로 확정', exact: true });
  const note = page.locator('.decide-armed');
  await pass.click();
  await expect(note).toContainText('한 번 더');
  await slowContinuation(pass);
  await expect(note).toContainText('한 번 더');
  const records = await api<{ items: { decisionId: string }[] }>(`/projects/${id}/decisions`);
  expect(records.items).toMatchObject([
    { decisionId: photo, verdict: '재검', overrideHistory: [] },
  ]);
  await pass.press('Space');
  await expect(page.locator('.decide-status')).toContainText('합격으로 확정했습니다.');
});
