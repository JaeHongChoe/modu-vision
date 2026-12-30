import { expect, test, type Page } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { partImage, writeFolder } from '../e2e-http/images';

/**
 * 재검인 이유를 목록과 한 장씩 확인이 말한다: 되돌린 확정, 두 번째 사람을 기다리는 합격. 기다린다는 표시는 아직 두 번째로
 * 확인할 수 있는 사람에게 보이지 않는다. 사진은 시험이 만든 합성 PNG다.
 */
test.skip(!process.env.MV_TEAM_TEST_PASSWORD, 'Requires an isolated team server.');
test.use({ viewport: { width: 1366, height: 900 } });

async function send(page: Page, path: string, method = 'GET', body?: object) {
  return page.evaluate(
    async ({ path, method, body }) => {
      const csrf = document.cookie.split('; ').find((part) => part.startsWith('__Host-mv-csrf='));
      const response = await fetch(path.startsWith('/api/') ? path : '/api/v2' + path, {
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

async function upload(page: Page, path: string, name: string, data: string) {
  return page.evaluate(
    async ({ path, name, data }) => {
      const csrf = document.cookie.split('; ').find((p) => p.startsWith('__Host-mv-csrf='));
      const form = new FormData();
      const bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0));
      form.append('files', new Blob([bytes], { type: 'image/png' }), name);
      const response = await fetch('/api/v2' + path, {
        method: 'POST',
        headers: { 'X-CSRF-Token': csrf!.split('=')[1]! },
        body: form,
      });
      return { status: response.status, value: await response.json().catch(() => null) };
    },
    { path, name, data },
  );
}

async function look(page: Page, photo: string) {
  const status = await page.evaluate(async (path) => {
    const response = await fetch(`/api/v2${path}/image?view=${Date.now()}`);
    await response.arrayBuffer();
    return response.status;
  }, photo);
  expect(status).toBe(200);
  await page.waitForTimeout(600);
}

async function login(page: Page, username: string, password: string) {
  await page.goto('/');
  await page.getByLabel('로그인 아이디').fill(username);
  await page.getByLabel('비밀번호', { exact: true }).fill(password);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
}

const UNDONE = '사람의 확정을 되돌린 사진이므로 다시 판정합니다.';
const WAITS = '합격 의견을 냈습니다 · 두 번째 확인을 기다립니다';

test('되돌린 확정과 두 번째 사람을 기다리는 합격은 왜 재검인지 말한다', async ({
  page,
  browser,
}) => {
  test.setTimeout(600_000);
  const work = mkdtempSync(join(tmpdir(), 'recheck-reasons-'));
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  const username = 'inspector-' + randomBytes(4).toString('hex');
  const temporary = 'harbour ' + randomBytes(10).toString('hex');
  const password = 'lantern ' + randomBytes(10).toString('hex');
  const user = await send(page, '/api/session/users', 'POST', { username, password: temporary });
  expect(user.status).toBeLessThan(300);
  const ctx = await browser.newContext({
    baseURL: new URL(page.url()).origin,
    ignoreHTTPSErrors: true,
  });
  const second = await ctx.newPage();
  await login(second, username, temporary);
  await second.getByLabel('새 비밀번호', { exact: true }).fill(password);
  await second.getByLabel('새 비밀번호 확인').fill(password);
  await second.getByRole('button', { name: '비밀번호 바꾸기' }).click();
  await expect(second.getByRole('heading', { name: '오늘' })).toBeVisible();
  try {
    const created = await send(page, '/projects', 'POST', {
      name: '재검 이유 ' + randomBytes(3).toString('hex'),
      task: 'classification',
    });
    expect(created.status).toBe(201);
    const id: string = created.value.id;
    const project = '/projects/' + id;
    await page.goto(`/p/${id}/data`);
    const chooser = page.waitForEvent('filechooser');
    await page.getByRole('button', { name: '폴더 선택' }).click();
    await (await chooser).setFiles(writeFolder(join(work, 'train'), 8, ['OK', 'NG'], false, 2100));
    await expect(page.getByText(/사진 16장을 가져왔습니다/)).toBeVisible({ timeout: 60_000 });
    const training = await send(page, project + '/training', 'POST', { speed: 'fast' });
    expect(training.status).toBeLessThan(300);
    await expect
      .poll(async () => (await send(page, `${project}/jobs/${training.value.id}`)).value?.state, {
        timeout: 300_000,
        intervals: [2_000],
      })
      .toBe('done');
    const modelId: string = (await send(page, project)).value.latestModelId;
    for (const [path, method, body] of [
      ['/access/assignment', 'PUT', { userId: user.value.id, role: 'inspector' }],
      ['/review/settings', 'PUT', { secondCheckPercent: 100, secondCheckBlind: true }],
      ['', 'PATCH', { reviewThreshold: 1 }],
      [`/models/${modelId}/active`, 'PUT', { reason: '재검 이유 확인' }],
    ] as const)
      expect((await send(page, project + path, method, body)).status).toBe(200);
    const sent = await upload(
      page,
      `${project}/models/${modelId}/inspections/upload`,
      'part.png',
      partImage(3100, false).toString('base64'),
    );
    expect(sent.status).toBe(202);
    const run = `${project}/inspections/${sent.value.id}`;
    await expect
      .poll(async () => (await send(page, run)).value?.state, { timeout: 120_000 })
      .toMatch(/^(completed|needs_review)$/);
    // 모델이 재검으로 보낸 사진이라야 되돌린 뒤 서버의 이유 코드가 없다.
    expect((await send(page, run + '/photos')).value.items[0]).toMatchObject({
      verdict: 'REVIEW',
      decision: null,
    });
    const policyRevision: string = (await send(page, run)).value.policyRevision;
    const pass = (revision: number) =>
      send(page, `${run}/photos/1/decision`, 'POST', { decision: 'OK', revision, policyRevision });
    const row = page.locator('[data-inspection-row="1"]');
    const side = page.locator('.review-side');
    const status = page.locator('.decide-status');
    const open = async () => {
      await page.goto(`/p/${id}/operate/inspect/${sent.value.id}`);
      await expect(row.locator('.vbadge')).toHaveText('재검');
    };

    /** 두 번째로 확인할 수 있는 사람이 목록과 한 장씩 확인에서 읽는 것 전부 */
    const readBySecond = async () => {
      // 같은 주소를 다시 열어도 앞의 한 장씩 확인이 남지 않게 오늘 화면을 거친다.
      await second.goto('/');
      await second.goto(`/p/${id}/operate/inspect/${sent.value.id}`);
      const listed = second.locator('[data-inspection-row="1"]');
      await expect(listed.locator('.vbadge')).toHaveText('재검');
      const list = await listed.innerText();
      await second.getByRole('button', { name: '확인 시작', exact: true }).click();
      const panel = second.locator('.review-side');
      await expect(panel).toBeVisible();
      await expect(panel.getByRole('button', { name: '합격으로 확정', exact: true })).toBeEnabled();
      for (const hidden of [WAITS, '당시 판정']) await expect(panel).not.toContainText(hidden);
      return {
        list,
        panel: await panel.innerText(),
        marks: await second.getByRole('checkbox', { name: '모델이 본 곳 표시' }).count(),
        row: (await send(second, run + '/photos')).value.items[0],
      };
    };
    let before: Awaited<ReturnType<typeof readBySecond>>;

    await test.step('되돌린 합격: 목록과 한 장씩 확인이 되돌렸다고 말한다', async () => {
      await look(page, run + '/photos/1');
      expect((await pass(0)).status).toBe(200);
      const query = new URLSearchParams({ revision: '1', policyRevision });
      expect((await send(page, `${run}/photos/1/decision?${query}`, 'DELETE')).status).toBe(200);
      await open();
      await expect(row).toContainText(UNDONE);
      await row.getByRole('button').first().click();
      await expect(side).toContainText(UNDONE);
      await expect(side).toContainText('처음 재검한 이유');
    });
    await test.step('두 번째로 확인할 수 있는 사람도 되돌린 사진으로 읽는다', async () => {
      before = await readBySecond();
      expect(before.list).toContain(UNDONE);
      expect(before.panel).toContain(UNDONE);
    });
    await test.step('다시 말한 합격: 무엇을 기다리는지 먼저 말한다', async () => {
      await look(page, run + '/photos/1');
      expect((await pass(2)).status).toBe(200);
      await open();
      await expect(row).not.toContainText(UNDONE);
      await row.getByRole('button').first().click();
      await expect(side).toContainText(WAITS);
      await expect(side).not.toContainText('확정함:');
      await expect(side).toContainText('처음 재검한 이유');
      await expect(status).toContainText('두 사람 확인 대기');
      await expect(status).toContainText('두 번째 확인은 다른 사람이 해야 하므로');
      await expect(side.getByRole('checkbox', { name: '모델이 본 곳 표시' })).not.toBeChecked();
    });
    await test.step('기다리는 합격이 생겨도 그 사람이 읽는 것은 달라지지 않는다', async () => {
      expect(await readBySecond()).toEqual(before);
    });
  } finally {
    await ctx.close();
    rmSync(work, { recursive: true, force: true });
  }
});
