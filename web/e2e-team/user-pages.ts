import { expect, type Page } from '@playwright/test';
import { send } from './two-people';

// 두 목록은 사용자 이름 순서로 100명씩 온다. 접근을 잃는 사람도 해당 쪽만 온다.
export async function userPages(page: Page, path = '/api/session/users') {
  const first = await send(page, path);
  expect(first.status).toBe(200);
  const result = first.value;
  let size = result.users.length;
  while (size === 100) {
    const next = await send(page, path + '?offset=' + result.users.length);
    expect(next.status).toBe(200);
    result.users.push(...next.value.users);
    if (result.losingAccess) result.losingAccess.push(...next.value.losingAccess);
    size = next.value.users.length;
  }
  return result;
}
