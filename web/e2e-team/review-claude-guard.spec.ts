import { expect, test, type Page } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { partImage, writeFolder } from '../e2e-http/images';

/**
 * 앞선 판정을 가린 두 사람 확인: 모델이 불합격으로 본 사진을 관리자가 불합격으로 확정했다. 검사자가 검사 화면에서
 * 평소처럼 그 사진을 열고 다른 의견을 남긴다. 요청을 만들지 않고 화면만 쓴다. 관리자의 불합격은 사라지지 않아야 한다.
 */
test.skip(!process.env.MV_TEAM_TEST_PASSWORD, 'Requires an isolated team server.');
test.use({ viewport: { width: 1366, height: 900 } });

async function login(page: Page, username: string, password: string) {
  await page.goto('/');
  await page.getByLabel('로그인 아이디').fill(username);
  await page.getByLabel('비밀번호', { exact: true }).fill(password);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
}

test('다른 사람의 불합격을 검사자가 화면에서 합격으로 덮어쓰지 못한다', async ({
  page,
  browser,
}) => {
  test.setTimeout(900_000);
  const work = mkdtempSync(join(tmpdir(), 'review-claude-'));
  const people = await browser.newContext({
    baseURL: process.env.MV_TEAM_URL,
    ignoreHTTPSErrors: true,
  });
  try {
    await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
    await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
    const cookie = (await page.context().cookies()).find((c) => c.name === '__Host-mv-csrf')!;
    const request = async (path: string, method = 'GET', data?: object) => {
      const result = await page.request.fetch(path.startsWith('/api/') ? path : '/api/v2' + path, {
        method,
        headers: { 'X-CSRF-Token': cookie.value, Origin: new URL(page.url()).origin },
        ...(data ? { data } : {}),
      });
      expect(result.ok(), `${method} ${path} (${result.status()})`).toBe(true);
      return result.json();
    };
    const username = 'inspector-' + randomBytes(4).toString('hex');
    const temporary = 'harbour ' + randomBytes(10).toString('hex');
    const password = 'lantern ' + randomBytes(10).toString('hex');
    const user = await request('/api/session/users', 'POST', { username, password: temporary });

    const { id } = await request('/projects', 'POST', {
      name: '가린 확인 ' + randomBytes(3).toString('hex'),
      task: 'classification',
      variant: 'goodbad',
      normalLabel: '정상',
    });
    const base = '/projects/' + id;
    await page.goto(`/p/${id}/data`);
    const chooser = page.waitForEvent('filechooser');
    await page.getByRole('button', { name: '폴더 선택' }).click();
    await (await chooser).setFiles(writeFolder(work, 12));
    await expect(page.getByText(/사진 24장을 가져왔습니다/)).toBeVisible({ timeout: 60_000 });
    await request(base + '/access/assignment', 'PUT', { userId: user.id, role: 'inspector' });
    await request(base + '/review/settings', 'PUT', {
      secondCheckPercent: 100,
      secondCheckBlind: true,
    });
    await request(base, 'PATCH', { reviewThreshold: 0.5 });

    // 작은 학습이라 모델의 답이 학습마다 다르다. 흠집 사진 여러 장 중 모델이 불합격으로 본 한 장을 쓰고,
    // 한 장도 불합격으로 보지 못한 모델이면 다시 학습한다.
    type Row = { id: number; verdict: string; reasonCode: string; decisionRevision: number };
    let run = '';
    let rows: Row[] = [];
    for (let attempt = 0; attempt < 3 && !rows.some((row) => row.verdict === 'NG'); attempt++) {
      const job = await request(base + '/training', 'POST', { speed: 'fast' });
      await expect
        .poll(async () => (await request(`${base}/jobs/${job.id}`)).state, {
          timeout: 250_000,
          intervals: [2_000],
        })
        .toBe('done');
      const form = new FormData();
      for (let i = 0; i < 12; i++)
        form.append(
          'files',
          new File([new Uint8Array(partImage(5000 + i, true))], `flaw-${i}.png`, {
            type: 'image/png',
          }),
        );
      const sent = await page.request.post(`/api/v2${base}/models/${job.id}/inspections/upload`, {
        headers: { 'X-CSRF-Token': cookie.value, Origin: new URL(page.url()).origin },
        multipart: form,
      });
      expect(sent.status()).toBe(202);
      run = `${base}/inspections/${(await sent.json()).id}`;
      await expect
        .poll(async () => (await request(run)).state, { timeout: 200_000 })
        .toMatch(/^(completed|needs_review)$/);
      rows = (await request(run + '/photos')).items;
    }
    const photo = rows.find((row) => row.verdict === 'NG')!;
    expect(photo, JSON.stringify(rows.map((r) => [r.verdict, r.reasonCode]))).toBeTruthy();
    await request(`${run}/photos/${photo.id}/decision`, 'POST', {
      decision: 'NG',
      override: true,
      revision: photo.decisionRevision,
      policyRevision: (await request(run)).policyRevision,
      visibleMs: 900,
    });

    const second = await people.newPage();
    await login(second, username, temporary);
    await second.getByLabel('새 비밀번호', { exact: true }).fill(password);
    await second.getByLabel('새 비밀번호 확인').fill(password);
    await second.getByRole('button', { name: '비밀번호 바꾸기' }).click();
    await expect(second.getByRole('heading', { name: '오늘' })).toBeVisible();
    await second.goto(`/p/${id}/operate/inspect/${run.split('/').at(-1)}`);
    await second.locator(`[data-inspection-row="${photo.id}"]`).getByRole('button').first().click();
    const review = second.locator('.review');
    await expect(review.locator('h2 .mono')).toBeVisible();
    // 한 사람의 불합격은 바로 모든 사람에게 불합격이다. 확정할 단추 대신 다른 의견을 받고, 누가 확정했는지는 알리지 않는다.
    await expect(review.locator('.decide-status')).toContainText('확정함: 불합격');
    await expect(review).not.toContainText('admin');
    const answered = second.waitForResponse(
      (r) => r.request().method() === 'DELETE' && r.url().includes(`/photos/${photo.id}/decision`),
    );
    const dispute = review.getByRole('button', { name: '다른 의견으로 기록' });
    await dispute.click();
    await expect(review.locator('.decide-armed')).toBeVisible();
    await dispute.click();
    const response = await answered;

    const counts = (await request(run)).counts;
    const row = (await request(run + '/photos')).items.find((item: Row) => item.id === photo.id);
    test.info().annotations.push({
      type: 'recorded',
      description: JSON.stringify({
        status: response.status(),
        counts,
        needsReview: row?.needsReview,
        disputedDecision: row?.disputedDecision,
        disputedOpinion: row?.disputedOpinion,
      }),
    });
    // 다른 의견은 불합격을 지우지 않는다. 합격은 세지 않고, 사진은 사람을 기다리며 불합격에 이견이 있다고 기록한다.
    // 되돌리기로 남긴 이견은 합격이라는 의견이 아니다.
    // (/review/disagreements는 두 사람 확인 목록의 결과만 담으므로 여기서 읽지 않는다. adjusted by the worker)
    expect(response.status()).toBe(200);
    expect(counts.OK ?? 0).toBe(0);
    expect(row?.needsReview).toBe(true);
    expect([row?.disputedDecision, row?.disputedOpinion ?? null]).toEqual(['NG', null]);
  } finally {
    await people.close();
    rmSync(work, { recursive: true, force: true });
  }
});
