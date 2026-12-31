import { expect, test, type Page } from '@playwright/test';
import { join } from 'node:path';
import type { RoutingForecast } from '../src/api/generated';
import { fixture } from './site-helpers';

// 진짜 백엔드의 "사람이 확인할 양": 저장한 평가를 검사와 같은 판정 규칙으로 나눈 서버 숫자가 결과 확인 화면에 그대로 나온다.
// 모델과 사진은 판정 기준 미리 보기와 같은 시드(evaluation_charts_fixture)를 쓴다. 검사 기록이 없으므로 하루 1,000장 예시다.

const model = 'job_browser_saved_evaluation';
const box = (page: Page) => page.getByTestId('routing-forecast');

const seed = async (...args: string[]) =>
  JSON.parse(await fixture('evaluation_charts_fixture', ...args)) as {
    classification: string;
    detection: string;
  };

for (const split of ['test', 'val'] as const) {
  test(`분류(${split}): 결과 확인의 자동 합격 카드가 서버가 계산한 하루 재검 양을 보인다`, async ({
    page,
    request,
  }) => {
    const errors: string[] = [];
    page.on('pageerror', (e) => errors.push(e.message));
    const id = (await seed(...(split === 'test' ? ['--test'] : []))).classification;
    const response = await request.get(`/api/v2/projects/${id}/models/${model}/routing-forecast`);
    await expect(response).toBeOK();
    const f = (await response.json()) as RoutingForecast;
    expect(f.held).toBe(true);
    expect(f.stored).toMatchObject({ met: false, split, defects: 8 });
    // 저장한 평가가 없으면 하루 예상량을 표시하지 않습니다.
    if (f.evaluation) {
      expect(f.evaluation.passed).toBe(0);
      expect(f.evaluation.photos).toBe(
        f.evaluation.passed + f.evaluation.rejected + f.evaluation.review,
      );
    }

    for (const [width, theme] of [
      [1366, 'light'],
      [1920, 'dark'],
    ] as const) {
      await page.setViewportSize({ width, height: 1000 });
      await page.emulateMedia({ colorScheme: theme });
      await page.goto(`/p/${id}/result`);
      // 하루 양과 남은 근거, 방법은 근거 보기 안에 있다
      const card = page.getByRole('region', { name: '자동 합격' });
      await expect(card).toBeVisible();
      await card.getByRole('button', { name: /근거 보기/ }).click();
      await expect(box(page)).toBeVisible();
      if (f.daily)
        await expect(box(page)).toContainText(
          `하루 1,000장을 검사할 때 약 ${f.daily.toPerson.toLocaleString('ko-KR')}장을 사람이 확인합니다`,
        );
      else await expect(box(page)).not.toContainText('사람이 확인합니다');
      // 자동 합격을 열지 않는 서버는 더 필요한 수와 가장 빠른 방법을 보내지 않으므로 조건 표도 제목도 없다
      await expect(card).toContainText(
        '이번 버전은 자동 합격을 열지 않습니다. 합격 후보는 사람이 확인합니다.',
      );
      await expect(page.locator('[data-condition]')).toHaveCount(0);
      await expect(card.getByRole('heading', { name: /남은 근거|가장 빠른 방법/ })).toHaveCount(0);
      if (split === 'val') {
        expect(f.stored!.certification?.reason).toBe('validation_only');
        // 보류의 까닭은 자동 합격 카드가 한 번 말한다. 더 모을 사진 수를 적은 띠는 따로 없다.
        await expect(page.getByTestId('stored-evidence-notice')).toHaveCount(0);
      }
      if (process.env.MV_CAPTURE_DIR)
        await card.screenshot({
          path: join(process.env.MV_CAPTURE_DIR, `http-routing-${split}-${theme}-${width}.png`),
        });
    }
    expect(errors).toEqual([]);
  });
}

test('과거 결정 기록을 정리하는 동안 예시를 보이지 않고 다시 시도한 뒤에만 예상량을 보인다', async ({
  page,
}) => {
  const id = (await seed()).classification;
  const url = `**/projects/${id}/models/${model}/routing-forecast`;
  await page.route(url, (route) =>
    route.fulfill({
      status: 503,
      json: { code: 'records_preparing', message: '이전 결정 기록을 정리하는 중입니다.' },
    }),
  );
  await page.goto(`/p/${id}/result`);
  const card = page.getByRole('region', { name: '자동 합격' });
  await expect(card).toContainText('이전 결정 기록을 정리하는 중입니다.');
  await expect(card).not.toContainText(/1,000장|검사량 예시/);
  await page.unroute(url);
  await card.getByRole('button', { name: '다시 시도' }).click();
  await expect(card).not.toContainText('정리하는 중입니다');
  await card.getByRole('button', { name: /근거 보기/ }).click();
  await expect(card).toContainText(
    '최근 14일간 집계할 운영 검사 기록이 없어 하루 1,000장을 예로 들었습니다.',
  );
});
