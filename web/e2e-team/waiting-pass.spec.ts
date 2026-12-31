import { expect, test, type Page } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { partImage, writeFolder } from '../e2e-http/images';

/**
 * 한 사람만 합격으로 판정한 사진은 두 번째 사람이 동의할 때까지 검사 표에서 재검이다 (배지와 낭독 문구 모두).
 * 첫 사람의 판정은 보조 문구로만 보인다. 되돌린 뒤에는 다시 판정해야 한다. 사진은 시험이 만든 합성 PNG다.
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

test('두 사람 확인을 기다리는 합격은 검사 표에서 재검이고, 두 번째 사람이 동의하면 합격이다', async ({
  page,
  browser,
}) => {
  test.setTimeout(600_000);
  const work = mkdtempSync(join(tmpdir(), 'waiting-pass-'));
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
      name: '대기 합격 표시 ' + randomBytes(3).toString('hex'),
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
      ['/review/settings', 'PUT', { secondCheckPercent: 100, secondCheckBlind: false }],
      ['', 'PATCH', { reviewThreshold: 1 }],
      // 운영 검사라야 합격을 내보내지 않는 이유가 있다. 비운영 검사의 결과는 어디에도 내보내지 않는다.
      [`/models/${modelId}/active`, 'PUT', { reason: '대기 합격 표시 확인' }],
    ] as const)
      expect((await send(page, project + path, method, body)).status).toBe(200);

    const image = partImage(3100, false).toString('base64');
    const sent = await upload(
      page,
      `${project}/models/${modelId}/inspections/upload`,
      'part.png',
      image,
    );
    expect(sent.status).toBe(202);
    const run = `${project}/inspections/${sent.value.id}`;
    await expect
      .poll(async () => (await send(page, run)).value?.state, { timeout: 120_000 })
      .toMatch(/^(completed|needs_review)$/);
    const policyRevision: string = (await send(page, run)).value.policyRevision;
    const decide = (decision: string, revision: number) =>
      send(page, `${run}/photos/1/decision`, 'POST', {
        decision,
        revision,
        policyRevision,
        override: revision > 0,
      });
    const unseen = await decide('OK', 0);
    expect([unseen.status, unseen.value.code]).toEqual([422, 'photo_not_shown']);
    await look(page, run + '/photos/1');
    expect((await decide('OK', 0)).status).toBe(200);

    const row = page.locator('[data-inspection-row="1"]');
    const shown = async (badge: string, spoken: RegExp) => {
      await page.goto(`/p/${id}/operate/inspect/${sent.value.id}`);
      await expect(row.locator('.vbadge')).toHaveText(badge);
      await expect(row.getByRole('button', { name: spoken })).toBeVisible();
    };
    const waiting = /part\.png, 재검 · 두 사람 확인 대기 · 확인$/;
    await test.step('첫 사람의 합격: 배지와 낭독 문구는 재검, 판정은 보조 문구', async () => {
      await shown('재검', waiting);
      await expect(row).toContainText('첫 판정: 합격');
      await expect(row).toContainText('두 번째 확인 대기');
      await expect(row).not.toContainText('합격으로 확정');
      await expect(row.locator('.vbadge.ok')).toHaveCount(0);
    });
    await test.step('검사 담당자의 표도 같다', async () => {
      await second.goto(`/p/${id}/operate/inspect/${sent.value.id}`);
      const other = second.locator('[data-inspection-row="1"]');
      await expect(other.locator('.vbadge')).toHaveText('재검');
    });
    await test.step('불합격으로 바꿨다가 되돌려도 앞선 합격은 되살아나지 않는다', async () => {
      expect((await decide('NG', 1)).status).toBe(200);
      await shown('불합격', /part\.png, 불합격 · 확인$/);
      const query = new URLSearchParams({ revision: '2', policyRevision });
      const undone = await send(page, `${run}/photos/1/decision?${query}`, 'DELETE');
      expect(undone.status).toBe(200);
      await shown('재검', /part\.png, 재검/);
      await expect(row).not.toContainText('두 번째 확인 대기');
    });
    await test.step('다시 판정한 합격은 두 번째 확인을 기다린다', async () => {
      const [photo] = (await send(page, run + '/photos')).value.items;
      expect((await decide('OK', photo.decisionRevision)).status).toBe(200);
      await shown('재검', waiting);
    });
    await test.step('두 번째 사람이 동의하면 합격이다', async () => {
      const items = (await send(second, project + '/review')).value.items as {
        id: string;
        kind: string;
      }[];
      const item = items.find((entry) => entry.kind === 'second')!.id;
      await look(second, run + '/photos/1');
      for (const action of ['claim', 'agree'])
        expect(
          (await send(second, project + '/review/actions', 'POST', { item, action })).status,
        ).toBe(200);
      // 더 물을 것이 없는 사진의 단추는 '보기'다.
      await shown('합격', /part\.png, 합격 · 보기$/);
      await second.goto(`/p/${id}/operate/inspect/${sent.value.id}`);
      await second.locator('[data-inspection-row="1"]').getByRole('button').first().click();
      await expect(second.locator('.decide-status')).toContainText(
        `이 판정에 동의했습니다 · ${username}.`,
      );
      const dir = process.env.MV_LOOK_DIR;
      if (dir) {
        const size = second.viewportSize()!;
        for (const [width, height] of [
          [1366, 768],
          [1920, 1080],
        ] as const) {
          await second.setViewportSize({ width, height });
          await second.waitForTimeout(250);
          await second.screenshot({ path: join(dir, `agreement-${width}.png`) });
        }
        await second.setViewportSize(size);
      }
    });
    await test.step('같은 사진이 다른 검사에서 불합격이면 합격은 재검이고, 당시 판정과 이유를 옆에 적는다', async () => {
      const again = await upload(
        page,
        `${project}/models/${modelId}/inspections/upload`,
        'part.png',
        image,
      );
      expect(again.status).toBe(202);
      const later = `${project}/inspections/${again.value.id}`;
      await expect
        .poll(async () => (await send(page, later)).value?.state, { timeout: 120_000 })
        .toMatch(/^(completed|needs_review)$/);
      const [asked] = (await send(page, later + '/photos')).value.items;
      expect([asked.verdict, asked.decision]).toEqual(['REVIEW', null]); // 사람의 합격은 이어받지 않는다
      const rejected = await send(page, later + '/photos/1/decision', 'POST', {
        decision: 'NG',
        revision: asked.decisionRevision,
        policyRevision: (await send(page, later)).value.policyRevision,
      });
      expect(rejected.status).toBe(200);
      await expect
        .poll(async () => {
          const [photo] = (await send(page, run + '/photos')).value.items;
          return [photo.verdict, photo.recordedVerdict, photo.returnedFor];
        })
        .toEqual(['REVIEW', 'OK', 'conflicting_decisions']);
      await page.goto(`/p/${id}/operate/inspect/${sent.value.id}`);
      await expect(row.locator('.vbadge')).toHaveText('재검');
      await expect(row.locator('.vbadge.ok')).toHaveCount(0);
      await expect(row).toContainText('당시 판정: 합격');
    });
    await test.step('두 번째 사람이 평소의 한 장씩 확인에서 내린 판정은 두 번째 의견으로 기록된다', async () => {
      const blind = { secondCheckPercent: 100, secondCheckBlind: true };
      expect((await send(page, project + '/review/settings', 'PUT', blind)).status).toBe(200);
      const inspected = async (seed: number) => {
        const data = partImage(seed, false).toString('base64');
        const path = `${project}/models/${modelId}/inspections/upload`;
        const added = await upload(page, path, `part-${seed}.png`, data);
        expect(added.status).toBe(202);
        const next = `${project}/inspections/${added.value.id}`;
        await expect
          .poll(async () => (await send(page, next)).value?.state, { timeout: 120_000 })
          .toMatch(/^(completed|needs_review)$/);
        return { next, policyRevision: (await send(page, next)).value.policyRevision as string };
      };
      const runs: string[] = [];
      for (const seed of [3200, 3300]) {
        const { next, policyRevision } = await inspected(seed);
        await look(page, next + '/photos/1');
        const first = await send(page, next + '/photos/1/decision', 'POST', {
          decision: 'OK',
          revision: 0,
          policyRevision,
        });
        expect(first.status).toBe(200);
        runs.push(next);
      }
      const answer = async (path: string, button: string, told = false) => {
        await second.goto(`/p/${id}/operate/inspect/${path.split('/').at(-1)}`);
        await second.locator('[data-inspection-row="1"]').getByRole('button').first().click();
        const review = second.locator('.review');
        // 이 사람에게는 평소의 재검이다: 앞선 판정이 있다는 말이 없다.
        if (!told) {
          await expect(review).not.toContainText('두 사람 확인');
          await expect(review).not.toContainText('작업자가 확인한 판정');
        }
        const recorded = second.waitForResponse(
          (r) => r.request().method() === 'POST' && r.url().endsWith('/photos/1/decision'),
        );
        const choice = review.getByRole('button', { name: button, exact: true });
        await expect(choice).toBeEnabled();
        await choice.click();
        // 모델의 의견과 다르면 한 번 더 누르게 한다.
        const armed = review.locator('.decide-armed');
        await Promise.race([recorded, armed.waitFor()]);
        if (await armed.isVisible()) await choice.click();
        expect((await recorded).status()).toBe(200);
        return (await send(page, path + '/photos')).value.items[0];
      };
      const agreed = await answer(runs[0]!, '합격으로 확정');
      // 모델의 판정(verdict)은 학습마다 다르다. 사람의 판정과 두 번째 확인의 결과를 본다.
      expect([agreed.decision, agreed.needsReview, agreed.secondCheck]).toEqual([
        'OK',
        false,
        'agreed',
      ]);
      const disputed = await answer(runs[1]!, '불합격으로 확정');
      expect([disputed.needsReview, disputed.disputedOpinion]).toEqual([true, 'NG']);
      const now = await send(page, runs[1]! + '/photos?current=true&verdict=REVIEW');
      expect(now.value.total).toBe(1);
      await expect(second.getByText('다른 의견으로 기록했습니다')).toBeVisible();
      // 화면은 한 가지만 말한다: 확정했다는 말도 되돌리기도 없다.
      await expect(second.getByText('확정해 서버에 기록했습니다')).toHaveCount(0);
      await expect(second.getByRole('button', { name: /확정 되돌리기/ })).toHaveCount(0);

      // 담당자가 자기 불합격을 이견 뒤에 합격으로 정리하면 다른 한 사람의 합격을 기다린다. 그 답은 같은 화면에서 한다.
      const settled = async (seed: number) => {
        const { next, policyRevision } = await inspected(seed);
        const photo = next + '/photos/1';
        const body = { revision: 0, policyRevision };
        const rejected = await send(page, photo + '/decision', 'POST', { ...body, decision: 'NG' });
        expect(rejected.status).toBe(200);
        const query = new URLSearchParams({ revision: '1', policyRevision });
        expect((await send(second, `${photo}/decision?${query}`, 'DELETE')).status).toBe(200);
        await look(page, photo);
        const outcome = await send(page, photo + '/settlement', 'POST', {
          ...body,
          revision: 2,
          decision: 'OK',
          reason: '두 판정을 함께 확인했습니다.',
        });
        expect(outcome.status).toBe(200);
        expect(outcome.value.secondCheck).toBe('pending');
        return next;
      };
      const passed = await answer(await settled(3400), '합격으로 확정');
      expect([passed.decision, passed.secondCheck]).toEqual(['OK', 'agreed']);

      // 두 번째 사람이 동의한 불합격을 첫 사람이 합격으로 바꾼 사진: 이견 정리는 합격이 남아 있고 불합격이 다른 의견이라고 말한다.
      const both = await inspected(3600);
      const first = async (decision: string, revision: number) =>
        send(page, both.next + '/photos/1/decision', 'POST', {
          decision,
          revision,
          policyRevision: both.policyRevision,
          override: revision > 0,
        });
      expect((await first('NG', 0)).status).toBe(200);
      const asked = (await send(second, project + '/review')).value.items as { id: string }[];
      const item = asked.find((entry) => entry.id.includes(both.next.split('/').at(-1)!))!.id;
      for (const body of [
        { item, action: 'claim' },
        { item, action: 'decide', verdict: 'NG' },
      ])
        expect((await send(second, project + '/review/actions', 'POST', body)).status).toBe(200);
      await look(page, both.next + '/photos/1');
      const changed = await first('OK', 1);
      expect([changed.status, changed.value.decision]).toEqual([200, 'REVIEW']);
      for (const [width, height] of [
        [1366, 768],
        [1920, 1080],
      ] as const) {
        await page.setViewportSize({ width, height });
        await page.goto(`/p/${id}/operate/inspect/${both.next.split('/').at(-1)}`);
        await page.locator('[data-inspection-row="1"]').getByRole('button').first().click();
        const said = page.getByText('먼저 기록한 의견은 합격, 다른 사람의 의견은 불합격입니다.');
        await said.scrollIntoViewIfNeeded();
        await expect(said).toBeVisible();
      }
      await page.setViewportSize({ width: 1366, height: 900 });
      const later = await settled(3500);
      // 정리한 담당자 자신에게는 확정 단추가 켜지지 않는다. 다른 담당자에게는 켜진다.
      await page.goto(`/p/${id}/operate/inspect/${later.split('/').at(-1)}`);
      await page.locator('[data-inspection-row="1"]').getByRole('button').first().click();
      const own = page.locator('.review');
      await expect(own.locator('.decide-saved')).toBeVisible();
      await expect(own.getByRole('button', { name: '합격으로 확정', exact: true })).toBeDisabled();
      const role = { userId: user.value.id, role: 'manager' };
      expect((await send(page, project + '/access/assignment', 'PUT', role)).status).toBe(200);
      const refused = await answer(later, '불합격으로 확정', true);
      expect(refused.decision).toBe('NG');
      await test.step('번호가 같은 다른 검사로 넘어가도 저장 중인 답과 저장한 답의 검사를 밝힌다', async () => {
        // 앞에서 같은 사진을 다시 검사해 불합격으로 판정한 한 장과, 새 검사의 한 장.
        const extra = await inspected(3700);
        const rejected = await send(page, extra.next + '/photos/1/decision', 'POST', {
          decision: 'NG',
          revision: 0,
          policyRevision: extra.policyRevision,
        });
        expect(rejected.status).toBe(200);
        await second.goto('/');
        const rejects = second.getByRole('region', { name: '불합격 두 번째 확인' });
        await rejects.getByRole('button', { name: /맡고 확인 시작/ }).click();
        const choice = second.locator('.check-panel').getByRole('button', { name: /불합격/ });
        await expect(choice).toBeEnabled();
        const from = new URL(second.url()).pathname;
        await expect(second.locator('.review h2 .mono')).toHaveText('No. 1');
        let release!: () => void;
        const pending = new Promise<void>((resolve) => (release = resolve));
        await second.route('**/review/actions', async (route) => {
          if (route.request().postDataJSON().action === 'decide') await pending;
          await route.continue();
        });
        const line = second.locator('.check-last span').first();
        try {
          await choice.click();
          await expect(second).toHaveURL(
            (url) => url.pathname.startsWith(`/p/${id}/operate/inspect/`) && url.pathname !== from,
          );
          await expect(second.locator('.review h2 .mono')).toHaveText('No. 1');
          await expect(line).toHaveText('다른 검사의 No. 1 · 답을 저장하는 중입니다');
        } finally {
          release();
        }
        await expect(line).toHaveText('다른 검사의 No. 1 · 불합격으로 기록했습니다');
        await second.unroute('**/review/actions');
      });
    });
  } finally {
    await ctx.close();
    rmSync(work, { recursive: true, force: true });
  }
});
