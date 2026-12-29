import { expect, test } from '@playwright/test';
import { join } from 'node:path';
import { fixture } from './site-helpers';

test('최근 학습 뒤에 추가한 사진 수와 다시 학습이 먼저 나온다', async ({ page }) => {
  const { pid } = JSON.parse(await fixture('named_result_fixture', '--changed'));
  await page.goto('/p/' + pid + '/train');
  await expect(page.locator('#retrain-plan')).toContainText('새로 추가한 사진 1장');
  await expect(page.locator('.train-acts button.primary')).toHaveText('다시 학습');
  await expect(page.getByTestId('unseen')).toContainText('두 모델이 학습하지 않은 사진 11장');
});

for (const [width, height] of [
  [1366, 768],
  [1920, 1080],
] as const) {
  test(`다른 사람이 운영 모델을 바꿔도 열어 둔 평가와 사진은 그대로다 (${width})`, async ({
    page,
    request,
  }) => {
    const { pid, active, latest, photo } = JSON.parse(await fixture('named_result_fixture'));
    await page.setViewportSize({ width, height });
    const project = '/api/v2/projects/' + pid;
    const path = '/p/' + pid;
    const capture = async (name: string) => {
      if (process.env.MV_CAPTURE_DIR)
        await page.screenshot({
          path: join(process.env.MV_CAPTURE_DIR, width + '-' + name + '.png'),
        });
    };
    await page.goto(path + '/train');
    const open = page.getByRole('button', { name: '새 모델 결과 보기' });
    await expect(open).toBeVisible();
    await capture('train');
    await open.click();
    const line = page.locator('.result-model-line');
    const wrong = page.locator('.wrong [data-photo="' + photo + '"]');
    const strip = page.getByTestId('decision-strip');
    await expect(page).toHaveURL(path + '/result/model/' + latest);
    await expect(line).toContainText('운영 모델이 아닙니다');
    await expect(line).toContainText('학습 강도 꼼꼼하게');
    await expect(strip.locator('[data-model-use]')).toHaveAttribute('data-model-use', 'misses');
    await expect(wrong).toBeVisible();
    await expect(page.locator('.usebar, .tester')).toHaveCount(0);
    await expect(page.getByRole('link', { name: '운영 준비로 이동' })).toHaveCount(0);
    await expect(strip).not.toContainText('현재 운영 모델');
    await expect(page.locator('.result-context')).toContainText('사진을 256×256');
    const sizes = await strip
      .locator('.decision-classification strong')
      .evaluateAll((nodes) => nodes.map((node) => parseFloat(getComputedStyle(node).fontSize)));
    expect(sizes[0]).toBeGreaterThan(sizes[1]!);
    await expect(page.locator('.cm caption')).toHaveText(/행: 정답, 열: 모델 판정.*칸을 누르면/);
    expect(await page.locator('.cm caption').innerText()).toContain('판정\n칸을');
    await capture('named');
    await wrong.click();
    await expect(page.getByRole('dialog')).toBeVisible();
    await page.keyboard.press('Escape');
    expect((await (await request.get(project)).json()).activeModelId).toBe(active);
    await page.goBack();
    await expect(open).toBeVisible();
    await open.click();
    await line.getByRole('link', { name: '운영 모델 결과 보기' }).click();
    await expect(strip.locator('[data-model-use]')).toHaveAttribute('data-model-use', 'usable');
    await expect(wrong).toHaveCount(0);
    await page.goBack();
    await expect(wrong).toBeVisible();
    const designate = line.getByRole('button', { name: '운영 모델로 지정…' });
    await designate.click();
    await expect(page.locator('.designation-dialog .dd-verdict')).toHaveAttribute(
      'data-model-use',
      'misses',
    );
    await expect(page.locator('.designation-dialog')).toContainText('사진을 256×256');
    await capture('designation');
    await page.keyboard.press('Escape');
    await expect(
      await request.put(project + '/models/' + latest + '/active', {
        data: { reason: '시험 평가 확인' },
      }),
    ).toBeOK();
    await expect(line).toContainText('운영 중', { timeout: 35000 });
    await expect(wrong).toBeVisible();
    await expect(designate).toHaveCount(0);
    await expect(strip.locator('[data-model-use]')).toHaveAttribute('data-model-use', 'misses');
    await line.getByRole('link', { name: '모델 목록' }).click();
    const storedLink = page.getByRole('link', { name: /결과 보기$/ }).first();
    await expect(storedLink).toHaveAttribute('href', path + '/result/model/' + active);
    await page.locator('tr.in-use').getByRole('button', { name: '평가·설정 보기' }).click();
    await expect(page.locator('.recorded')).toContainText('사진을 256×256');
    await expect(page.locator('.recorded')).toContainText('학습 강도 꼼꼼하게');
    await storedLink.scrollIntoViewIfNeeded();
    await capture('models');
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
    await page.goto(path + '/result/model/' + active);
    await expect(line).toContainText('운영 모델이 아닙니다');
    await expect(strip.locator('[data-model-use]')).toHaveAttribute('data-model-use', 'usable');
    await expect(designate).toHaveCount(0);
    await expect(wrong).toHaveCount(0);
    await capture('viewer');
    await page.route('**/models/' + active + '/results*', (route) =>
      route.fulfill({
        json: { modelId: active, deletedAt: '2026-12-01T00:00:00Z', total: 11, correct: 11 },
      }),
    );
    await page.reload();
    await expect(page.locator('.screen')).toContainText(/삭제|지웠/);
    await expect(strip).toHaveCount(0);
    await expect(page.locator('.screen')).toContainText('11장');
    await capture('deleted');
    const endpoint = '**/models/' + active + '/results*';
    await page.route(endpoint, (route) =>
      route.fulfill({
        json: { modelId: active, split: 'test', total: 0, correct: 0, mistakes: [] },
      }),
    );
    await page.reload();
    await expect(page.getByRole('heading', { name: '평가할 사진이 없습니다' })).toBeVisible();
    await expect(strip).toHaveCount(0);
    await capture('empty');
    await page.route(endpoint, (route) =>
      route.fulfill({ status: 409, json: { code: 'model_stale' } }),
    );
    await page.reload();
    await expect(page.getByText(/학습 후 사진이 바뀌어 결과를 다시 계산/)).toBeVisible();
    await expect(strip).toHaveCount(0);
    await capture('stale');
    await page.route(endpoint, (route) =>
      route.fulfill({
        status: 409,
        json: { code: 'model_not_ready', details: { filesUnreadable: true } },
      }),
    );
    await page.reload();
    await expect(page.getByText(/모델 파일을 읽을 수 없습니다/)).toBeVisible();
    await expect(strip).toHaveCount(0);
    await capture('unreadable');
  });
}
