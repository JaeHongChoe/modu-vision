import { expect, test, type Page } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import { join } from 'node:path';

/**
 * 사용 설명서 「품질 담당자 → 검사 영역」의 그림을 가짜 어댑터의 예제 검출 프로젝트(운영 모델 있음)로 다시 찍는다. 찍을 때만 돈다:
 *   npm run build && MV_SHOTS=1 MV_E2E_FAKE_PORT=<빈 포트> npx playwright test manual-capture-region
 * 그림은 MV_MANUAL_OUT(기본 ../docs/manual/images)에 쓴다.
 */
test.skip(!process.env.MV_SHOTS, '캡처는 MV_SHOTS=1일 때만 찍는다');
test.setTimeout(90_000);
test.use({
  viewport: { width: 1280, height: 900 },
  colorScheme: process.env.MV_SHOT_THEME === 'dark' ? 'dark' : 'light',
});

const OUT = process.env.MV_MANUAL_OUT ?? '../docs/manual/images';
mkdirSync(OUT, { recursive: true });

async function drag(page: Page, from: [number, number], to: [number, number]) {
  await page.getByTestId('region-stage').scrollIntoViewIfNeeded();
  const box = await page.getByTestId('region-stage').boundingBox();
  if (!box) throw new Error('no stage');
  const at = ([x, y]: [number, number]) => [box.x + x * box.width, box.y + y * box.height] as const;
  await page.mouse.move(...at(from));
  await page.mouse.down();
  await page.mouse.move(...at(to), { steps: 6 });
  await page.mouse.up();
}

test('검사 영역: 검사 영역, 재검 제외 영역, 가린 제외 영역과 가린 곳이 있다는 안내', async ({
  page,
}) => {
  await page.goto('/p/sample-detection/settings/region?fake=fast&record=dense-moderate');
  await expect(page.getByRole('heading', { level: 1, name: '검사 영역' })).toBeVisible();
  await page.getByRole('button', { name: '검사 영역 □' }).click();
  await drag(page, [0.08, 0.1], [0.92, 0.9]);
  await page.getByRole('button', { name: '제외 영역 □' }).click();
  await drag(page, [0.7, 0.14], [0.88, 0.3]);
  const ex = page.locator('.rg-ex');
  await ex.getByLabel('이름').fill('고정 지그');
  await ex.getByRole('radio', { name: /가리고 검사하지 않음/ }).check();
  await ex.getByLabel('가리는 사유').fill('제품이 놓이지 않는 자리입니다.');
  await page.getByRole('button', { name: '제외 영역 □' }).click();
  await drag(page, [0.12, 0.7], [0.3, 0.86]);
  await ex.nth(1).getByLabel('이름').fill('날짜 인쇄');
  await page.getByLabel('변경 메모 (선택)').fill('지그 교체');
  await page.getByRole('button', { name: '검사 영역 저장' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '가린 채로 저장' }).click();
  await expect(page.getByText('가린 곳의 불량은 모델이 볼 수 없습니다.')).toBeVisible();
  await page.waitForTimeout(3600);
  // 옆 칸은 안에서 스크롤한다. 안내부터 두 제외 영역까지 잘리지 않도록 넘치는 만큼 창을 높인다.
  const options = page.locator('.rg-options');
  for (let i = 0; i < 4; i++) {
    const over = await options.evaluate((e) => e.scrollHeight - e.clientHeight);
    if (over <= 0) break;
    const { width, height } = page.viewportSize()!;
    await page.setViewportSize({ width, height: height + over });
    await page.waitForTimeout(500);
  }
  await options.evaluate((e) => e.scrollTo(0, 0));
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: join(OUT, 'region.png') });
  await page.setViewportSize({ width: 1040, height: 1000 });
  await page.waitForTimeout(800);
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.screenshot({ path: join(OUT, 'region-narrow.png'), fullPage: true });
});
