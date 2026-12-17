import { expect, type Page } from '@playwright/test';

/** 확인 전 도움말을 읽고 원래 창의 안전한 단추로 돌아온다. */
export async function dialogHelp(page: Page, keep: string, anchor: string) {
  const dialog = page.getByRole('alertdialog');
  const cancel = dialog.getByRole('button', { name: keep, exact: true });
  await expect(cancel).toBeFocused();
  const prompt = await dialog.innerText();
  const opening = page.context().waitForEvent('page');
  await page.keyboard.press('F1');
  const doc = await opening;
  const title = doc.locator('article.help-doc [id="' + anchor + '"]');
  await expect(title).toBeFocused();
  await expect(title).toBeInViewport({ ratio: 1 });
  await doc.close();
  await expect(cancel).toBeFocused();
  expect(await dialog.innerText()).toBe(prompt);
}
