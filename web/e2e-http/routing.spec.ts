import { expect, test, type Page } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { join, resolve } from 'node:path';
import type { RoutingForecast } from '../src/api/generated';

// 진짜 백엔드의 "사람이 확인할 양": 저장한 평가를 검사와 같은 판정 규칙으로 나눈 서버 숫자가 결과 확인 화면에 그대로 나온다.
// 모델과 사진은 판정 기준 미리 보기와 같은 시드(evaluation_charts_fixture)를 쓴다. 검사 기록이 없으므로 하루 1,000장 예시다.

const model = 'job_browser_saved_evaluation';
const box = (page: Page) => page.getByTestId('routing-forecast');

const seed = () =>
  JSON.parse(
    execFileSync(
      (process.env.MV_E2E_PYTHON ?? process.env.VISION_AI_PYTHON)!,
      ['-m', 'web.e2e-http.evaluation_charts_fixture', join(process.env.MV_E2E_TMP!, 'projects')],
      { cwd: resolve('..'), encoding: 'utf8' },
    ),
  ) as { classification: string; detection: string };

test('분류: 결과 확인의 자동 합격 카드가 서버가 계산한 하루 재검 양과 남은 근거를 보인다', async ({
  page,
  request,
}) => {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const id = seed().classification;
  const response = await request.get(`/api/v2/projects/${id}/models/${model}/routing-forecast`);
  await expect(response).toBeOK();
  const f = (await response.json()) as RoutingForecast;
  expect(f.held).toBe(true);
  expect(f.stored?.met).toBe(false);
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
    // 접힌 카드는 하루 양 한 줄(알 때만)이고, 남은 근거와 방법은 근거 보기 안에 있다
    const card = page.getByRole('region', { name: '자동 합격' });
    await expect(card).toBeVisible();
    await card.getByRole('button', { name: /근거 보기/ }).click();
    await expect(box(page)).toBeVisible();
    if (f.daily)
      await expect(box(page)).toContainText(
        `하루 1,000장을 검사할 때 약 ${f.daily.toPerson.toLocaleString('ko-KR')}장을 사람이 확인합니다`,
      );
    else await expect(box(page)).not.toContainText('사람이 확인합니다');
    if (f.stored!.defects === 0) {
      await expect(box(page)).toContainText(
        `자동 합격 기준에 쓸 수 있는 저장 평가가 없습니다. 불량 사진 ${f.stored!.minimum}장 이상에서 놓친 불량이 없어야 합니다.`,
      );
      await expect(box(page)).not.toContainText('놓친 불량 0장');
    } else
      await expect(box(page)).toContainText(
        `비교한 불량 사진 ${f.stored!.defects}장 / 필요 ${f.stored!.minimum}장 · 놓친 불량 ${f.stored!.missed}장`,
      );
    await expect(box(page).getByRole('heading', { name: '가장 빠른 방법' })).toBeVisible();
    if (process.env.MV_CAPTURE_DIR)
      await card.screenshot({
        path: join(process.env.MV_CAPTURE_DIR, `http-routing-${theme}-${width}.png`),
      });
  }
  expect(errors).toEqual([]);
});

test('과거 결정 기록을 정리하는 동안 예시를 보이지 않고 다시 시도한 뒤에만 예상량을 보인다', async ({
  page,
}) => {
  const id = seed().classification;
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
  await expect(card).toContainText('검사량 예시');
  await expect(card).not.toContainText('정리하는 중입니다');
  await card.getByRole('button', { name: /근거 보기/ }).click();
  await expect(card).toContainText(
    '최근 14일간 집계할 운영 검사 기록이 없어 하루 1,000장을 예로 들었습니다.',
  );
});
