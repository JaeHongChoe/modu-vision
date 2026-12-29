import { expect, test, type Locator, type Page } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { png } from './images';
import { api, untilWhileMoving, upload } from './site-helpers';

async function capture(page: Page, name: string, target: Locator) {
  const dir = process.env.MV_UNSEEN_CAPTURES;
  if (!dir) return;
  mkdirSync(dir, { recursive: true });
  for (const [width, height] of [
    [1366, 768],
    [1920, 1080],
  ] as const) {
    await page.setViewportSize({ width, height });
    await target.evaluate((node) => node.scrollIntoView({ block: 'center' }));
    await page.screenshot({ path: join(dir, name + '-' + width + '.png'), animations: 'disabled' });
  }
}

async function trained(base: string) {
  const job = await api<{ id: string }>(base + '/training', {
    speed: 'fast',
    confirmations: ['pretrained_required'],
  });
  const end = await untilWhileMoving(
    '학습',
    () =>
      api<{ state: string; stage: string; epoch: number; step: number; error?: string }>(
        base + '/jobs/' + job.id,
      ),
    (j) => ['done', 'failed', 'stopped'].includes(j.state),
    (j) => [j.state, j.stage, j.epoch, j.step].join('|'),
    600_000,
  );
  expect(end.state, end.error ?? JSON.stringify(end)).toBe('done');
  return job.id;
}

function examples(start: number, n: number, extra: boolean) {
  return Array.from({ length: n }, (_, i) => {
    const k = i + start;
    const defect = k % 2 === 1;
    const name = 'part-' + k + '.png';
    // The second batch has a new finish. On these parts a green surface with a blue stripe is defective.
    const red = extra ? !defect : defect;
    const buffer = png(64, (x, y) =>
      x + y * 64 === k % 4096
        ? [0, 0, 0]
        : extra && x >= 16 && x < 36
          ? [40, 70, 220]
          : red
            ? [195 + (k % 13), 50, 49]
            : [42, 185 + (k % 15), 50],
    );
    return { name, path: (defect ? '불량' : '양품') + '/' + name, buffer };
  });
}

test('사진을 더해 다시 학습한 후 운영 모델과 학습하지 않은 사진을 비교하고 다른 판정을 열어 지정합니다', async ({
  page,
}) => {
  test.setTimeout(1800000);
  const { id } = await api<{ id: string }>('/projects', {
    name: '새 마감 비교',
    task: 'classification',
    normalLabel: '양품',
  });
  const base = '/projects/' + id;
  await upload(id, examples(0, 96, false));
  const first = await trained(base);
  await api(base + '/models/' + first + '/active', { reason: '첫 모델 운영' }, 'PUT');
  await upload(id, examples(96, 128, true));
  const second = await trained(base);
  expect(second).not.toBe(first);
  await page.goto('/p/' + id + '/train');
  const start = page.getByRole('button', { name: /두 모델이 학습하지 않은 사진 .*으로 비교/ });
  await expect(start).toBeVisible();
  await capture(page, 'training', start);
  await start.click();
  const result = page.getByRole('region', { name: '학습하지 않은 사진 비교 결과' });
  await expect(result).toBeVisible({ timeout: 120000 });
  await expect(result.getByRole('columnheader')).toHaveCount(3);
  await expect(result).toContainText('놓친 불량');
  await expect(result).toContainText('과검출');
  await capture(page, 'results', result.getByRole('table'));
  await result
    .getByRole('button', { name: /크게 보기/ })
    .first()
    .click();
  await expect(page.getByRole('dialog')).toContainText('모델 번호');
  await page.keyboard.press('Escape');
  const table = page.getByRole('table', { name: '완료한 모델' });
  await table.getByRole('button', { name: '운영 모델로 지정…' }).click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog.getByTestId('unseen')).toContainText('놓친 불량');
  await capture(page, 'designation', dialog.getByTestId('unseen'));
  await dialog.getByLabel(/지정 사유/).fill('두 모델의 판정 차이를 확인했습니다.');
  await dialog.getByRole('button', { name: '운영 모델로 지정', exact: true }).click();
  await expect(dialog).toHaveCount(0);
  expect((await api<{ activeModelId: string }>(base)).activeModelId).toBe(second);

  // A separate display case: keep the actual result, add four failures outside both columns.
  await page.route('**/models/unseen?*', async (route) => {
    const response = await route.fetch();
    const data = await response.json();
    await route.fulfill({
      response,
      json: {
        ...data,
        excluded: { ...data.excluded, processing_failed: 4 },
        processingFailed: ['표면-1.png', '표면-2.png', '표면-3.png'],
      },
    });
  });
  await page.goto('/p/' + id + '/operate/model?compare=' + first + ',' + second);
  const panel = page.getByTestId('unseen');
  await expect(panel).toContainText('판정 실패 4장');
  await expect(panel).toContainText('표면-1.png, 표면-2.png, 표면-3.png 외 1장');
  await expect(result.getByRole('columnheader')).toHaveCount(3);
  await capture(page, 'processing', panel.getByText(/판정하지 못해/));
});
