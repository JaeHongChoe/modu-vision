import { expect, test, type Page } from '@playwright/test';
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

export async function signIn(page: Page, username: string, password: string, address = '/') {
  await page.goto(address);
  await page.getByLabel('로그인 아이디').fill(username);
  await page.getByLabel('비밀번호', { exact: true }).fill(password);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
}

/** 관리자가 서버에 정한 두 주소: 서버의 이름, 서버의 IP 주소 */
export const BY_NAME = process.env.MV_TEAM_URL!;
export const BY_NUMBER = `https://${process.env.MV_WINCLIENT_ADDRESS}:${new URL(BY_NAME).port}`;
/** 같은 서버를 가리키지만 서버에도 인증서에도 정하지 않은 이름 */
export const NOT_GIVEN = `https://other.example.internal:${new URL(BY_NAME).port}`;

export async function signInAsAdmin(page: Page, address = '/') {
  await signIn(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!, address);
  await expect(page.getByRole('heading', { name: '오늘', level: 1 })).toBeVisible();
}

/** 로그인한 화면에서 서버의 값을 읽거나 바꾼다 */
export async function ask(page: Page, path: string, method = 'GET', body?: object) {
  return page.evaluate(
    async ({ path, method, body }) => {
      const csrf = document.cookie.split('; ').find((part) => part.startsWith('__Host-mv-csrf='));
      const response = await fetch('/api/v2' + path, {
        method,
        signal: AbortSignal.timeout(15_000),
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

/**
 * 최대화한 창에서 화면이 쓰는 자리로 창을 맞춘다. 시험 도구의 창에는 최대화하면 없어질 테두리가 있고
 * 그 두께가 브라우저와 운영 체제마다 다르다. 같은 자리라야 Windows와 Linux의 줄바꿈을 견줄 수 있다.
 */
export async function fitWindow(page: Page, width: number, height: number) {
  const session = await page.context().newCDPSession(page);
  const { windowId } = await session.send('Browser.getWindowForTarget');
  const missing = () =>
    page.evaluate(
      ([w, h]) => ({ width: w! - innerWidth, height: h! - innerHeight }),
      [width, height],
    );
  await expect(async () => {
    const short = await missing();
    if (Math.abs(short.width) > 1 || Math.abs(short.height) > 1) {
      const { bounds } = await session.send('Browser.getWindowBounds', { windowId });
      await session.send('Browser.setWindowBounds', {
        windowId,
        bounds: { width: bounds.width! + short.width, height: bounds.height! + short.height },
      });
      await page.waitForTimeout(300);
    }
    const left = await missing();
    // 배율 때문에 한 칸쯤은 반올림된다
    expect(Math.max(Math.abs(left.width), Math.abs(left.height))).toBeLessThanOrEqual(2);
  }).toPass({ timeout: 15_000 });
  await session.detach();
}

/** CSV의 줄을 제목으로 읽는다. 따옴표 안의 쉼표와 줄바꿈은 값의 일부다. */
export function csvRows(text: string): Record<string, string>[] {
  const rows: string[][] = [[]];
  for (const [, quoted, plain, end] of text.matchAll(
    /(?:"((?:[^"]|"")*)"|([^",\r\n]*))(,|\r?\n|$)/g,
  )) {
    rows.at(-1)!.push(quoted === undefined ? plain! : quoted.replaceAll('""', '"'));
    if (end === '') break;
    if (end !== ',') rows.push([]);
  }
  const [heads, ...lines] = rows.filter((row) => row.some((cell) => cell));
  return lines.map((row) => Object.fromEntries(heads!.map((head, i) => [head, row[i] ?? ''])));
}

/** 화면 측정에서 검사 기준과 복사·보관 내용도 함께 잰다. */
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
  return test.step(
    '브라우저가 표시한 연결 상태 확인',
    async () => {
      const session = await page.context().newCDPSession(page);
      try {
        let state: { securityState: string; certificateError: string | undefined } | undefined;
        session.on('Security.visibleSecurityStateChanged', ({ visibleSecurityState: seen }) => {
          if (seen.securityState === 'neutral') return;
          state = {
            securityState: seen.securityState,
            certificateError: seen.certificateSecurityState?.certificateNetworkError,
          };
        });
        await session.send('Security.enable');
        await page.reload();
        await expect.poll(() => state).toBeDefined();
        return state!;
      } finally {
        await session.detach();
      }
    },
    { timeout: 45_000 },
  );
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
