import type { Page } from '@playwright/test';

/** The folder inspection button of the result card (it may be the secondary button). */
export async function resultInspection(page: Page) {
  const action = page.locator('.usebar').getByRole('button', { name: '폴더 검사 시작' });
  await action.waitFor();
  return action;
}
