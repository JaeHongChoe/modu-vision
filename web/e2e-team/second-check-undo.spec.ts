import { expect, test, type Page } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { confirmKey } from '../e2e/confirm';
import { partImage, writeFolder } from '../e2e-http/images';

/**
 * 부품이 나가기 전의 마지막 누름도 첫 확정처럼 보호한다: 검사 담당자 두 사람과 관리자가 실제 팀 서버에서 걷는다.
 * 첫 확정, 한 번 더 누르는 두 번째 확인, 방금 기록한 답 한 줄, 되돌리기, 이견, 앞선 불합격을 알리는 문장, 본인의
 * 앞선 판정, 다른 사람이 맡은 사진의 정리 거부, 한 번 더 누르는 합격 정리와 그 되돌리기까지다. 사진은 시험이 만든
 * 합성 PNG다.
 */
test.skip(!process.env.MV_TEAM_TEST_PASSWORD, 'Requires an isolated team server.');
// 한 동작이 끝없이 기다리면 10분 뒤에야 실패하고 이유를 알 수 없다.
test.use({ viewport: { width: 1366, height: 900 }, actionTimeout: 20_000 });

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

/** 사진을 화면에서 여는 것과 같게 받아 본다. 합격은 이 계정이 사진을 열어 본 뒤에만 기록된다. */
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

const OWN_PASS = '앞서 직접 합격으로 판정하신 사진입니다.';
const BEFORE = '이 사진은 앞서 불합격으로 판정된 적이 있습니다.';

test('두 번째 확인과 이견 정리의 합격은 한 번 더 묻고, 기록한 답을 알리고, 되돌릴 수 있다', async ({
  page,
}) => {
  test.setTimeout(600_000);
  const work = mkdtempSync(join(tmpdir(), 'second-check-undo-'));
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  const one = await inspector(page);
  const two = await inspector(page);
  try {
    const name = '두 번째 확인 되돌리기 ' + randomBytes(3).toString('hex');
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
    for (const [path, method, body] of [
      ['/access/assignment', 'PUT', { userId: one.id, role: 'inspector' }],
      ['/access/assignment', 'PUT', { userId: two.id, role: 'inspector' }],
      // 첫 의견을 표시하는 확인(동의 A·다른 의견 D)을 걷는다. 표시하지 않는 확인은 e2e/second-check.spec.ts가 걷는다.
      ['/review/settings', 'PUT', { secondCheckPercent: 100, secondCheckBlind: false }],
      ['', 'PATCH', { reviewThreshold: 1 }],
      [`/models/${modelId}/active`, 'PUT', { reason: '두 번째 확인 되돌리기 확인' }],
    ] as const)
      expect((await send(page, project + path, method, body)).status).toBe(200);

    /** 사진 한 장을 검사한다: 검사마다 사진 번호는 1이다 */
    const inspect = async (seed: number) => {
      const sent = await upload(
        page,
        `${project}/models/${modelId}/inspections/upload`,
        `part-${seed}.png`,
        partImage(seed, false).toString('base64'),
      );
      expect(sent.status).toBe(202);
      const run = `${project}/inspections/${sent.value.id}`;
      await expect
        .poll(async () => (await send(page, run)).value?.state, { timeout: 120_000 })
        .toMatch(/^(completed|needs_review)$/);
      const policyRevision: string = (await send(page, run)).value.policyRevision;
      return { id: sent.value.id as string, run, policyRevision };
    };
    const stored = async (run: string, as = page) =>
      (await send(as, run + '/photos')).value.items[0];
    const first = await inspect(3100);
    const other = await inspect(3200);

    /** 검사 표에서 사진을 연다 */
    const openPhoto = async (as: Page, run: string) => {
      // 마친 확인의 화면은 새로 고쳐도 남는다. 같은 주소를 바로 열면 새로 고침이 되므로 오늘 화면을 거친다.
      await as.goto('/');
      await as.goto(`/p/${id}/operate/inspect/${run}`);
      await as.locator('[data-inspection-row="1"]').getByRole('button').first().click();
      const review = as.locator('.review');
      await expect(review.locator('h2 .mono')).toBeVisible();
      return review;
    };

    await test.step('첫 사람: 앞서 불합격이던 사진의 합격은 한 번 더 누른다', async () => {
      const decision = first.run + '/photos/1/decision';
      const { policyRevision } = first;
      const rejected = await send(one.page, decision, 'POST', {
        decision: 'NG',
        revision: 0,
        policyRevision,
      });
      expect(rejected.status).toBe(200);
      const query = new URLSearchParams({ revision: '1', policyRevision });
      expect((await send(one.page, `${decision}?${query}`, 'DELETE')).status).toBe(200);
      const review = await openPhoto(one.page, first.id);
      await expect(review.getByText(BEFORE)).toBeVisible();
      const pass = review.getByRole('button', { name: '합격으로 확정', exact: true });
      await expect(pass).toBeEnabled();
      await pass.click();
      await expect(review.locator('.decide-armed')).toBeVisible();
      expect((await stored(first.run)).decision).toBeNull();
      const recorded = one.page.waitForResponse(
        (r) => r.request().method() === 'POST' && r.url().endsWith('/photos/1/decision'),
      );
      // 확정한 줄 옆의 두 사람 확인 안내가 바뀔 때마다 적어 둔다: 한번 보인 상태가 다른 문구로 바뀌었다 돌아오지 않는다.
      await one.page.evaluate(() => {
        const seen: string[] = ((globalThis as unknown as { seen: string[] }).seen = []);
        new MutationObserver(() => {
          const text = document.querySelector('.decide-saved + .muted')?.textContent;
          if (text && text !== seen.at(-1)) seen.push(text);
        }).observe(document.body, { childList: true, subtree: true, characterData: true });
      });
      await confirmKey(one.page, 'Enter');
      expect((await recorded).status()).toBe(200);
      const waits = await stored(first.run);
      expect([waits.decision, waits.secondCheck]).toEqual(['REVIEW', 'pending']);
      const status = review.locator('.decide-status');
      await expect(status).toContainText(
        `합격 의견을 냈습니다 · 두 번째 확인을 기다립니다 · ${one.username} · `,
      );
      await expect(status).not.toContainText('확정함');
      await one.page.waitForTimeout(3_000); // 검사의 수를 다시 읽고 이 사진을 다시 대조하는 동안
      expect(
        await one.page.evaluate(() => (globalThis as unknown as { seen: string[] }).seen),
      ).toEqual([
        '두 사람 확인 대기 · 직접 합격으로 확정한 사진입니다. 두 번째 확인은 다른 사람이 해야 하므로 여기에서 다시 확정할 수 없습니다. 바꾸려면 확정 되돌리기(Z)를 누르십시오.',
      ]);
      // 둘째 사진은 앞선 판정이 없는 합격이다.
      await look(one.page, other.run + '/photos/1');
      const passed = await send(one.page, other.run + '/photos/1/decision', 'POST', {
        decision: 'OK',
        revision: 0,
        policyRevision: other.policyRevision,
      });
      expect(passed.status).toBe(200);
    });

    const answers: string[] = [];
    two.page.on('request', (request) => {
      if (!/\/review\/actions$/.test(request.url())) return;
      const { action } = request.postDataJSON() as { action: string };
      if (action === 'agree' || action === 'disagree') answers.push(action);
    });
    const line = two.page.locator('.review-last');
    const agree = two.page.getByRole('button', { name: /판정에 동의/ });
    const path = () => new URL(two.page.url()).pathname;
    const file = two.page.locator('.review-side .name');
    /** 동의를 누른다. 한 번 더 물으면 다시 누른다. */
    const agreed = async () => {
      const before = answers.length;
      // 두 사진의 번호가 모두 1이라 앞 사진의 줄과 구별되지 않는다. 서버가 이 답을 기록했다고 할 때까지 기다린다.
      const recorded = two.page.waitForResponse(
        (r) =>
          /\/review\/actions$/.test(r.url()) &&
          (r.request().postDataJSON() as { action: string }).action === 'agree',
        { timeout: 40_000 },
      );
      await expect(agree).toBeEnabled();
      await confirmKey(two.page, 'a');
      const armed = two.page.locator('.decide-armed');
      await expect
        .poll(async () => (await armed.isVisible()) || answers.length > before)
        .toBe(true);
      const asked = answers.length === before;
      if (asked) {
        await expect(agree).toBeEnabled();
        await confirmKey(two.page, 'Enter');
      }
      expect((await recorded).status()).toBe(200);
      await expect(two.page.getByText('기록하는 중…')).toHaveCount(0);
      await expect(line.getByRole('button', { name: /되돌리기/ })).toBeEnabled();
      expect(answers.length).toBe(before + 1);
      return asked;
    };

    await test.step('두 번째 사람: 앞서 불합격이던 사진의 동의는 한 번으로 기록되지 않는다', async () => {
      await two.page.goto('/');
      await two.page
        .locator('.queue-row', { hasText: name })
        .filter({ hasText: '두 사람 확인' })
        .getByRole('button', { name: /맡고 확인 시작/ })
        .click();
      await expect(agree).toBeEnabled();
      // 어느 사진이 먼저 열리든 앞선 불합격이 있는 사진까지 간다.
      if ((await file.innerText()) !== 'part-3100.png') {
        await agreed();
        await expect(file).toHaveText('part-3100.png');
      }
      await expect(two.page.getByText(BEFORE)).toBeVisible();
      expect(await agreed()).toBe(true);
      await expect(line).toContainText('No. 1 · 동의로 기록했습니다');
      const done = await stored(first.run);
      // verdict는 모델의 판정이라 학습마다 다르다. 사람의 판정은 decision이다.
      expect([done.decision, done.secondCheck]).toEqual(['OK', 'agreed']);
    });

    await test.step('Z로 되돌리면 그 사진이 다시 열리고, 첫 합격은 되돌리기 전처럼 기다린다', async () => {
      const undone = two.page.waitForResponse((r) => r.request().method() === 'DELETE');
      await two.page.locator('.review').click({ position: { x: 5, y: 5 } });
      await two.page.keyboard.press('z');
      const response = await undone;
      expect(response.status()).toBe(200);
      expect(response.url()).toContain(`/inspections/${first.id}/photos/1/decision`);
      await expect(two.page.getByText(/방금 기록한 판정을 되돌렸습니다/)).toBeVisible();
      await expect(two.page.getByText(BEFORE)).toBeVisible();
      await expect(agree).toBeEnabled();
      expect(path()).toContain(id);
      const waits = await stored(first.run);
      expect([waits.decision, waits.secondCheck]).toEqual(['REVIEW', 'pending']);
    });

    await test.step('다른 의견은 한 번으로 기록되고 이견이 남는다', async () => {
      const before = answers.length;
      await confirmKey(two.page, 'd');
      await expect(line).toContainText('No. 1 · 다른 의견으로 기록했습니다');
      expect(answers.slice(before)).toEqual(['disagree']);
      const disputed = await stored(first.run);
      expect([disputed.verdict, disputed.settlement.toSettle]).toEqual(['REVIEW', true]);
      // 앞선 불합격이 있는 사진이 먼저 열렸으면 다른 사진이 아직 남아 이어서 열린다. 그 사진도 마친다.
      if ((await stored(other.run)).secondCheck === 'pending') {
        await expect(file).toHaveText('part-3200.png');
        await agreed();
      }
      expect((await stored(other.run)).secondCheck).toBe('agreed');
      await expect(two.page.getByRole('button', { name: '오늘 화면 열기' })).toBeVisible();
    });

    await test.step('다시 연 사진은 본인의 앞선 판정만 말한다', async () => {
      const mine = await openPhoto(one.page, first.id);
      await expect(mine.getByText(OWN_PASS)).toBeVisible();
      await expect(mine.getByText(BEFORE)).toBeVisible();
      const theirs = await openPhoto(two.page, first.id);
      // ‘다른 의견’은 불합격이라고 말한 것이 아니다. 본인의 판정이라고 하지 않고, 앞선 불합격이 있었다고만 한다.
      await expect(theirs.getByText(BEFORE)).toBeVisible();
      await expect(theirs.getByText(/앞서 직접/)).toHaveCount(0);
      const lead = await openPhoto(page, first.id);
      await expect(lead.getByText(BEFORE)).toBeVisible();
      await expect(lead.getByText(/앞서 직접/)).toHaveCount(0);
    });

    await test.step('동의한 본인에게만 본인의 동의라고 말한다', async () => {
      const said = async (as: Page) =>
        (await openPhoto(as, other.id)).locator('.decide-status').filter({ hasText: '확정함' });
      await expect(await said(two.page)).toContainText(`이 판정에 동의했습니다 · ${two.username}`);
      for (const reader of [one.page, page]) {
        const status = await said(reader);
        await expect(status).toContainText('다른 사람이 이 판정에 동의했습니다.');
        await expect(status).toContainText(`확정함: 합격 · ${one.username}`);
        await expect(status).not.toContainText(two.username);
      }
    });

    const item = `blocked/${first.id}-1`; // 의견이 갈려 다시 기다리는 재검의 번호
    const form = page.getByRole('form', { name: '이견 정리' });
    await test.step('다른 사람이 맡은 동안에는 정리할 수 없다: 화면도 서버도 받지 않는다', async () => {
      const act = (action: string) =>
        send(two.page, project + '/review/actions', 'POST', { item, action });
      expect((await act('claim')).status).toBe(200);
      const review = await openPhoto(page, first.id);
      await expect(
        review.getByText(
          /다른 사람이 맡아 확인하는 사진이어서 늦어도 .+까지는 이견을 정리할 수 없으며/,
        ),
      ).toBeVisible();
      await expect(form).toHaveCount(0);
      const row = await stored(first.run);
      const refused = await send(page, first.run + '/photos/1/settlement', 'POST', {
        decision: 'NG',
        reason: '맡은 사진 정리',
        revision: row.decisionRevision,
        policyRevision: first.policyRevision,
      });
      expect([refused.status, refused.value.code]).toEqual([409, 'claimed']);
      expect((await act('release')).status).toBe(200);
    });

    await test.step('합격 정리는 불합격 의견의 수를 말하고 한 번 더 누를 때 기록한다', async () => {
      const review = await openPhoto(page, first.id);
      const settlements: { decision: string; visibleMs?: number }[] = [];
      page.on('request', (request) => {
        if (request.method() === 'POST' && request.url().endsWith('/settlement'))
          settlements.push(request.postDataJSON());
      });
      await form.getByRole('radio', { name: '합격', exact: true }).check();
      await form.getByLabel('정리 사유').fill('표면 얼룩으로 판단합니다.');
      const submit = form.getByRole('button', { name: '이견 정리 기록' });
      await expect(submit).toBeEnabled();
      await submit.click();
      await expect(form.locator('.decide-armed')).toContainText('불합격 의견 1건이 있는 이 사진을');
      expect(settlements).toEqual([]);
      const again = form.getByRole('button', { name: '한 번 더 누르면 합격으로 정리' });
      await expect(again).toBeEnabled();
      await again.click();
      await expect(review.getByRole('heading', { name: '마지막 이견 정리' })).toBeVisible();
      expect(settlements.map((one) => one.decision)).toEqual(['OK']);
      expect(settlements[0]!.visibleMs).toBeGreaterThanOrEqual(400);
      // 정리한 사람의 되돌리기: 직후의 Z가 이 정리를 되돌리고 사진은 다시 정리를 기다린다.
      await expect(form).toHaveCount(0);
      const undone = page.waitForResponse((r) => r.request().method() === 'DELETE');
      await page.keyboard.press('z');
      expect((await undone).status()).toBe(200);
      await expect(page.getByText(/이견 정리를 되돌렸습니다/).first()).toBeVisible();
      await expect(form).toBeVisible();
      const left = await stored(first.run);
      expect([left.verdict, left.settlement.toSettle]).toEqual(['REVIEW', true]);
    });

    await test.step('한 장뿐인 재검을 정리한 뒤 재검 목록이 먼저 비어도 Z로 되돌린다', async () => {
      const review = await openPhoto(page, first.id);
      await form.getByRole('radio', { name: '불합격', exact: true }).check();
      await form.getByLabel('정리 사유').fill('가장자리 결함을 확인했습니다.');
      await form.getByRole('button', { name: '이견 정리 기록' }).click();
      const last = review.getByRole('heading', { name: '마지막 이견 정리' });
      await expect(form).toHaveCount(0);
      await expect(last).toBeVisible();
      expect((await stored(first.run)).decision).toBe('NG');

      // 다시 연결했을 때의 두 목록을 실제 서버에서 따로 받는다. 불합격만 늦게 돌려준다.
      const list = (verdict: string) => (url: URL) =>
        url.pathname.endsWith(first.run + '/photos') && url.searchParams.get('verdict') === verdict;
      const rejected = list('NG');
      let release = () => {};
      const wait = new Promise<void>((resolve) => (release = resolve));
      await page.route(rejected, async (route) => {
        await wait;
        await route.fallback();
      });
      const empty = page.waitForResponse((r) => list('REVIEW')(new URL(r.url())));
      const filled = page.waitForResponse((r) => rejected(new URL(r.url())));
      try {
        await page.evaluate(() => window.dispatchEvent(new Event('offline')));
        await page.evaluate(() => window.dispatchEvent(new Event('online')));
        expect((await (await empty).json()).items).toEqual([]);
        await page.waitForTimeout(300);
        await expect(last).toBeVisible();
      } finally {
        release();
      }
      expect((await (await filled).json()).items).toHaveLength(1);
      await page.unroute(rejected);
      await expect(last).toBeVisible();
      const undo = page.waitForResponse(
        (r) => r.request().method() === 'DELETE' && r.url().includes('/photos/1/decision'),
      );
      await page.keyboard.press('z');
      expect((await undo).status()).toBe(200);
      await expect(form).toBeVisible();
      expect((await stored(first.run)).verdict).toBe('REVIEW');
    });

    await test.step('다른 의견을 되돌리면 그 사진이 재검으로 다시 열리고, 그 사실을 한 문장으로 말한다', async () => {
      const third = await inspect(3300);
      await look(one.page, third.run + '/photos/1');
      const passed = await send(one.page, third.run + '/photos/1/decision', 'POST', {
        decision: 'OK',
        revision: 0,
        policyRevision: third.policyRevision,
      });
      expect(passed.status).toBe(200);
      await two.page.goto('/');
      await two.page
        .locator('.queue-row', { hasText: name })
        .filter({ hasText: '두 사람 확인' })
        .getByRole('button', { name: /맡고 확인 시작/ })
        .click();
      await expect(agree).toBeEnabled();
      await confirmKey(two.page, 'd');
      await expect(line).toContainText('No. 1 · 다른 의견으로 기록했습니다');
      await expect(two.page.getByRole('button', { name: '오늘 화면 열기' })).toBeVisible();
      await two.page.keyboard.press('z');
      const review = two.page.locator('.review');
      await expect(review).toContainText(
        'No. 1 · 방금 기록한 불합격 의견을 되돌렸습니다. 이 사진은 재검으로 남아 있으며, 합격으로 확정하면 다른 사람의 확인이 한 번 더 필요합니다.',
      );
      await expect(
        review.getByRole('button', { name: '불합격으로 확정', exact: true }),
      ).toBeEnabled();
      const left = await stored(third.run);
      expect([left.decision, left.verdict, left.returnedFor]).toEqual([
        null,
        'REVIEW',
        'decision_undone',
      ]);
    });
  } finally {
    await one.context.close();
    await two.context.close();
    rmSync(work, { recursive: true, force: true });
  }
});
