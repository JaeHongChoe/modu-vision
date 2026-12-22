import type { Locator, Page } from '@playwright/test';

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

/**
 * 오판정 사진의 '이름표 바꾸기'. 놓친 불량을 양품으로 바꾸는 경우에는 사유를 적어 확인하는 창이 뜬다
 * (src/screens/result/RelabelGoodDialog.tsx): 그 창이 뜨면 사유를 적어 확인한다.
 */
export async function relabelWrong(
  page: Page,
  button: Locator,
  reason = '시험: 이름표가 잘못 붙은 사진',
) {
  await button.click();
  const dialog = page.getByRole('alertdialog');
  try {
    await dialog.waitFor({ timeout: 1000 });
  } catch {
    return false;
  }
  await dialog.getByLabel('바꾸는 사유').fill(reason);
  await dialog.getByRole('button', { name: /변경$/ }).click();
  await dialog.waitFor({ state: 'detached' });
  return true;
}
