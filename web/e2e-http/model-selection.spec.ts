import { expect, test } from '@playwright/test';
import { api, trainFast, upload } from './site-helpers';
import { partImage } from './images';

test('비교에 넣은 모델을 삭제하면 남은 두 모델만으로 바로 비교할 수 있다', async ({ page }) => {
  test.setTimeout(900_000);
  const { id } = await api<{ id: string }>('/projects', {
    name: '비교할 모델 선택',
    task: 'classification',
    variant: 'goodbad',
  });
  await upload(
    id,
    Array.from({ length: 32 }, (_, i) => ({
      name: `${i}.png`,
      path: (i % 2 ? '양품' : '불량') + '/' + i + '.png',
      buffer: partImage(i + 3200, i % 2 === 0),
    })),
  );
  const oldest = await trainFast(id);
  await trainFast(id);
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto(`/p/${id}/operate/model`);
  const table = page.getByRole('table', { name: '완료한 모델' });
  const picks = table.getByRole('checkbox', { name: /비교에 넣기/ });
  const compare = page.getByRole('button', { name: '선택한 모델 비교' });
  await expect(picks).toHaveCount(2);
  for (const pick of await picks.all()) await pick.check();
  // 동료의 학습이 끝나도 목록을 떠나거나 선택을 다시 할 필요가 없습니다.
  const latest = await trainFast(id);
  await expect(picks).toHaveCount(3, { timeout: 35_000 });
  const fresh = table.getByRole('row').filter({ hasText: latest.replace(/^job_/, '').slice(0, 6) });
  await expect(fresh).toContainText('최근 학습');
  await expect(fresh.getByRole('checkbox')).not.toBeChecked();
  await expect(table.getByRole('checkbox', { checked: true })).toHaveCount(2);
  for (const pick of await picks.all()) await pick.check();
  await expect(compare).toBeEnabled();
  await expect(page.locator('.model-pickbar')).toContainText('모델 3개 선택');
  await page.keyboard.press('Control+Home');
  await expect(compare).toBeInViewport({ ratio: 1 });
  await table.getByRole('button', { name: '기록된 설정 보기' }).last().click();
  await page.getByRole('button', { name: '모델 삭제', exact: true }).click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog).toContainText('번호 ' + oldest.replace(/^job_/, '').slice(0, 6));
  await dialog.getByRole('button', { name: '삭제', exact: true }).click();
  await expect(picks).toHaveCount(2);
  await expect(page.locator('.model-pickbar')).toContainText('모델 2개 선택');
  await expect(table.getByRole('checkbox', { checked: true })).toHaveCount(2);
  await expect(page.getByText('비교할 수 없게 된 모델 1개를 선택에서 제외했습니다.')).toBeVisible();
  await expect(compare).toBeEnabled();
  for (const pick of await picks.all()) await pick.uncheck();
  await expect(compare).toBeDisabled();
  for (const pick of await picks.all()) await pick.check();
  await expect(compare).toBeEnabled();
  const request = page.waitForRequest(
    (r) => r.url().endsWith('/models/compare') && r.method() === 'POST',
  );
  await compare.click();
  const selected = (await request).postDataJSON().models as string[];
  expect(selected).toHaveLength(2);
  expect(selected).not.toContain(oldest);
  await expect(page.getByRole('table', { name: '모델별 비교' }).locator('tbody tr')).toHaveCount(2);

  // 도우미의 비교 기록에서 돌아오면 같은 두 모델의 선택만 복구합니다.
  const repeated: string[] = [];
  page.on('request', (r) => {
    if (r.url().endsWith('/models/compare') && r.method() === 'POST') repeated.push(r.url());
  });
  await page.goto(`/p/${id}/operate/model?compare=${selected.join(',')}`);
  await expect(table.getByRole('checkbox', { checked: true })).toHaveCount(2);
  await expect(compare).toBeEnabled();
  await table.getByRole('button', { name: '기록된 설정 보기' }).first().click();
  const note = page.locator('.recorded form').getByLabel('메모', { exact: true });
  await note.fill('비교 중 검토 사항');
  await picks.first().uncheck();
  await expect(compare).toBeDisabled();
  await expect(note).toHaveValue('비교 중 검토 사항');
  expect(repeated).toEqual([]);
});
