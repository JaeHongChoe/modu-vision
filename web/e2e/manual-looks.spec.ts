import { test } from '@playwright/test';

const PAGES = [
  '',
  'inspector',
  'inspector-details',
  'quality',
  'administrator',
  'line-connection',
] as const;

for (const width of [1366, 1920, 420])
  test(`설명서의 쪽을 ${width} 폭에서 찍는다`, async ({ page }) => {
    await page.setViewportSize({
      width,
      height: width === 420 ? 900 : width === 1366 ? 768 : 1080,
    });
    for (const slug of PAGES) {
      await page.goto('/help/' + slug);
      await page.locator('.help-doc h1').waitFor();
      await page.waitForTimeout(400);
      await page.screenshot({
        path: `out/${slug || 'readme'}-${width}.png`,
        fullPage: slug === 'inspector' || slug === '',
      });
    }
  });

test('설명서를 A4로 인쇄한다', async ({ page }) => {
  for (const slug of PAGES.slice(0, 3)) {
    await page.goto('/help/' + slug);
    await page.locator('.help-doc h1').waitFor();
    for (const image of await page.locator('.help-doc img').all())
      await image.scrollIntoViewIfNeeded();
    const pdf = await page.pdf({
      path: `out/${slug || 'readme'}.pdf`,
      format: 'A4',
      preferCSSPageSize: true,
      margin: { top: '10mm', bottom: '10mm', left: '10mm', right: '10mm' },
    });
    const sheets = pdf.toString('latin1').match(/\/Type\s*\/Page\b/g)?.length;
    console.log(`RESULT ${slug || 'readme'}: ${sheets} A4`);
  }
});
