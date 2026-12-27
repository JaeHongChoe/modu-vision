import { expect, test } from '@playwright/test';
import { join } from 'node:path';
import { fixture } from './site-helpers';

for (const [width, height] of [
  [1366, 768],
  [1920, 1080],
] as const) {
  test(`저장한 평가 하나로 모델 목록과 지정 창, 담당자와 조회자의 결과를 설명한다 (${width})`, async ({
    page,
    request,
  }) => {
    const ids = JSON.parse(await fixture('model_use_fixture')) as Record<string, string>;
    await page.setViewportSize({ width, height });
    for (const [code, id] of Object.entries(ids)) {
      const capture = async (name: string) => {
        if (process.env.MV_CAPTURE_DIR)
          await page.screenshot({
            path: join(process.env.MV_CAPTURE_DIR, `${width}-${code}-${name}.png`),
          });
      };
      const project = `/api/v2/projects/${id}`;
      const model = project + '/models/job_browser_saved_evaluation';
      await expect(await request.get(model + '/results')).toBeOK();
      const forecast = await request.get(model + '/routing-forecast');
      await expect(forecast).toBeOK();
      const use = (await forecast.json()).modelUse;
      expect(use?.code).toBe(code);
      const line = page.locator(`[data-model-use="${code}"]`);
      await page.goto(`/p/${id}/operate/model`);
      const table = page.getByRole('table', { name: '완료한 모델' });
      await expect(table).toContainText(use.sentence);
      await table.scrollIntoViewIfNeeded();
      await capture('list');
      await table.getByRole('button', { name: '운영 모델로 지정…' }).click();
      const dialog = page.getByRole('alertdialog');
      await expect(dialog.locator('.dd-verdict')).toHaveAttribute('data-model-use', code);
      if (code === 'too_few') {
        await expect(dialog).not.toContainText('평가에서 놓친 불량이 없습니다');
        await expect(dialog.getByTestId('designation-daily')).toContainText('95% 범위');
        await expect(dialog.getByTestId('designation-daily')).not.toContainText('약 500장');
      }
      if (code === 'not_usable')
        await expect(dialog.getByTestId('designation-daily')).toContainText(
          '양품을 가리지 못합니다',
        );
      await capture('dialog');
      await page.goto(`/p/${id}/result`);
      const strip = page.getByTestId('decision-strip');
      await expect(strip.locator('[data-verdict]')).toHaveAttribute('data-model-use', code);
      if (code !== 'usable') await expect(strip).toContainText(use.sentence);
      if (code === 'usable') {
        await expect(strip).toContainText('28.4%');
        await expect(page.locator('.score .num')).toContainText('28.4%');
        await page.evaluate(() => window.scrollTo(0, 0));
        await capture('score');
      }
      if (code === 'too_few') {
        await expect(strip).toContainText('95% 범위');
        await expect(strip).not.toContainText('약 500장');
        await expect(page.getByTestId('pass-progress-line')).not.toContainText('약 500장');
      }
      if (code === 'not_usable') await expect(strip).toContainText('양품을 가리지 못합니다');
      if (code === 'not_usable') {
        await expect(page.getByText(/사진을 모두 잘못 분류했습니다/)).toHaveCount(1);
        await expect(page.getByRole('button', { name: '이름표 바꾸기' })).toHaveCount(0);
        await expect(page.locator('.usebar')).toContainText('고급 학습으로 다시 학습');
      }
      if (code === 'too_few')
        await expect(page.getByRole('button', { name: '이름표 바꾸기' })).toHaveCount(1);
      await strip.evaluate((el) => el.scrollIntoView({ block: 'center' }));
      await capture('result');
      await expect(
        await request.put(model + '/active', { data: { reason: '저장한 평가 확인' } }),
      ).toBeOK();
      await page.reload();
      const bar = page.locator('.usebar');
      await expect(bar).toContainText('현재 운영 모델입니다.');
      await expect(strip).not.toContainText('지정하려면 사유');
      const primary = bar.locator('button.primary:visible');
      await expect(primary).toHaveText(
        code === 'not_usable'
          ? '고급 학습으로 다시 학습'
          : code === 'misses'
            ? '사진 추가 후 다시 학습'
            : '폴더 검사 시작',
      );
      if (code === 'misses')
        await expect(bar.getByRole('button', { name: '폴더 검사 시작' })).toBeVisible();
      await bar.scrollIntoViewIfNeeded();
      await capture('active');
      await page.route('**' + project, async (route) => {
        const response = await route.fetch();
        const data = await response.json();
        data.access = {
          role: 'viewer',
          actions: ['read'],
          canDesignate: false,
          canSetTeamDefault: false,
          teamDefaultRole: 'viewer',
        };
        await route.fulfill({ response, json: data });
      });
      await page.reload();
      await expect(line).toContainText(use.sentence);
      await expect(strip).toHaveCount(0);
      await capture('viewer');
    }
  });
}

test('적은 사진으로 학습을 시작하기 전에 장수를 밝힌다', async ({ page }) => {
  const { api, upload } = await import('./site-helpers');
  const { partImage } = await import('./images');
  const name = '학습 사진 수 ' + Date.now().toString(36);
  const { id } = await api<{ id: string }>('/projects', {
    name,
    task: 'classification',
    normalLabel: '양품',
  });
  await upload(
    id,
    Array.from({ length: 10 }, (_, i) => ({
      name: i + '.png',
      path: (i < 5 ? '양품' : '불량') + '/' + i + '.png',
      buffer: partImage(100 + i, i >= 5),
    })),
  );
  await page.goto('/');
  const resume = page.getByRole('region', { name: '이어하기' });
  await expect(resume).toHaveAttribute('aria-busy', 'false');
  const search = resume.getByRole('searchbox', { name: '이름으로 찾기' });
  if (await search.count()) await search.fill(name);
  const row = resume.locator('.recent-row', { hasText: name });
  for (const [width, height] of [
    [1366, 768],
    [1920, 1080],
  ] as const) {
    await page.setViewportSize({ width, height });
    await expect(row).toContainText('사진이 10장뿐입니다');
    await row.scrollIntoViewIfNeeded();
    if (process.env.MV_CAPTURE_DIR)
      await page.screenshot({ path: join(process.env.MV_CAPTURE_DIR, `${width}-start.png`) });
  }
});
