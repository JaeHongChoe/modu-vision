import { expect, test } from '@playwright/test';
import { join } from 'node:path';
import { fixture } from './site-helpers';

test('최근 학습 뒤에 추가한 사진 수와 다시 학습이 먼저 나온다', async ({ page }) => {
  const { pid } = JSON.parse(await fixture('named_result_fixture', '--changed'));
  await page.goto('/p/' + pid + '/train');
  await expect(page.locator('.recap')).toContainText('새로 추가한 사진 1장');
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
    const line = page.locator('.result-title');
    const wrong = page.locator('.wrong [data-photo="' + photo + '"]');
    const strip = page.getByTestId('decision-strip');
    await expect(page).toHaveURL(path + '/result/model/' + latest);
    await expect(line).toContainText('운영 모델이 아닙니다');
    await expect(line).toContainText('학습 강도 꼼꼼하게');
    await expect(strip.locator('[data-model-use]')).toHaveAttribute('data-model-use', 'misses');
    await expect(wrong).toBeVisible();
    // 카드는 이 모델의 결론만 말한다. 운영 모델로 하는 일의 단추는 카드에 없고, 지정은 제목 줄에서 이 모델만 한다.
    await expect(page.locator('.tester')).toHaveCount(0);
    await expect(strip.getByRole('button')).toHaveCount(0);
    await expect(page.locator('.result-context')).toContainText('사진을 256×256');
    await page.locator('.result-figures > summary').click();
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
    // 목록에는 두 모델의 결과로 가는 연결이 각각 있다. 바꾸기 전의 운영 모델도 자기 결과로 간다.
    const storedLink = page.locator(`a.model-result-link[href="${path}/result/model/${active}"]`);
    await expect(storedLink).toHaveText(/결과 보기$/);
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

test('비교표는 보류한 합격 후보가 많아도 확신하지 못한 사진이 적은 모델을 앞에 둔다 (R739)', async ({
  page,
}) => {
  const { pid, more, less } = JSON.parse(await fixture('named_result_fixture', '--work'));
  await page.goto(`/p/${pid}/operate/model`);
  const picks = page
    .getByRole('table', { name: '완료한 모델' })
    .getByRole('checkbox', { name: /비교에 넣기/ });
  await expect(picks).toHaveCount(2);
  for (const pick of await picks.all()) await pick.check();
  const compared = page.waitForResponse((r) => r.url().endsWith('/models/compare'));
  await page.getByRole('button', { name: '선택한 모델 비교' }).click();
  const { models } = (await (await compared).json()) as {
    models: { modelId: string; review: number; modelReview: number; heldPasses: number }[];
  };
  const of = (id: string) => {
    const { review, modelReview, heldPasses } = models.find((m) => m.modelId === id)!;
    return { review, modelReview, heldPasses };
  };
  // 서버의 수가 이 경우다: 앞에 둘 모델의 `review`가 더 크다
  expect(of(more)).toEqual({ review: 6, modelReview: 3, heldPasses: 3 });
  expect(of(less)).toEqual({ review: 8, modelReview: 2, heldPasses: 6 });
  const rows = page.getByRole('table', { name: '모델별 비교' }).locator('tbody tr');
  await expect(rows).toHaveCount(2);
  await expect(rows.nth(0)).toContainText('8장');
  await expect(rows.nth(0)).toContainText('재검 2 + 보류한 합격 후보 6');
  await expect(rows.nth(0)).toContainText('동률 중 재검 최소');
  await expect(rows.nth(1)).toContainText('재검 3 + 보류한 합격 후보 3');
  await expect(rows.nth(1)).not.toContainText('동률 중');
  await expect(page.getByTestId('compare-conclusion')).toContainText(
    /모델이 확신하지 못한 사진은 ‘.+’에서 2장으로 가장 적습니다\(2장, 3장\)\./,
  );
});
