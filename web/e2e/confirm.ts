import { expect, type Locator, type Page } from '@playwright/test';

/**
 * 한 장씩 확인의 확정 키(P·F·숫자, 두 사람 확인의 A·D)를 사람처럼 누른다: 지금 사진이 확정을 받을 수 있게 될 때
 * (사진이 다 그려져 보인 지 0.4초)까지 기다린 뒤 누른다. 확정 보호(src/screens/inspection/confirmGate.ts)는
 * 그 전의 누름을 버린다. 확정 단추를 누르는 시험은 단추가 켜질 때까지 Playwright가 기다린다.
 */
export async function confirmKey(page: Page, key: string) {
  await page.locator('.review[data-confirm-photo]').waitFor();
  await page.keyboard.press(key);
}

/** 재확인 안내나 다음 사진이 보인 뒤에도 이어지는 두 번째 클릭을 보냅니다. */
export async function slowContinuation(button: Locator) {
  await button.page().waitForTimeout(450);
  await expect(button).toBeEnabled();
  // dblclick()은 첫 클릭까지 다시 보내므로 두 번째 누름만 재현합니다.
  await button.dispatchEvent('pointerdown', { button: 0, buttons: 1, pointerType: 'mouse' });
  await button.dispatchEvent('pointerup', { button: 0, pointerType: 'mouse' });
  await button.dispatchEvent('click', { detail: 2 });
  // 무시한 누름의 입력이 남았다면 새로 누르지 않은 클릭에도 저장됩니다.
  await button.dispatchEvent('click', { detail: 1 });
}

/**
 * 누르는 사이에 다른 사람이 먼저 확정한 사진을 목록에서 연다. 저장하지 못했다는 줄은 목록을 연 직후 사라지며 아래를 옮기고,
 * 화면은 그 뒤 0.4초 동안 옮겨진 단추의 누름을 받지 않는다(src/screens/inspection/movedUnder.ts). 사람처럼 멈춘 뒤 누른다.
 */
export async function openDecidedElsewhere(page: Page) {
  const row = page.locator('table.run-table tbody tr', {
    hasText: '불합격으로 확정 · 다른 사용자',
  });
  await expect(row).toBeVisible();
  await expect(page.locator('.unsaved-decisions:not(:empty)')).toHaveCount(0);
  await page.waitForTimeout(600);
  await row.getByRole('button').click();
}
