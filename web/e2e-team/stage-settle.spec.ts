import { expect, test, type Page } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { png, writeFolder } from '../e2e-http/images';

/**
 * 이견을 합격으로 정리하는 안내도 사진을 어떻게 보았는지 말한다 (src/domain/passReasons.ts): 검사 담당자의 불합격에
 * 관리자가 다른 의견을 남기고, 큰 사진을 일부만 보거나 원본을 받지 못한 채 정리한다. 사진은 시험이 만든 합성 PNG다.
 */
test.skip(!process.env.MV_TEAM_TEST_PASSWORD, 'Requires an isolated team server.');
test.use({ actionTimeout: 20_000 });

const PART = '사진의 일부만 보았습니다. N으로 다음 부분을 보거나 0으로 전체 사진을 보십시오.';
const ORIGINAL = '원본을 보지 못했습니다. ‘다시 받기’를 누르면 원본을 다시 받습니다.';
const SETTLES =
  '불합격 의견 1건이 있는 이 사진을 합격으로 정리합니다. 사진을 다시 보고 양품이 확실할 때만 한 번 더 누르십시오.';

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

async function login(page: Page, username: string, password: string) {
  await page.goto('/');
  await page.getByLabel('로그인 아이디').fill(username);
  await page.getByLabel('비밀번호', { exact: true }).fill(password);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
}

/** 관리자가 만든 검사 담당자 계정으로 로그인한 화면 */
async function inspector(admin: Page) {
  const username = 'inspector-' + randomBytes(4).toString('hex');
  const temporary = 'harbour ' + randomBytes(10).toString('hex');
  const password = 'lantern ' + randomBytes(10).toString('hex');
  const user = await send(admin, '/api/session/users', 'POST', { username, password: temporary });
  expect(user.status).toBeLessThan(300);
  const context = await admin
    .context()
    .browser()!
    .newContext({
      baseURL: new URL(admin.url()).origin,
      ignoreHTTPSErrors: true,
      viewport: { width: 1366, height: 900 },
    });
  context.setDefaultTimeout(20_000);
  const page = await context.newPage();
  await login(page, username, temporary);
  await page.getByLabel('새 비밀번호', { exact: true }).fill(password);
  await page.getByLabel('새 비밀번호 확인').fill(password);
  await page.getByRole('button', { name: '비밀번호 바꾸기' }).click();
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  return { page, context, username, id: user.value.id as string };
}

/** 밝은 배경의 큰 부품 사진. 사진마다 바이트가 다르다. */
const photo = (n: number) =>
  png(
    2400,
    (x, y) => {
      if (x >= 40 + n * 24 && x < 52 + n * 24 && y >= 40 && y < 52) return [200, 202, 204];
      return x % 256 === 0 || y % 256 === 0 ? [216, 218, 216] : [226, 227, 225];
    },
    1800,
  );

test('이견을 합격으로 정리하는 안내는 일부만 보았거나 원본을 보지 못한 것도 말한다', async ({
  page,
}) => {
  test.setTimeout(600_000);
  const work = mkdtempSync(join(tmpdir(), 'stage-settle-'));
  await page.setViewportSize({ width: 1366, height: 768 });
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  const other = await inspector(page);
  try {
    const name = '정리 안내 ' + randomBytes(3).toString('hex');
    const { id } = (await send(page, '/projects', 'POST', { name, task: 'classification' })).value;
    const project = `/projects/${id}`;
    await page.goto(`/p/${id}/data`);
    const chooser = page.waitForEvent('filechooser');
    await page.getByRole('button', { name: '폴더 선택' }).click();
    await (await chooser).setFiles(writeFolder(join(work, 'train'), 8, ['OK', 'NG'], false, 2100));
    await expect(page.getByText(/사진 16장을 가져왔습니다/)).toBeVisible({ timeout: 60_000 });
    const training = await send(page, project + '/training', 'POST', { speed: 'fast' });
    await expect
      .poll(async () => (await send(page, `${project}/jobs/${training.value.id}`)).value?.state, {
        timeout: 300_000,
        intervals: [2_000],
      })
      .toBe('done');
    const model: string = (await send(page, project)).value.latestModelId;
    for (const [path, method, sent] of [
      ['/access/assignment', 'PUT', { userId: other.id, role: 'inspector' }],
      ['', 'PATCH', { reviewThreshold: 1 }],
    ] as const)
      expect((await send(page, project + path, method, sent)).status).toBe(200);

    const review = page.locator('.review');
    const form = page.getByRole('form', { name: '이견 정리' });
    const armed = form.locator('.decide-armed');
    const submit = form.getByRole('button', { name: '이견 정리 기록' });
    const again = form.getByRole('button', { name: '한 번 더 누르면 합격으로 정리' });
    /** 여는 안내를 닫지 않은 채로도 사진 전체, 안내 전체, 정리 단추가 스크롤하지 않고 함께 보인다 */
    const together = async () => {
      await expect(review.locator('.sight-note')).toHaveCount(1);
      for (const part of [review.locator('.review-image'), armed, again])
        await expect(part).toBeInViewport({ ratio: 0.98 });
      expect(await page.evaluate(() => window.scrollY)).toBe(0);
    };
    const enlarge = async () => {
      await review.locator('.zs-viewport').focus();
      await page.keyboard.press('Shift+0');
      await expect(review.locator('.zs')).toHaveAttribute('data-part-never-seen', 'true');
      await expect(submit).toBeEnabled();
    };

    for (const [n, size] of [
      { width: 1366, height: 768 },
      { width: 1920, height: 1080 },
      { width: 911, height: 512 },
      { width: 911, height: 412 },
    ].entries()) {
      const label = `${size.width}×${size.height}`;
      const sent = await upload(
        page,
        `${project}/models/${model}/inspections/upload`,
        `part-${n}.png`,
        photo(n).toString('base64'),
      );
      expect(sent.status).toBe(202);
      const run = `${project}/inspections/${sent.value.id}`;
      await expect
        .poll(async () => (await send(page, run)).value?.state, { timeout: 120_000 })
        .toMatch(/^(completed|needs_review)$/);
      const { policyRevision } = (await send(page, run)).value;
      const decision = run + '/photos/1/decision';
      const stored = async () => (await send(page, run + '/photos')).value.items[0];
      // 학습에 쓰는 기본 모델이 기계마다 달라, 재검 없이 판정한 사진일 수도 있다. 그때 사람의 불합격은 번복이다.
      const { verdict, confidence } = await stored();
      test.info().annotations.push({ type: 'model', description: `${verdict} ${confidence}` });
      const override = verdict !== 'REVIEW';
      const rejected = { decision: 'NG', revision: 0, policyRevision, override };
      const recorded = await send(other.page, decision, 'POST', rejected);
      expect(recorded.status, JSON.stringify(recorded.value)).toBe(200);
      const query = new URLSearchParams({ revision: '1', policyRevision });
      expect((await send(page, `${decision}?${query}`, 'DELETE')).status).toBe(200);
      expect((await stored()).settlement.toSettle).toBe(true);

      await page.setViewportSize(size);
      const open = async () => {
        await page.goto('/');
        await page.goto(`/p/${id}/operate/inspect/${sent.value.id}`);
        await page.locator('[data-inspection-row="1"]').getByRole('button').first().click();
        await page.locator('.review[data-confirm-photo]').waitFor();
        await form.getByRole('radio', { name: '합격', exact: true }).check();
        await form.getByLabel('정리 사유').fill('표면 얼룩으로 판단합니다.');
        await expect(submit).toBeEnabled();
      };

      await test.step(`${label}: 전체를 본 사진에는 정리의 문장만 있다`, async () => {
        await open();
        await submit.click();
        await expect(armed).toHaveText(SETTLES);
        await together();
      });

      await test.step(`${label}: 일부만 보았으면 그 말을 먼저 하고, 사진을 움직이면 처음부터다`, async () => {
        await open();
        await enlarge();
        await submit.click();
        await expect(armed).toHaveText(`${PART} ${SETTLES}`);
        await together();
        await review.locator('.zs-viewport').focus();
        await page.keyboard.press('n');
        await expect(armed).toHaveCount(0);
        await expect(submit).toBeVisible();
      });

      await test.step(`${label}: 원본도 받지 못했으면 한 안내에서 함께 말하고 두 번에 기록한다`, async () => {
        const tiles = /\/view\/\d+\/\d+\/\d+\.jpg/;
        await page.route(tiles, (route) => route.abort());
        await open();
        await enlarge();
        await expect(review.locator('.zs')).toHaveAttribute('data-original-not-seen', 'not-loaded');
        await submit.click();
        await expect(armed).toHaveText(`${PART} ${ORIGINAL} ${SETTLES}`);
        await together();
        expect((await stored()).settlement.toSettle).toBe(true);
        await expect(again).toBeEnabled();
        const answer = page.waitForResponse((r) => r.url().endsWith('/photos/1/settlement'));
        // 불합격 정리는 언제나 한 번에 기록한다.
        const reject = n % 2 === 1;
        if (reject) {
          await form.getByRole('radio', { name: '불합격', exact: true }).check();
          await expect(armed).toHaveCount(0);
          await submit.click();
        } else await again.click();
        const response = await answer;
        expect(response.status()).toBe(200);
        const told = response.request().postDataJSON();
        expect(told).toMatchObject({
          decision: reject ? 'NG' : 'OK',
          seen: {
            originalNotSeen: 'not-loaded',
            reasons: reject ? [] : ['part', 'original', 'judgement'],
          },
        });
        const kept = (await send(page, project + '/decisions?limit=50')).value.items.find(
          (row: { decisionId: string }) => row.decisionId === `${sent.value.id}-1`,
        );
        const entries: { seen?: unknown }[] = kept.overrideHistory;
        expect(entries.filter((entry) => entry.seen)).toEqual([
          expect.objectContaining({ seen: told.seen }),
        ]);
        await page.unroute(tiles);
      });
    }
  } finally {
    await other.context.close();
    rmSync(work, { recursive: true, force: true });
  }
});
