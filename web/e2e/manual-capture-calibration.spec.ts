import { expect, test } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import { join } from 'node:path';

/**
 * 사용 설명서 auto-pass.md의 "첫날 기준 맞춤" 그림을 가짜 어댑터의 합성 값으로 다시 찍는다. 찍을 때만 돈다:
 *   npm run build && MV_SHOTS=1 MV_E2E_FAKE_PORT=<빈 포트> npx playwright test manual-capture
 * 그림은 MV_MANUAL_OUT(기본 ../docs/manual/images)에 쓴다.
 */
test.skip(!process.env.MV_SHOTS, '캡처는 MV_SHOTS=1일 때만 찍는다');
test.use({ viewport: { width: 1280, height: 900 }, colorScheme: 'light' });

const OUT = process.env.MV_MANUAL_OUT ?? '../docs/manual/images';
mkdirSync(OUT, { recursive: true });

test('첫날 기준 맞춤', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/model/calibration?fake=fast');
  await expect(page.getByRole('heading', { name: '첫날 기준 맞춤', level: 1 })).toBeVisible();
  const compare = page.getByTestId('calibration-compare');
  await expect(compare).toBeVisible();
  await page.waitForTimeout(400);
  // 머리글을 포함한 쪽 위부터: 확인한 사진 수, 기준, 같은 사진에서 바뀌는 것, 적용
  await page.evaluate(() => window.scrollTo(0, 0));
  const height = await page.evaluate(() => document.documentElement.scrollHeight);
  await page.screenshot({
    path: join(OUT, 'calibration.png'),
    fullPage: true,
    clip: { x: 0, y: 0, width: 1280, height: Math.min(height, 1300) },
  });
});
