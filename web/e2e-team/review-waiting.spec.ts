import { expect, test, type Page, type Response } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { confirmKey } from '../e2e/confirm';
import { partImage, writeFolder } from '../e2e-http/images';

/**
 * 두 사람 확인을 쓰는 프로젝트의 한 장씩 확인: 한 사람이 합격으로 확정해도 그 사진은 재검이므로 머리의
 * `남은 사진`에서 빠지지 않는다. 답을 받은 뒤 저장 중이라는 말과 이유 없이 꺼진 단추가 남지 않고, 직접 확정할
 * 사진을 다 보면 남은 사진이 누구를 기다리는지 말한다. 사진은 시험이 만든 합성 PNG다.
 */
test.skip(!process.env.MV_TEAM_TEST_PASSWORD, 'Requires an isolated team server.');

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

async function upload(page: Page, path: string, files: { name: string; data: string }[]) {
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
    { path, files },
  );
}

async function login(page: Page, username: string, password: string) {
  await page.goto('/');
  await page.getByLabel('로그인 아이디').fill(username);
  await page.getByLabel('비밀번호', { exact: true }).fill(password);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
}

const answerTo = (page: Page): Promise<Response> =>
  page.waitForResponse(
    (r) => r.request().method() === 'POST' && /\/photos\/\d+\/decision$/.test(r.url()),
  );

/** 지금 사진을 확정하고 서버의 답을 기다린다. 한 번 더 누르라고 하면 한 번 더 누른다. */
async function decide(page: Page, key: 'p' | 'f') {
  const answer = answerTo(page);
  await confirmKey(page, key);
  if (key === 'p') {
    const again = page.locator('#decide-armed-note');
    if (await again.isVisible().catch(() => false)) await confirmKey(page, 'Enter');
  }
  const response = await answer;
  expect(response.status()).toBe(200);
}

test('한 사람이 합격으로 확정한 사진은 확인 대기에 남고, 남은 사진이 누구를 기다리는지 말한다', async ({
  page,
  browser,
}) => {
  test.setTimeout(900_000);
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const work = mkdtempSync(join(tmpdir(), 'review-waiting-'));
  await page.setViewportSize({ width: 1366, height: 768 });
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
    viewport: { width: 1366, height: 768 },
  });
  const second = await ctx.newPage();
  second.on('pageerror', (e) => errors.push(e.message));
  await login(second, username, temporary);
  await second.getByLabel('새 비밀번호', { exact: true }).fill(password);
  await second.getByLabel('새 비밀번호 확인').fill(password);
  await second.getByRole('button', { name: '비밀번호 바꾸기' }).click();
  await expect(second.getByRole('heading', { name: '오늘' })).toBeVisible();
  try {
    const created = await send(page, '/projects', 'POST', {
      name: '확인 대기 시험 ' + randomBytes(3).toString('hex'),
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
      [`/models/${modelId}/active`, 'PUT', { reason: '확인 대기 시험' }],
    ] as const)
      expect((await send(page, project + path, method, body)).status).toBe(200);

    const sizes = [
      { width: 1366, height: 768 },
      { width: 1920, height: 1080 },
    ];
    for (const [round, size] of sizes.entries()) {
      const files = Array.from({ length: 6 }, (_, i) => ({
        name: `part-${round}-${i}.png`,
        data: partImage(3200 + round * 20 + i, false).toString('base64'),
      }));
      const sent = await upload(page, `${project}/models/${modelId}/inspections/upload`, files);
      expect(sent.status).toBe(202);
      const path = `/p/${id}/operate/inspect/${sent.value.id}`;
      const run = `${project}/inspections/${sent.value.id}`;
      await expect
        .poll(async () => (await send(page, run)).value?.state, { timeout: 120_000 })
        .toMatch(/^(completed|needs_review)$/);
      /** 서버가 지금 재검이라고 하는 사진 수: 검사 요약과 사진 목록이 같아야 한다 */
      const waiting = async () => {
        const count = (await send(page, run)).value.reviewCount as number;
        const list = (await send(page, run + '/photos?current=true&verdict=REVIEW')).value;
        expect(list.total).toBe(count);
        return count;
      };
      expect(await waiting()).toBe(6);

      const label = `${size.width}x${size.height}`;
      const review = page.getByLabel('한 장씩 확인');
      const head = review.locator('.review-head');
      const count = review.locator('.review-remaining');
      const recording = review.getByText('서버에 기록하는 중입니다.');
      const closing = review.locator('.review-done');
      const pass = review.getByRole('button', { name: '합격으로 확정', exact: true });
      await page.setViewportSize(size);
      await test.step(`${label}: 합격 세 장은 재검 수를 줄이지 않는다`, async () => {
        await page.goto(path);
        await page.getByRole('button', { name: '확인 시작', exact: true }).click();
        await expect(count).toHaveText('남은 사진 6장');
        for (let n = 1; n <= 3; n++) {
          await decide(page, 'p');
          await page.waitForTimeout(1_000);
          await expect(recording).toHaveCount(0);
          const left = await waiting();
          expect(left).toBe(6);
          await expect(count).toHaveText(`남은 사진 ${left}장`);
          await expect(head).toContainText(`이 중 ${n}장은 두 번째 사람의 확인을 기다립니다`);
          await expect(closing).toHaveCount(0);
          await expect(pass).toBeEnabled();
        }
      });
      await test.step(`${label}: 불합격은 재검 수를 줄이고, 마지막 뒤에 남은 사진을 설명한다`, async () => {
        for (let n = 1; n <= 3; n++) {
          await expect(closing).toHaveCount(0);
          await decide(page, 'f');
          await page.waitForTimeout(1_000);
          await expect(recording).toHaveCount(0);
          const left = await waiting();
          expect(left).toBe(6 - n);
          await expect(count).toHaveText(`남은 사진 ${left}장`);
        }
        await expect(head).toContainText('모두 두 번째 사람의 확인을 기다립니다');
        await expect(closing).toContainText('직접 확정할 사진을 모두 확인했습니다');
        await expect(closing).toContainText('재검 사진 3장이 남아 있습니다.');
        await expect(closing).toContainText('두 번째 사람의 확인을 기다리는 사진 3장');
        await expect(closing).toContainText('‘오늘’에서 확인합니다.');
        await expect(review).not.toContainText('남은 사진 없음');
        await expect(review).not.toContainText('재검 사진을 모두 확정했습니다');
      });
      await test.step(`${label}: 자신이 합격으로 확정한 사진은 이유를 말하고 두 번째 확인을 받지 않는다`, async () => {
        const reason = review.getByText('두 번째 확인은 다른 사람이 해야 하므로');
        for (let i = 0; i < 6 && !(await reason.isVisible()); i++) {
          await page.keyboard.press('[');
          await expect(review.locator('.saved-mark')).toBeVisible();
          await expect(review.getByText('두 사람 확인 상태를 불러오고 있습니다.')).toHaveCount(0);
        }
        await expect(reason).toBeVisible();
        await expect(pass).toBeDisabled();
        await expect(page.locator('body')).toHaveJSProperty('scrollWidth', size.width);
        const mine = (await send(page, run + '/photos?current=true&verdict=REVIEW')).value.items[0];
        const again = await send(page, `${run}/photos/${mine.id}/decision`, 'POST', {
          decision: 'OK',
          revision: mine.decisionRevision,
          policyRevision: (await send(page, run)).value.policyRevision,
          visibleMs: 700,
        });
        expect(again.status).toBe(409);
        const own = (await send(page, project + '/review?kind=second&source=inspection')).value
          .items as { run: string; decision?: string }[];
        expect(own.filter((i) => i.run === sent.value.id && i.decision === 'OK')).toEqual([]);
        expect(await waiting()).toBe(3);
      });
      if (round > 0) continue;

      await test.step('두 번째 사람: 동의하면 줄고, 다른 의견이면 재검으로 남으며 화면이 멈추지 않는다', async () => {
        const other = second.getByLabel('한 장씩 확인');
        const left = other.locator('.review-remaining');
        await second.goto(path);
        await second.getByRole('button', { name: '확인 시작', exact: true }).click();
        await expect(left).toHaveText('남은 사진 3장');
        // 검사자에게는 몇 장이 두 번째 확인을 기다리는지 알리지 않는다
        await expect(other.locator('.review-head')).not.toContainText('두 번째 사람');
        await decide(second, 'p');
        await expect(left).toHaveText('남은 사진 2장');
        expect(await waiting()).toBe(2);
        for (let n = 1; n <= 2; n++) {
          await decide(second, 'f');
          await second.waitForTimeout(1_000);
          await expect(other.getByText('서버에 기록하는 중입니다.')).toHaveCount(0);
          expect(await waiting()).toBe(2);
          await expect(left).toHaveText('남은 사진 2장');
        }
        await expect(other.locator('.review-done')).toContainText(
          '의견이 갈린 사진 2장: 프로젝트 담당자가 해당 사진의 ‘이견 정리’에서 남길 판정을 정합니다.',
        );
        await expect(other).not.toContainText('남은 사진 없음');
        // 이 사람이 다시 판정할 수 있는 사진이므로 단추가 켜져 있다
        await expect(
          other.getByRole('button', { name: '불합격으로 확정', exact: true }),
        ).toBeEnabled();
      });

      const reviewAgain = second.getByLabel('한 장씩 확인');
      const number = reviewAgain.locator('h2 .mono').first();
      const reject = reviewAgain.getByRole('button', { name: '불합격으로 확정', exact: true });
      const decision = '**/photos/*/decision*';
      const posts: string[] = [];
      second.on('request', (r) => {
        if (r.method() === 'POST' && /\/photos\/\d+\/decision$/.test(r.url())) posts.push(r.url());
      });
      const current = await number.innerText();
      await test.step('같은 사진에 다시 판정을 보내고 답이 오기 전 Z를 누르면 저장 중임을 알린다', async () => {
        let release = () => {};
        const wait = new Promise<void>((resolve) => (release = resolve));
        await second.route(decision, async (route) => {
          await wait;
          await route.fallback();
        });
        const response = answerTo(second);
        try {
          await confirmKey(second, 'f');
          await expect.poll(() => posts.length).toBe(1);
          await second.keyboard.press('z');
          await expect(
            second.locator('.toast').filter({ hasText: '판정을 저장하는 중입니다.' }),
          ).toBeVisible();
        } finally {
          release();
        }
        expect((await response).status()).toBe(200);
        await second.unroute(decision);
      });
      await test.step('다시 재검인 사진을 이전으로 열면 두 키를 받지 않고 목록에서 열면 받는다', async () => {
        await second.keyboard.press('[');
        await expect(number).not.toHaveText(current);
        const previous = await number.innerText();
        await expect(reviewAgain).toContainText('이 사진은 다시 확인을 기다립니다.');
        await expect(reject).toBeDisabled();
        await confirmKey(second, 'p');
        await confirmKey(second, 'f');
        expect(posts).toHaveLength(1);
        await second.keyboard.press('Escape');
        await second
          .locator(`[data-inspection-row="${previous.replace(/\D/g, '')}"]`)
          .getByRole('button')
          .first()
          .click();
        await expect(number).toHaveText(previous);
        await expect(reject).toBeEnabled();
        // 같은 재검을 목록에서 열면 두 키를 모두 받는다. 크기마다 한 키씩 실제로 저장한다.
        await decide(second, round === 0 ? 'f' : 'p');
        expect(posts).toHaveLength(2);
      });
    }
    expect(errors).toEqual([]);
  } finally {
    await ctx.close();
    rmSync(work, { recursive: true, force: true });
  }
});
