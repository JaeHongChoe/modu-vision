import { expect, test, type Page } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { partImage, writeFolder } from '../e2e-http/images';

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

/** 사진 여러 장을 한 요청으로 올린다 (base64로 넘겨 브라우저에서 FormData로 보낸다) */
async function post(page: Page, path: string, files: { name: string; buffer: Buffer }[]) {
  return page.evaluate(
    async ({ path, files }) => {
      const csrf = document.cookie.split('; ').find((p) => p.startsWith('__Host-mv-csrf='));
      const form = new FormData();
      for (const f of files) {
        const bytes = Uint8Array.from(atob(f.data), (c) => c.charCodeAt(0));
        form.append('files', new Blob([bytes], { type: 'image/png' }), f.name);
      }
      const response = await fetch('/api/v2' + path, {
        method: 'POST',
        headers: { 'X-CSRF-Token': csrf!.split('=')[1]! },
        body: form,
      });
      return { status: response.status, value: await response.json().catch(() => null) };
    },
    { path, files: files.map((f) => ({ name: f.name, data: f.buffer.toString('base64') })) },
  );
}

async function login(page: Page, username: string, password: string) {
  await page.goto('/');
  await page.getByLabel('로그인 아이디').fill(username);
  await page.getByLabel('비밀번호', { exact: true }).fill(password);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
}

test('첫 판정을 볼 수 있던 관리자의 의견은 그 조건으로 기록된다', async ({ page, browser }) => {
  test.setTimeout(900_000);
  const work = mkdtempSync(join(tmpdir(), 'crosscheck-'));
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();

  // 검사 담당자 계정
  const username = 'inspector-' + randomBytes(4).toString('hex');
  const temporary = 'harbour ' + randomBytes(10).toString('hex');
  const password = 'lantern ' + randomBytes(10).toString('hex');
  const user = await send(page, '/api/session/users', 'POST', { username, password: temporary });
  expect(user.status).toBeLessThan(300);
  const ctx = await browser.newContext({
    baseURL: new URL(page.url()).origin,
    ignoreHTTPSErrors: true,
  });
  const inspectorPage = await ctx.newPage();
  await login(inspectorPage, username, temporary);
  // 방금 로그인할 때 입력한 임시 비밀번호는 다시 묻지 않는다
  await expect(inspectorPage.getByLabel('임시 비밀번호')).toHaveCount(0);
  await inspectorPage.getByLabel('새 비밀번호', { exact: true }).fill(password);
  await inspectorPage.getByLabel('새 비밀번호 확인').fill(password);
  await inspectorPage.getByRole('button', { name: '비밀번호 바꾸기' }).click();
  await expect(inspectorPage.getByRole('heading', { name: '오늘' })).toBeVisible();

  try {
    // 관리자: 합격·불합격 분류 프로젝트에 사진 16장(폴더 이름이 이름표), 빠른 학습
    const name = '가림 확인 시험 ' + randomBytes(3).toString('hex');
    const created = await send(page, '/projects', 'POST', { name, task: 'classification' });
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
    expect(modelId).toBeTruthy();

    // 검사 담당자 지정, 두 사람 확인 100%
    expect(
      (
        await send(page, project + '/access/assignment', 'PUT', {
          userId: user.value.id,
          role: 'inspector',
        })
      ).status,
    ).toBe(200);

    expect(
      (await send(page, project + '/review/settings', 'PUT', { secondCheckPercent: 100 })).status,
    ).toBe(200);
    expect((await send(page, project, 'PATCH', { reviewThreshold: 1 })).status).toBe(200);
    const upload = await post(page, project + '/models/' + modelId + '/inspections/upload', [
      { name: 'probe.png', buffer: partImage(3100, true) },
    ]);
    expect(upload.status).toBe(202);
    const run = project + '/inspections/' + upload.value.id;
    await expect
      .poll(async () => (await send(page, run)).value?.state, { timeout: 240_000 })
      .toMatch(/^(completed|needs_review)$/);
    // 관리자는 첫 의견을 내기 전부터 목록을 열어 두었습니다. 다른 계정이 먼저 확정합니다.
    await page.goto('/p/' + id + '/operate/inspect/' + upload.value.id);
    await expect(page.locator('[data-inspection-row="1"]')).toBeVisible();
    const summary = page.getByText('두 사람 확인 대기 사진', { exact: true }).first();
    await expect(summary).toHaveCount(0);
    const first = await send(inspectorPage, run + '/photos/1/decision', 'POST', {
      decision: 'NG',
      revision: 0,
      override: true,
      policyRevision: (await send(page, run)).value.policyRevision,
    });
    expect(first.status).toBe(200);
    await expect(summary).toBeVisible({ timeout: 30_000 });
    await summary.click();
    const row = page.locator('.second-check-table tbody tr');
    await expect(row).toContainText('probe.png');
    const item = (await send(page, project + '/review?kind=second&source=inspection')).value
      .items[0];
    expect(item.blind).toBe(true);
    // 관리자는 맡기 전에 첫 판정을 볼 수 있었습니다. 맡은 뒤에도 불합격은 누구에게나 불합격이고 누가 언제 확정했는지만
    // 빠지지만, 의견은 첫 의견을 표시하지 않은 상태에서 낸 것으로 기록하지 않습니다.
    const act = (body: object) =>
      send(page, project + '/review/actions', 'POST', { item: item.id, ...body });
    expect((await act({ action: 'claim' })).status).toBe(200);
    const fresh = (await send(page, run + '/photos?awaitingSecond=true')).value.items[0];
    expect(fresh).toMatchObject({ decision: 'NG', reviewer: null, reviewedAt: null });
    expect(JSON.stringify(fresh)).not.toContain(username);
    const stored = await page.evaluate(
      (person) => ({
        url: location.href.includes(person),
        history: JSON.stringify(history.state).includes(person),
        local: JSON.stringify(localStorage).includes(person),
        session: JSON.stringify(sessionStorage).includes(person),
      }),
      username,
    );
    expect(stored).toEqual({ url: false, history: false, local: false, session: false });
    expect((await act({ action: 'decide', verdict: 'NG' })).status).toBe(200);
    const settled = (await send(page, run + '/photos')).value.items[0];
    expect(settled).toMatchObject({ secondCheck: 'agreed', secondOpinionBasis: 'readable' });
    await page.goto('/p/' + id + '/operate/inspect/' + upload.value.id);
    await expect(page.locator('[data-inspection-row="1"]')).toContainText(
      '첫 확인자의 이름과 의견을 표시했거나 확인할 수 없음',
    );
  } finally {
    await ctx.close();
    rmSync(work, { recursive: true, force: true });
  }
});
