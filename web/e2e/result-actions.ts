import type { Page } from '@playwright/test';

/** Open the preparation fold if the requested action is secondary on this result. */
export async function resultInspection(page: Page) {
  const prep = page.locator('.usebar');
  await prep.locator('.model-note > details > summary').waitFor();
  const action = prep.getByRole('button', { name: '폴더 검사 시작' });
  const fold = prep.locator('.model-note > details:not([open])');
  if ((await fold.count()) && !(await action.isVisible()))
    await fold.locator('summary').first().click();
  return action;
}
