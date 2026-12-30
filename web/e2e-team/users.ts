import type { Locator, Page } from '@playwright/test';

/** 사용자 관리는 목록이 먼저다. 새 사용자 양식은 `사용자 추가`를 누르면 열리고, 열리면 이 이름의 단추는 제출 하나만 남는다. */
export async function openNewUser(page: Page) {
  await page.getByRole('button', { name: '사용자 추가', exact: true }).click();
}

/** 한 사람의 이름, 비밀번호와 사용 상태를 바꾸는 단추는 그 줄의 `관리`에 있다. */
export async function manage(row: Locator) {
  const open = row.getByRole('button', { name: / 관리$/ });
  if ((await open.getAttribute('aria-expanded')) !== 'true') await open.click();
}
