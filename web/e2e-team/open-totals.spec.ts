import { expect, test, type Page } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { partImage, writeFolder } from '../e2e-http/images';

/**
 * 합격 한 장이 두 번째 사람을 기다리는 동안 담당자(그 확인을 맡은 채), 검사자, 보기 전용 계정이 운영 화면을 연다.
 * 기다리는 사진이 있다는 이유로 닫히는 화면이 없어야 하고, 담당자의 ‘지금 할 일’은 한 장을 한 번만 센다.
 */
test.skip(!process.env.MV_TEAM_TEST_PASSWORD, 'Requires an isolated team server.');
test.use({ viewport: { width: 1366, height: 900 } });

async function login(page: Page, username: string, password: string) {
  await page.goto('/');
  await page.getByLabel('로그인 아이디').fill(username);
  await page.getByLabel('비밀번호', { exact: true }).fill(password);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
}

/** 화면과 같은 세션으로 보내는 요청 */
async function call(page: Page, path: string, method = 'GET', data?: object) {
  const cookie = (await page.context().cookies()).find((c) => c.name === '__Host-mv-csrf')!;
  return page.request.fetch(path.startsWith('/api/') ? path : '/api/v2' + path, {
    method,
    headers: { 'X-CSRF-Token': cookie.value, Origin: new URL(page.url()).origin },
    ...(data ? { data } : {}),
  });
}

async function request(page: Page, path: string, method = 'GET', data?: object) {
  const result = await call(page, path, method, data);
  expect(result.ok(), `${method} ${path} (${result.status()}) ${await result.text()}`).toBe(true);
  return result.json();
}

const CLOSED =
  /불러오지 못했습니다|조회할 수 없습니다|자동 불합격 중지 여부를 확인하지 못했습니다|라인 재검 건수를 확인하지 못했습니다|마지막 시각을 알 수 없습니다|담당자에게 요청하십시오/;

test('두 번째 사람을 기다리는 사진이 있어도 운영 화면이 열리고 한 장을 한 번만 센다', async ({
  page,
  browser,
}) => {
  test.setTimeout(900_000);
  const work = mkdtempSync(join(tmpdir(), 'open-totals-'));
  const contexts: { close(): Promise<void> }[] = [];
  try {
    await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
    await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
    const { id } = await request(page, '/projects', 'POST', {
      name: '열린 집계 ' + randomBytes(3).toString('hex'),
      task: 'classification',
      variant: 'goodbad',
      normalLabel: '정상',
    });
    const base = '/projects/' + id;
    await page.goto(`/p/${id}/data`);
    const chooser = page.waitForEvent('filechooser');
    await page.getByRole('button', { name: '폴더 선택' }).click();
    await (await chooser).setFiles(writeFolder(work, 8));
    await expect(page.getByText(/사진 16장을 가져왔습니다/)).toBeVisible({ timeout: 60_000 });
    const job = await request(page, base + '/training', 'POST', { speed: 'fast' });
    await expect
      .poll(async () => (await request(page, `${base}/jobs/${job.id}`)).state, {
        timeout: 300_000,
        intervals: [2_000],
      })
      .toBe('done');
    await request(page, `${base}/models/${job.id}/active`, 'PUT', { reason: '운영 화면 확인' });
    await request(page, base + '/review/settings', 'PUT', {
      secondCheckPercent: 100,
      secondCheckBlind: true,
    });
    // 모델의 우연한 결과와 무관하게 모두 재검으로 보낸다.
    await request(page, base, 'PATCH', { reviewThreshold: 1 });

    const form = new FormData();
    for (let i = 0; i < 6; i++)
      form.append(
        'files',
        new File([new Uint8Array(partImage(6100 + i, i % 2 === 0))], `part-${i}.png`, {
          type: 'image/png',
        }),
      );
    const cookie = (await page.context().cookies()).find((c) => c.name === '__Host-mv-csrf')!;
    const sent = await page.request.post(`/api/v2${base}/models/${job.id}/inspections/upload`, {
      headers: { 'X-CSRF-Token': cookie.value, Origin: new URL(page.url()).origin },
      multipart: form,
    });
    expect(sent.status()).toBe(202);
    const run = `${base}/inspections/${(await sent.json()).id}`;
    await expect
      .poll(async () => (await request(page, run)).state, { timeout: 200_000 })
      .toMatch(/^(completed|needs_review)$/);
    const summary = await request(page, run);
    const held = (await request(page, run + '/photos?verdict=REVIEW&current=true')).items;
    expect(held).toHaveLength(summary.reviewCount);
    expect(held.length).toBeGreaterThanOrEqual(3);

    // 관리자가 사진을 열어 보고 합격으로 판정한다. 이 한 장이 두 번째 사람을 기다린다.
    expect((await call(page, `${run}/photos/${held[0].id}/image`)).ok()).toBe(true);
    await page.waitForTimeout(600);
    await request(page, `${run}/photos/${held[0].id}/decision`, 'POST', {
      decision: 'OK',
      revision: held[0].decisionRevision,
      policyRevision: summary.policyRevision,
    });
    // 기다리는 합격은 누구에게나 재검이다. 재검 수는 모든 역할에 같고, 나눈 수는 담당자와 보기 전용에게만 보인다.
    const all = `재검 ${held.length}장`;
    const split = `첫 판정이 필요한 사진 ${held.length - 1}장, 두 번째 확인을 기다리는 사진 1장`;

    for (const role of ['manager', 'inspector', 'viewer'] as const) {
      const username = `${role}-${randomBytes(4).toString('hex')}`;
      const temporary = 'harbour ' + randomBytes(10).toString('hex');
      const password = 'lantern ' + randomBytes(10).toString('hex');
      const user = await request(page, '/api/session/users', 'POST', {
        username,
        password: temporary,
      });
      await request(page, base + '/access/assignment', 'PUT', { userId: user.id, role });
      const context = await browser.newContext({
        baseURL: process.env.MV_TEAM_URL,
        ignoreHTTPSErrors: true,
        viewport: { width: 1366, height: 900 },
      });
      contexts.push(context);
      const theirs = await context.newPage();
      const refused: string[] = [];
      theirs.on('response', async (response) => {
        if (response.status() < 400 || !response.url().includes(base)) return;
        // 이번 버전은 라인 사진 보관 상태를 답하지 않는다. 화면에는 아무 표시도 나오지 않는다.
        if (response.status() === 403 && response.url().endsWith('/line-originals')) return;
        refused.push(`${response.status()} ${new URL(response.url()).pathname}`);
      });
      await login(theirs, username, temporary);
      await theirs.getByLabel('새 비밀번호', { exact: true }).fill(password);
      await theirs.getByLabel('새 비밀번호 확인').fill(password);
      await theirs.getByRole('button', { name: '비밀번호 바꾸기' }).click();
      await expect(theirs.getByRole('heading', { name: '오늘' })).toBeVisible();

      const todo = theirs.getByRole('region', { name: '지금 할 일' });
      if (role === 'manager') {
        // 두 사람 확인을 맡은 채로 다른 화면을 연다.
        await theirs.goto(`/p/${id}/operate`);
        await expect(todo).toContainText(all);
        await expect(todo).toContainText(split);
        await expect(todo).toContainText('두 사람 확인 1장');
        await todo.getByRole('button', { name: '두 사람 확인 1장 시작' }).click();
        await expect(theirs).toHaveURL(/\/operate\/inspect\//);
        await expect(theirs.locator('.review h2 .mono')).toBeVisible();
      }

      const screens = [
        ['operate', '운영 현황'],
        ['operate/trends', null],
        ['operate/drift', null],
        ['operate/records', null],
        ['operate/model/calibration', null],
        ...(role === 'manager' ? [['operate/model/field', null] as const] : []),
      ] as const;
      for (const [screen, title] of screens) {
        await test.step(`${role} ${screen}`, async () => {
          await theirs.goto(`/p/${id}/${screen}`);
          await expect(
            theirs.getByRole('heading', { level: 1, ...(title ? { name: title } : {}) }),
          ).toBeVisible();
          await theirs.waitForLoadState('networkidle');
          await expect(theirs.locator('main')).not.toContainText(CLOSED);
          if (screen !== 'operate') return;
          await expect(todo).toContainText(all);
          if (role === 'inspector') await expect(todo).not.toContainText('두 번째 확인');
          else await expect(todo).toContainText(split);
          if (role === 'manager') await expect(todo).toContainText('두 사람 확인 1장');
          else await expect(todo).not.toContainText('두 사람 확인');
        });
      }
      // 보고서에는 누가 무엇을 판정했는지 적힌다. 두 번째 확인을 맡은 담당자에게는 그 확인이 끝날 때까지 만들지 않는다.
      // 검사자에게는 자신이 판정할 사진이 남았다고만 답하고, 첫 판정이 있다는 것은 알리지 않는다. 보기 전용 계정은 모델 보고서와 현장 검사 보고서를 만들어 연다.
      for (const target of [`${base}/models/${job.id}/reports`, `${run}/reports`]) {
        if (role !== 'viewer') {
          const answer = await call(theirs, target, 'POST');
          expect([answer.status(), (await answer.json()).code]).toEqual([
            403,
            role === 'manager' ? 'blind_second_check' : 'report_photos_open',
          ]);
          continue;
        }
        const report = await request(theirs, target, 'POST');
        await expect
          .poll(async () => (await request(theirs, `${base}/report-jobs/${report.id}`)).state, {
            timeout: 60_000,
          })
          .toBe('completed');
        expect((await call(theirs, `${base}/report-jobs/${report.id}/html`)).status()).toBe(200);
      }
      expect(refused).toEqual([]);
    }
  } finally {
    for (const context of contexts) await context.close();
    rmSync(work, { recursive: true, force: true });
  }
});
