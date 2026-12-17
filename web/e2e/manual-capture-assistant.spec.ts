import { expect, test } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import { join } from 'node:path';

/**
 * 사용 설명서(docs/manual)의 도우미 공급자 그림을 가짜 어댑터의 합성 값으로 다시 찍는다.
 * manual-capture.spec.ts와 같은 방법으로 찍힌다:
 *   npm run build && MV_SHOTS=1 MV_E2E_FAKE_PORT=<빈 포트> npx playwright test manual-capture -g 도우미
 * 그림은 MV_MANUAL_OUT(기본 ../docs/manual/images)에 쓴다. 주소와 모델 이름은 가짜 어댑터의 예시 값이다.
 */
test.skip(!process.env.MV_SHOTS, '캡처는 MV_SHOTS=1일 때만 찍는다');
test.setTimeout(90_000);
test.use({
  viewport: { width: 1280, height: 900 },
  colorScheme: process.env.MV_SHOT_THEME === 'dark' ? 'dark' : 'light',
});

const OUT = process.env.MV_MANUAL_OUT ?? '../docs/manual/images';
mkdirSync(OUT, { recursive: true });

test('도우미 공급자: 사내 설치 모델 설정', async ({ page }) => {
  await page.goto('/admin/assistant?fake=fast&assistant=idle&assistant-provider=local');
  await expect(page.getByRole('heading', { name: '도우미 설정', level: 1 })).toBeVisible();
  await page.getByRole('button', { name: '연결 시험', exact: true }).click();
  await expect(page.locator('.as-status')).toContainText('도구 호출을 지원합니다');
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.waitForTimeout(300);
  const top = await page.locator('.as-status').boundingBox();
  const bottom = await page.locator('.as-local').boundingBox();
  if (!top || !bottom) throw new Error('설정 화면을 찾지 못했습니다');
  const pad = 16;
  await page.screenshot({
    path: join(OUT, 'assistant-local.png'),
    fullPage: true,
    clip: {
      x: top.x - pad,
      y: top.y - pad,
      width: top.width + pad * 2,
      height: bottom.y + bottom.height - top.y + pad * 2,
    },
  });
});
