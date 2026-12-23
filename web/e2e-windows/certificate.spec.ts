import { expect, test } from '@playwright/test';
import { bytesOnReload, connection, signIn, signInAsAdmin } from './steps';

/**
 * 서버의 자체 서명 인증서를 Windows가 아직 신뢰하지 않을 때 사람이 보는 것과, 그대로 계속했을 때 되는 것.
 * docs/manual/windows-clients.md의 "신뢰하지 않은 상태"가 이 시험의 결과를 적는다.
 */
test('신뢰하기 전에는 브라우저가 경고로 막고, 계속하면 화면은 열리지만 안전하지 않은 연결이다', async ({
  page,
  browser,
}, info) => {
  console.log(`${info.project.name}: ${browser.version()}`);
  const failed = await page.goto('/').then(
    () => 'opened',
    (error: Error) => error.message.split('\n')[0]!,
  );
  expect(failed).toContain('ERR_CERT_AUTHORITY_INVALID');
  const shown = (await page.locator('body').innerText()).replace(/\s*\n\s*/g, ' | ');
  console.log(`before trust: ${shown.slice(0, 600)}`);
  // 제품의 화면은 한 글자도 나오지 않는다
  expect(shown).not.toContain('로그인');
  await page.locator('#details-button').click();
  const proceed = page.locator('#proceed-link');
  console.log(
    `the way on: ${await page.locator('#details-button').innerText()} -> ${await proceed.innerText()}`,
  );
  await proceed.click();
  await expect(page.getByRole('heading', { name: '로그인' })).toBeVisible();

  const state = await connection(page);
  console.log(`after going on: ${JSON.stringify(state)}`);
  expect(state.securityState).not.toBe('secure');
  await signInAsAdmin(page);
  const again = await bytesOnReload(page);
  console.log(`program files fetched again on a reload: ${again} bytes`);
});

test('인증서에 없는 주소와 서버에 정한 것과 다른 주소로 열면 어떻게 되는가', async ({
  browser,
}) => {
  const port = new URL(process.env.MV_TEAM_URL!).port;
  // 번호 주소: 인증서의 이름과 다르다
  const strict = await browser.newPage();
  const failed = await strict.goto(`https://${process.env.MV_WINCLIENT_ADDRESS}:${port}/`).then(
    () => 'opened',
    (error: Error) => error.message.split('\n')[0]!,
  );
  console.log(`by its number: ${failed.replace(/https?:\S+/g, '<address>')}`);
  expect(failed).toMatch(/ERR_CERT_(AUTHORITY|COMMON_NAME)_INVALID/);
  await strict.close();

  // 경고를 지나가도 서버는 정한 주소가 아닌 곳의 로그인을 받지 않는다
  const context = await browser.newContext({
    baseURL: `https://${process.env.MV_WINCLIENT_ADDRESS}:${port}`,
    ignoreHTTPSErrors: true,
  });
  const page = await context.newPage();
  const answer = page.waitForResponse('**/api/session/login');
  await signIn(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  expect((await answer).status()).toBe(403);
  const alert = page.getByRole('alert').first();
  await expect(alert).toBeVisible();
  console.log(`signing in at another address: ${await alert.innerText()}`);
  await context.close();
});
