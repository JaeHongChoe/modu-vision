import { expect, test } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import { join } from 'node:path';

/**
 * 사용 설명서의 남은 시간·처리 속도 그림(r3-progress)을 가짜 어댑터로 다시 찍는다. 찍을 때만 돈다:
 *   npm run build && MV_SHOTS=1 MV_E2E_FAKE_PORT=<빈 포트> npx playwright test manual-capture-progress
 * 그림은 MV_MANUAL_OUT(기본 ../docs/manual/images)에 쓴다.
 */
test.skip(!process.env.MV_SHOTS, '캡처는 MV_SHOTS=1일 때만 찍는다');
test.setTimeout(90_000);
test.use({ viewport: { width: 1366, height: 900 }, colorScheme: 'light' });

const OUT = process.env.MV_MANUAL_OUT ?? '../docs/manual/images';
mkdirSync(OUT, { recursive: true });

test('자동 학습의 전체 경과 시간과 남은 시간', async ({ page }) => {
  await page.goto('/p/recent-screw/train?fake=');
  await page.getByRole('button', { name: '다시 학습', exact: true }).click();
  const time = page.getByTestId('training-time');
  await expect(time).toContainText('지금까지의 진행 속도 기준', { timeout: 30_000 });
  await expect(page.getByTestId('candidate-time')).toContainText(/남음/);
  // 남은 시간은 모델 학습 단계의 값이다
  await expect(page.locator('section.s3')).toContainText('회차 진행 중', { timeout: 30_000 });
  await page
    .locator('section.s3 .card')
    .first()
    .screenshot({ path: join(OUT, 'train-time-left.png') });
});

test('폴더 검사의 처리 속도와 남은 시간', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/inspect?fake=&record=auto-pass-open');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  const pace = page.getByTestId('inspection-pace');
  await expect(pace).toContainText(/분당 [\d.,]+장 · /);
  await pace.locator('..').screenshot({ path: join(OUT, 'inspection-pace.png') });
});
