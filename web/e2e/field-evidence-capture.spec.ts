import { expect, test, type Page } from '@playwright/test';
import { mkdirSync } from 'node:fs';

/**
 * 현장 근거로 바뀐 화면을 1280·820 × 밝게·어둡게 찍는다 (가짜 어댑터 record=field-evidence의 합성 값만).
 * 찍을 때만 돈다: `MV_SHOTS=1 MV_SHOT_DIR=<저장소 밖 폴더> npx playwright test field-evidence-capture`
 * 가짜 어댑터의 상태는 한 번 연 화면 안에서만 이어지므로 보류 → 열림 → 다시 닫힘을 눌러서 따라가며 찍는다.
 */
test.skip(!process.env.MV_SHOTS, '캡처는 MV_SHOTS=1일 때만 찍는다');
test.setTimeout(300_000);

const dir = process.env.MV_SHOT_DIR ?? 'test-results/field-evidence-shots';
const h1 = (page: Page) => page.getByRole('heading', { level: 1 });
const evidence = (page: Page) => page.getByRole('region', { name: '자동 합격' });

async function inspectUploads(page: Page, n: number) {
  const [chooser] = await Promise.all([
    page.waitForEvent('filechooser'),
    page.getByRole('button', { name: '사진 선택' }).click(),
  ]);
  await chooser.setFiles(
    Array.from({ length: n }, (_, i) => ({
      name: `LOT7_${i + 1}.png`,
      mimeType: 'image/png',
      buffer: Buffer.from('x'.repeat(2400 + i)),
    })),
  );
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await expect(h1(page)).toHaveText('검사를 마쳤지만 확인할 사진이 남아 있습니다', {
    timeout: 15_000,
  });
}

async function decideAll(page: Page, choices: ('합격' | '불합격')[]) {
  const heading = page.locator('.review h2');
  for (const [i, c] of choices.entries()) {
    const before = await heading.innerText();
    await page.getByRole('button', { name: `${c}으로 확정`, exact: true }).click();
    if (i < choices.length - 1) await expect(heading).not.toHaveText(before);
    else await expect(page.locator('.decide-status')).toContainText(`확정함: ${c}`);
  }
}

for (const width of [1280, 820])
  for (const theme of ['light', 'dark'] as const)
    test(`현장 근거 캡처 ${width} ${theme}`, async ({ page }) => {
      mkdirSync(dir, { recursive: true });
      await page.setViewportSize({ width, height: width === 1280 ? 900 : 1000 });
      await page.emulateMedia({ colorScheme: theme });
      const shot = async (name: string) => {
        await page.evaluate(() => document.fonts?.ready);
        await page.waitForTimeout(150);
        await page.screenshot({ path: `${dir}/${name}-${width}-${theme}.png`, fullPage: true });
      };
      await page.goto('/p/recent-screw/result?fake=fast&record=field-evidence&role=manager');
      const box = evidence(page);
      await expect(box).toBeVisible();
      await shot('field-1-held');
      await box.getByRole('button', { name: /근거 보기/ }).click();
      await shot('field-2-held-details');

      await page.getByRole('button', { name: '폴더 검사 시작' }).click();
      await inspectUploads(page, 5);
      await page.getByRole('button', { name: '확인 시작' }).click();
      await expect(page.locator('.review h2')).toBeVisible();
      await shot('field-3-review-held');
      await decideAll(page, ['불합격', '합격', '합격', '합격', '합격']);
      await page.getByRole('button', { name: '목록으로' }).click();
      await page.locator('.held-note').first().getByRole('link', { name: '근거 보기' }).click();
      await expect(box.getByText('허용', { exact: true })).toBeVisible();
      await shot('field-4-open-details');

      await page.getByRole('button', { name: '폴더 검사 시작' }).click();
      await inspectUploads(page, 3);
      await shot('field-5-run-audit-list');
      await page.getByRole('button', { name: '확인 시작' }).click();
      await expect(page.locator('.audit-mark')).toBeVisible();
      await shot('field-6-review-audit');
      await decideAll(page, ['불합격']);
      await page.getByRole('button', { name: '목록으로' }).click();

      await page.getByRole('link', { name: '모두비전 오늘로' }).click();
      await expect(page.locator('.field-notice')).toBeVisible();
      await shot('field-7-today-notice');
      await page.locator('.field-notice').getByRole('link', { name: '근거 보기' }).click();
      await expect(box.locator('.evidence-closed')).toBeVisible();
      await shot('field-8-closed-details');

      await page.goto('/p/recent-screw/settings?fake=fast&role=manager');
      await expect(page.getByRole('spinbutton', { name: '표본 확인 비율 (%)' })).toBeVisible();
      await shot('field-9-settings-goodbad');
      await page.goto('/p/sample-anomaly/settings?fake=fast&role=manager');
      await expect(page.getByRole('radio', { name: /검증될 때까지 보류/ })).toBeVisible();
      await shot('field-10-settings-anomaly');
    });
