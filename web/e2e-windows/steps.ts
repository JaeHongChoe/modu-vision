import { expect, type Page } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import { join } from 'node:path';

/** 숫자와 내려받은 파일을 두는 폴더. 화면 그림은 남기지 않는다. */
export function outFolder(...parts: string[]) {
  const root = process.env.MV_WINCLIENT_OUT;
  if (!root) throw new Error('MV_WINCLIENT_OUT에 결과 폴더를 지정하십시오.');
  const folder = join(root, ...parts);
  mkdirSync(folder, { recursive: true });
  return folder;
}

export async function signIn(page: Page, username: string, password: string) {
  await page.goto('/');
  await page.getByLabel('로그인 아이디').fill(username);
  await page.getByLabel('비밀번호', { exact: true }).fill(password);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
}

export async function signInAsAdmin(page: Page) {
  await signIn(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘', level: 1 })).toBeVisible();
}

/** 로그인한 화면에서 서버의 값을 읽거나 바꾼다 */
export async function ask(page: Page, path: string, method = 'GET', body?: object) {
  return page.evaluate(
    async ({ path, method, body }) => {
      const csrf = document.cookie.split('; ').find((part) => part.startsWith('__Host-mv-csrf='));
      const response = await fetch('/api/v2' + path, {
        method,
        headers: {
          ...(csrf ? { 'X-CSRF-Token': csrf.split('=')[1]! } : {}),
          ...(body ? { 'Content-Type': 'application/json' } : {}),
        },
        body: body ? JSON.stringify(body) : undefined,
      });
      return { status: response.status, value: await response.json().catch(() => null) };
    },
    { path, method, body },
  );
}

/** 접힌 결과 저장·보관·보고서를 펼친다 */
export async function openRunFolds(page: Page) {
  await page.locator('details.run-fold').first().waitFor({ state: 'attached' });
  await page.evaluate(() =>
    document
      .querySelectorAll<HTMLDetailsElement>('details.run-fold')
      .forEach((fold) => (fold.open = true)),
  );
}

/** 브라우저가 주소 표시줄에 보이는 연결 상태(secure, insecure 등)와 인증서 오류 */
export async function connection(page: Page) {
  const session = await page.context().newCDPSession(page);
  const state = new Promise<{ securityState: string; certificateError: string | undefined }>(
    (resolve) =>
      session.on('Security.visibleSecurityStateChanged', ({ visibleSecurityState: seen }) => {
        if (seen.securityState === 'neutral') return;
        resolve({
          securityState: seen.securityState,
          certificateError: seen.certificateSecurityState?.certificateNetworkError,
        });
      }),
  );
  await session.send('Security.enable');
  await page.reload();
  const seen = await state;
  await session.detach();
  return seen;
}

/** 화면을 다시 열 때 서버에서 다시 받는 프로그램 파일의 크기 (저장해 둔 것을 쓰면 0) */
export async function bytesOnReload(page: Page) {
  await page.reload();
  await page.waitForLoadState('load');
  return page.evaluate(() =>
    (performance.getEntriesByType('resource') as PerformanceResourceTiming[])
      .filter((entry) => /\/assets\//.test(entry.name))
      .reduce((sum, entry) => sum + entry.transferSize, 0),
  );
}
