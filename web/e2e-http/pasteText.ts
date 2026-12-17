import type { Locator } from '@playwright/test';

// 브라우저의 한 줄 변환과 글자 수 제한을 거쳐 입력하는 경우를 확인한다.
export async function pasteText(field: Locator, value: string) {
  const page = field.page();
  await page.context().grantPermissions(['clipboard-read', 'clipboard-write']);
  await field.focus();
  await field.press('Control+a');
  await page.evaluate((text) => navigator.clipboard.writeText(text), value);
  try {
    await field.press('Control+v');
  } finally {
    await page.evaluate(() => navigator.clipboard.writeText(''));
  }
}
