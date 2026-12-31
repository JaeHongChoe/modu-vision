import { expect, test, type Page } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { confirmKey } from '../e2e/confirm';
import { partImage, writeFolder } from '../e2e-http/images';

/**
 * 팀 서버의 두 사람 확인(검사 사진): 관리자가 재검 세 장을 확정하고, 검사 담당자가 오늘에서 한 번 맡으면
 * 동의(A)·다른 의견(D)마다 다음 두 사람 확인을 맡아 바로 연다. 첫 확인의 단추·위치는 보이지 않고,
 * 다 보면 오늘로 돌아간다. 다른 의견을 낸 사진은 이견이 있는 사진으로 남는다. 사진은 시험이 만든 합성 PNG이고,
 * 학습은 CPU에서도 몇 분 안에 끝나는 작은 합격·불합격 분류다.
 */
test.skip(!process.env.MV_TEAM_TEST_PASSWORD, 'Requires an isolated team server.');
test.use({ viewport: { width: 1366, height: 900 } });

const homeSummary = (url: URL) => url.pathname === '/api/v2/home';
const preparing = '이전 결정 기록을 정리하는 중입니다. 잠시 후 자동으로 다시 확인합니다.';
const refusal = {
  status: 503,
  json: { code: 'records_preparing', message: '이전 결정 기록을 정리하는 중입니다.' },
};

async function look(page: Page, name: string) {
  const dir = process.env.MV_LOOK_DIR;
  if (!dir) return;
  const size = page.viewportSize()!;
  for (const [width, height] of [
    [1366, 768],
    [1920, 1080],
  ] as const) {
    await page.setViewportSize({ width, height });
    await page.waitForTimeout(250);
    await page.screenshot({ path: join(dir, `${name}-${width}.png`) });
  }
  await page.setViewportSize(size);
}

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

test('두 사람 확인: 검사 사진을 단축키로 한 장씩 이어서 확인하고, 다 보면 오늘로 돌아간다', async ({
  page,
  browser,
}) => {
  test.setTimeout(900_000);
  const work = mkdtempSync(join(tmpdir(), 'second-check-'));
  const errors: string[] = [];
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
  const second = await ctx.newPage();
  // 순번은 사진을 다 그리기 전에도 보인다. 해당 사진의 확정 단추가 켜진 뒤 단축키를 누른다.
  const pressDecision = async (key: 'a' | 'd') => {
    const name = key === 'a' ? '판정에 동의' : '다른 의견';
    await expect(second.getByRole('button', { name })).toBeEnabled();
    await confirmKey(second, key);
  };
  second.on('pageerror', (e) => errors.push(e.message));
  await login(second, username, temporary);
  // 방금 로그인할 때 입력한 임시 비밀번호는 다시 묻지 않는다
  await expect(second.getByLabel('임시 비밀번호')).toHaveCount(0);
  await second.getByLabel('새 비밀번호', { exact: true }).fill(password);
  await second.getByLabel('새 비밀번호 확인').fill(password);
  await second.getByRole('button', { name: '비밀번호 바꾸기' }).click();
  await expect(second.getByRole('heading', { name: '오늘' })).toBeVisible();

  try {
    // 관리자: 합격·불합격 분류 프로젝트에 사진 16장(폴더 이름이 이름표), 빠른 학습
    const name = '연속 확인 시험 ' + randomBytes(3).toString('hex');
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
    // 이 시험은 첫 의견을 표시하는 확인(동의·다른 의견)을 걷는다. 표시하지 않는 확인(처음 설정)은
    // e2e/second-check.spec.ts와 서버 시험(test_review_pace_2026_12_20)이 확인한다.
    expect(
      (
        await send(page, project + '/review/settings', 'PUT', {
          secondCheckPercent: 100,
          secondCheckBlind: false,
        })
      ).status,
    ).toBe(200);

    // 16장으로 빠르게 학습한 모델의 확신도는 학습마다 달라서(51~74%), 판정 기준 60%를 넘는 불합격이 많으면
    // 재검이 세 장보다 적게 나온다. 판정 기준을 100%로 올려 모델의 우연한 결과와 무관하게 모두 재검으로 보낸다.
    expect((await send(page, project, 'PATCH', { reviewThreshold: 1 })).status).toBe(200);

    // 사진 12장을 검사하고, 관리자가 재검 세 장을 불합격으로 확정한다 (첫 확인)
    const files = Array.from({ length: 12 }, (_, i) => ({
      name: `check-${String(i).padStart(2, '0')}.png`,
      buffer: partImage(3000 + i, i % 3 === 0),
    }));
    const endpoint = `${project}/models/${modelId}/inspections/upload`;
    const upload = await post(page, endpoint, files);
    expect(upload.status).toBe(202);
    const run = `${project}/inspections/${upload.value.id}`;
    await expect
      .poll(async () => (await send(page, run)).value?.state, { timeout: 300_000 })
      .toMatch(/^(completed|needs_review)$/);
    const summary = (await send(page, run)).value;
    const held = (await send(page, run + '/photos?verdict=REVIEW')).value.items as {
      id: number;
      name: string;
      verdict: string;
      decision?: string | null;
      decisionRevision: number;
    }[];
    expect(held.length).toBeGreaterThanOrEqual(3);
    await test.step('검사자는 작업자와 같은 사진부터 확인하고 1366×768에서 사진 전체를 본다', async () => {
      const list = `/p/${id}/operate/inspect`;
      const number = `검사 번호 ${upload.value.id.slice(0, 6)}`;
      await page.goto(list);
      const managerRow = page
        .locator('.inspector-runs tbody tr')
        .filter({ hasText: '올린 사진 12장' });
      await expect(managerRow).toContainText(number);
      await managerRow.getByRole('link', { name: new RegExp(`열기 · ${number}`) }).click();
      await expect(page.locator('.inspection .eyebrow').first()).toContainText(number);
      await page.getByRole('button', { name: '확인 시작', exact: true }).click();
      const first = await page.locator('.review h2 .mono').innerText();
      await second.setViewportSize({ width: 1366, height: 768 });
      await second.goto(list);
      const row = second.getByRole('row').filter({ hasText: '올린 사진 12장' });
      await expect(row).toContainText('12 / 12장');
      await expect(row).toContainText('완료');
      await expect(row.getByRole('rowheader')).toContainText(number);
      const open = row.getByRole('link', { name: `열기 · ${number}`, exact: true });
      await expect(open).toHaveText('열기');
      await open.click();
      await expect(second.locator('.page-head')).toContainText(number);
      const operation = second.getByRole('button', { name: '운영', exact: true });
      await expect(operation).toHaveAttribute('aria-current', 'step');
      await expect(operation).toBeEnabled();
      await expect(second.getByRole('link', { name: '검사', exact: true })).toHaveAttribute(
        'aria-current',
        'page',
      );
      await expect(second.getByRole('button', { name: '검사 시작', exact: true })).toHaveCount(0);
      await expect(second.getByRole('columnheader', { name: '상태와 사유' })).toBeVisible();
      await expect(second.getByRole('cell', { name: /^확인 대기(?: · |$)/ }).first()).toBeVisible();
      const source = new RegExp(`/photos/${Number(first.replace(/[^0-9]/g, ''))}/view/base[.]jpg`);
      const pass = second.getByRole('button', { name: '합격으로 확정', exact: true });
      const fail = second.getByRole('button', { name: '불합격으로 확정', exact: true });
      const choices: string[] = [];
      second.on('request', (request) => {
        if (request.method() === 'POST' && new URL(request.url()).pathname.endsWith('/decision'))
          choices.push(request.method());
      });
      let endLoad!: () => void;
      const blocked = new Promise<void>((resolve) => {
        endLoad = resolve;
      });
      await second.route(source, async (route) => {
        await blocked;
        await route.abort();
      });
      await second.getByRole('button', { name: '확인 시작', exact: true }).click();
      const heading = second.locator('.review h2 .mono');
      await expect(heading).toHaveText(first);
      await expect(second.getByText('사진을 불러오는 중…')).toBeVisible();
      for (const phase of ['loading', 'failed']) {
        if (phase === 'failed') {
          endLoad();
          await expect(
            second.getByText(/사진을 확인하기 전에는 판정을 확정할 수 없습니다/),
          ).toBeVisible();
        }
        await expect(pass).toBeDisabled();
        await expect(fail).toBeDisabled();
        for (const key of ['p', 'p', 'f']) await second.keyboard.press(key);
        await expect(heading).toHaveText(first);
        expect(choices).toEqual([]);
      }
      await second.unroute(source);
      await second.getByRole('button', { name: '다시 시도', exact: true }).click();
      await expect(pass).toBeEnabled();
      await expect(fail).toBeEnabled();
      await expect(heading).toHaveText(first);
      await expect(second.locator('.review .zs-viewport')).toBeInViewport({ ratio: 1 });
      await expect(
        second.getByRole('button', { name: '합격으로 확정', exact: true }),
      ).toBeInViewport({ ratio: 1 });
      // 화면을 열어 둔 사이에 다른 사람이 맡아도 사진, 단추, 단축키가 같은 상태로 바뀐다.
      const pid = Number(first.replace(/[^0-9]/g, ''));
      const item = `inspection/${upload.value.id}-${pid}`;
      const actions = project + '/review/actions';
      expect((await send(page, actions, 'POST', { item, action: 'claim' })).status).toBe(200);
      expect((await send(page, run)).value.reviewClaims).toEqual({ [pid]: 'mine' });
      expect((await send(second, run)).value.reviewClaims).toEqual({ [pid]: 'other' });
      const locked = second.getByText(/다른 사람이 맡은 사진입니다/);
      await expect(locked).toBeInViewport({ timeout: 25_000 });
      await expect(pass).toBeDisabled();
      await expect(fail).toBeDisabled();
      for (const key of ['p', 'p', 'f']) await second.keyboard.press(key);
      await expect(heading).toHaveText(first);
      expect(choices).toEqual([]);
      await second.getByRole('button', { name: '목록으로', exact: true }).click();
      const assigned = second.locator(`[data-inspection-row="${pid}"]`);
      await expect(assigned).toContainText('다른 사람이 맡음');
      await second.getByRole('button', { name: '확인 시작', exact: true }).click();
      await expect(heading).toBeVisible();
      await expect(heading).not.toHaveText(first);
      await expect(second.getByRole('group', { name: '사진 넘기기' })).toContainText('전체');
      await second.getByRole('button', { name: '목록으로', exact: true }).click();
      await assigned.getByRole('button').click();
      await expect(heading).toHaveText(first);
      await expect(locked).toBeVisible();
      expect((await send(page, actions, 'POST', { item, action: 'release' })).status).toBe(200);
      await expect(locked).toHaveCount(0, { timeout: 25_000 });
      await expect(pass).toBeEnabled();
      await expect(fail).toBeEnabled();
      // 전체 요약만 바뀌지 않고, 보고 있는 사진도 확정과 되돌리기를 따른다.
      const original = held.find((entry) => entry.id === pid)!;
      const decisionUrl = `${run}/photos/${pid}/decision`;
      const changes = /\/photos\?[^#]*changedAfter=/;
      await second.route(changes, (route) => route.abort());
      const saved = await send(page, decisionUrl, 'POST', {
        decision: 'NG',
        revision: original.decisionRevision,
        policyRevision: summary.policyRevision,
      });
      expect(saved.status).toBe(200);
      await expect(second.getByText(/변경된 판정을 불러오지 못해/)).toBeVisible({
        timeout: 28_000,
      });
      await expect(second.locator('.review-remaining')).toHaveCount(0);
      await expect(pass).toBeDisabled();
      await expect(fail).toBeDisabled();
      await second.keyboard.press('f');
      await expect(heading).toHaveText(first);
      expect(choices).toEqual([]);
      await second.unroute(changes);
      await expect(second.locator('.review .decide-saved')).toContainText('불합격', {
        timeout: 25_000,
      });
      await expect(second.locator('.review .decide-status')).not.toContainText('최종입니다');
      await expect(second.locator('.review .decide-status')).toContainText('두 사람 확인');
      await expect(heading).toHaveText(first);
      await expect(pass).toBeDisabled();
      await expect(fail).toBeDisabled();
      const undone = await send(
        page,
        decisionUrl +
          '?' +
          new URLSearchParams({
            revision: String(saved.value.decisionRevision),
            policyRevision: summary.policyRevision,
          }),
        'DELETE',
      );
      expect(undone.status).toBe(200);
      original.decisionRevision = undone.value.decisionRevision;
      await expect(fail).toBeEnabled({ timeout: 25_000 });
      await expect(pass).toBeEnabled();
      await expect(heading).toHaveText(first);
      expect(choices).toEqual([]);
      await operation.click();
      await expect(second.getByRole('heading', { name: '운영 현황' })).toBeVisible();
    });
    await test.step('맡은 뒤 원판정을 되돌리면 동의할 수 없고 오늘로 돌아간다', async () => {
      const row = held[3]!;
      const url = `${run}/photos/${row.id}/decision`;
      const first = await send(page, url, 'POST', {
        decision: 'NG',
        revision: row.decisionRevision,
        policyRevision: summary.policyRevision,
      });
      expect(first.status).toBe(200);
      await second.goto('/');
      await second
        .locator('.queue-row', { hasText: name })
        .filter({ hasText: '두 사람 확인' })
        .getByRole('button', { name: /맡고 확인 시작/ })
        .click();
      await expect(second.getByLabel('두 사람 확인 위치')).toHaveText('1번째 · 남은 1장');
      const params = new URLSearchParams({
        revision: String(first.value.decisionRevision),
        policyRevision: summary.policyRevision,
      });
      expect((await send(page, url + '?' + params, 'DELETE')).status).toBe(200);
      await pressDecision('a');
      await expect(second.getByText(/첫 판정이 바뀌었거나/)).toBeVisible();
      await expect(second.getByRole('heading', { name: '오늘' })).toBeVisible();
      await expect(second.getByRole('button', { name: /판정에 동의/ })).toHaveCount(0);
      expect((await send(page, run)).value.reviewCount).toBe(held.length);
    });
    await test.step('확인 중 추가된 사진도 이어 열고, 다음 사진을 못 맡아도 저장한 동의는 다시 묻지 않는다', async () => {
      expect(held.length).toBeGreaterThanOrEqual(7);
      const made = new Map<string, number>();
      const prepare = async (index: number) => {
        const row = held[index]!;
        const path = `${run}/photos/${row.id}/decision`;
        const result = await send(page, path, 'POST', {
          decision: 'NG',
          revision: row.decisionRevision,
          policyRevision: summary.policyRevision,
        });
        expect(result.status).toBe(200);
        made.set(path, result.value.decisionRevision);
      };
      await prepare(4);
      await second.goto('/');
      await second
        .locator('.queue-row', { hasText: name })
        .filter({ hasText: '두 사람 확인' })
        .getByRole('button', { name: /맡고 확인 시작/ })
        .click();
      const position = second.getByLabel('두 사람 확인 위치');
      await expect(position).toHaveText('1번째 · 남은 1장');
      await prepare(5);
      await pressDecision('a');
      await expect(position).toHaveText('2번째 · 남은 1장');
      await prepare(6);
      const postActions: string[] = [];
      const actions = /\/review\/actions$/;
      await second.route(actions, (route) => {
        const { action } = route.request().postDataJSON() as { action: string };
        postActions.push(action);
        return action === 'claim' ? route.abort() : route.continue();
      });
      await pressDecision('a');
      const retry = second.getByRole('button', { name: '다음 사진 다시 열기' });
      await expect(retry).toBeInViewport();
      await expect(
        second.getByText('다음 사진을 열지 못했습니다.', { exact: true }),
      ).toBeInViewport();
      await expect(second.locator('.review-last')).toContainText('동의로 기록했습니다');
      await expect(
        second.getByRole('button', { name: /판정에 동의|다른 의견|맡기 해제/ }),
      ).toHaveCount(0);
      await second.keyboard.press('a');
      await second.keyboard.press('d');
      await expect(retry).toBeVisible();
      expect(postActions.filter((a) => a !== 'claim')).toEqual(['agree']);
      await second.unroute(actions);
      await retry.click();
      await expect(position).toHaveText('3번째 · 남은 1장');
      // 오늘로 돌아갈 때 이전 확인 단추를 잠깐이라도 다시 누를 수 없어야 한다.
      // 불합격 확인은 다음 사진도 오늘과 같은 목록에서 찾으므로, 오늘 화면으로 돌아온 뒤의 요청만 막는다.
      const home = (url: URL) =>
        new URL(second.url()).pathname === '/' &&
        (url.pathname.endsWith('/home') ||
          (url.pathname.endsWith('/review') &&
            url.searchParams.has('summary') &&
            !url.searchParams.has('kind')));
      let fail!: () => void;
      const waiting = new Promise<void>((resolve) => {
        fail = resolve;
      });
      await second.route(home, async (route) => {
        await waiting;
        await route.abort();
      });
      try {
        await pressDecision('a');
        await expect(
          second.getByText('두 사람 확인을 모두 마쳤습니다. 이번에 3장을 확인했습니다.'),
        ).toBeVisible();
        await second.getByRole('button', { name: '오늘 화면 열기' }).click();
        await expect(second.getByRole('heading', { name: '오늘' })).toBeVisible();
        await expect(second.locator('.queue-row', { hasText: name })).toHaveCount(0, {
          timeout: 1500,
        });
        await expect(
          second.getByText('재검과 이름표 확인 목록을 불러오고 있습니다.'),
        ).toBeVisible();
      } finally {
        fail();
      }
      // 요약과 확인 목록을 함께 받지 못하면 안내 하나와 단추 하나로 둘을 다시 읽는다.
      const reload = second.getByRole('button', { name: '다시 읽기', exact: true });
      await expect(reload).toHaveCount(1);
      await expect(
        second.getByText('서버에 연결하지 못했습니다. 연결을 확인한 뒤 다시 시도하십시오.'),
      ).toBeVisible();
      await expect(
        second.getByText(/이어하기에는 프로젝트의 진행 상태만 반영합니다/),
      ).toBeVisible();
      await expect(
        second.getByText('재검과 이름표 확인 목록을 불러오지 못했습니다.'),
      ).toBeVisible();
      await expect(second.getByRole('button', { name: '다시 시도', exact: true })).toHaveCount(0);
      await expect(second.locator('.queue-row', { hasText: name })).toHaveCount(0);
      await second.unroute(home);
      await reload.click();
      await expect(reload).toHaveCount(0);
      await expect(
        second.locator('.queue-row', { hasText: name }).filter({ hasText: '재검' }).first(),
      ).toBeVisible();
      await expect(
        second.locator('.queue-row', { hasText: name }).filter({ hasText: '두 사람 확인' }),
      ).toHaveCount(0);
      expect((await send(second, project + '/review?kind=second')).value.items).toHaveLength(0);
      for (const [url, revision] of made) {
        const params = new URLSearchParams({
          revision: String(revision),
          policyRevision: summary.policyRevision,
        });
        expect((await send(page, url + '?' + params, 'DELETE')).status).toBe(200);
      }
      expect((await send(page, run)).value.reviewCount).toBe(held.length);
    });
    for (const row of held.slice(0, 3)) {
      const decided = await send(page, `${run}/photos/${row.id}/decision`, 'POST', {
        decision: 'NG',
        revision: row.decisionRevision,
        visibleMs: 617,
        policyRevision: summary.policyRevision,
      });
      expect(decided.status).toBe(200);
    }
    await test.step('첫 확인자의 이름과 의견을 표시하지 않아도 검사자가 보는 판정과 장수는 관리자와 같다', async () => {
      const settings = project + '/review/settings';
      const change = (secondCheckBlind: boolean) =>
        send(page, settings, 'PUT', { secondCheckPercent: 100, secondCheckBlind });
      expect((await change(true)).status).toBe(200);
      expect(JSON.stringify((await send(page, project + '/decisions')).value)).toContain(
        '"visibleMs":617',
      );
      // 검사자의 두 사람 확인 항목은 불합격뿐이고, 기다리는 사진의 목록은 담당자가 조회한다.
      const pending = (await send(second, project + '/review?kind=second&source=inspection')).value
        .items;
      expect(pending).toHaveLength(3);
      for (const item of pending) {
        expect(item).toMatchObject({ blind: true, confirmsReject: true });
        for (const said of ['decision', 'firstReviewer', 'at'])
          expect(item).not.toHaveProperty(said);
      }
      expect((await send(second, run + '/photos?awaitingSecond=true')).status).toBe(403);
      const read = async (who: typeof page) =>
        (await send(who, run + '/photos')).value.items as (typeof held)[number][];
      const told = await read(page);
      const mine = await read(second);
      const verdicts = (rows: typeof told) =>
        rows.map((row) => [row.id, row.decision ?? row.verdict, row.decisionRevision]);
      expect(verdicts(mine)).toEqual(verdicts(told));
      // 현재 판정과 건수는 모든 사람에게 같다. 누가 언제 확정했는지만 알리지 않는다.
      const waiting = held.slice(0, 3).map((row) => row.id);
      const rejected = mine.filter((row) => waiting.includes(row.id));
      expect(rejected).toHaveLength(3);
      for (const photo of rejected)
        expect(photo).toMatchObject({ decision: 'NG', reviewer: null, reviewedAt: null });
      const [counted, theirs] = [await send(page, run), await send(second, run)];
      expect(theirs.value.counts).toEqual(counted.value.counts);
      expect(theirs.value.reviewCount).toBe(held.length - 3);
      expect(theirs.value.secondChecks ?? null).toBeNull();
      const rejects = run + '/photos?current=true&verdict=NG';
      expect((await send(second, rejects)).value.total).toBe(3);
      expect((await send(page, rejects)).value.total).toBe(3);
      expect(JSON.stringify((await send(second, project + '/decisions')).value)).not.toContain(
        'visibleMs',
      );
      expect((await change(false)).status).toBe(200);
    });
    const beforeDisagreement = (await send(page, run)).value.reviewCount as number;
    expect(beforeDisagreement).toBe(held.length - 3);

    await test.step('담당자가 아닌 검사자가 운영 현황에서 불합격의 두 번째 확인을 맡으면 그 사진이 열린다 (LG9)', async () => {
      await second.goto(`/p/${id}/operate`);
      const todo = second.getByRole('region', { name: '지금 할 일' });
      await expect(todo).toContainText(`재검 ${beforeDisagreement}장`);
      // 모델 조치가 없어도 서버가 준 확인은 보인다. 불합격은 재검 수에 들지 않는다.
      await expect(todo).toContainText('불합격 두 번째 확인 3장');
      await expect(todo).not.toContainText('검사 목록에 확인할 사진이 없습니다.');
      await expect(todo).not.toContainText('두 번째 확인을 기다리는 사진');
      await look(second, 'operate-reject-checks');
      await todo.getByRole('button', { name: '불합격 두 번째 확인 3장 시작' }).click();
      await expect(second).toHaveURL(new RegExp(`/operate/inspect/${upload.value.id}`));
      await expect(second.getByRole('heading', { name: '두 사람 확인', level: 1 })).toBeVisible();
      const mine = (await send(second, project + '/review?kind=second&source=inspection')).value
        .items as { id: string; photoId: string; claimedBy: string | null }[];
      const taken = mine.filter((item) => item.claimedBy);
      expect(taken).toHaveLength(1);
      await expect(second.locator('.review h2 .mono')).toHaveText(`No. ${taken[0]!.photoId}`);
      // 사진을 다 그린 뒤에만 답할 수 있다
      await expect(second.getByRole('button', { name: '판정에 동의' })).toBeEnabled();
      const back = { item: taken[0]!.id, action: 'release' };
      expect((await send(second, project + '/review/actions', 'POST', back)).status).toBe(200);
    });
    // 준비 중에는 실패나 빈 목록으로 표시하지 않는다. 안내 뒤에 스스로 다시 읽는다.
    const todayList = (url: URL) =>
      url.pathname.endsWith('/review') && url.searchParams.has('includeOtherProjects');
    await second.route(homeSummary, (route) => route.fulfill(refusal), { times: 1 });
    await second.route(todayList, (route) => route.fulfill(refusal), { times: 1 });
    await second.goto('/');
    await expect(second.getByRole('status').filter({ hasText: preparing })).toBeVisible();
    await expect(second.getByRole('alert').filter({ hasText: /목록|오늘 화면/ })).toHaveCount(0);
    await look(second, 'today-preparing');
    // 한 사람의 불합격은 이미 불합격이다. 재검 목록이 아니라 제 이름의 목록에 있다.
    const queueRow = second
      .getByRole('region', { name: '불합격 두 번째 확인' })
      .locator('.queue-row', { hasText: name });
    await expect(queueRow).toContainText('3장');
    await expect(second.getByRole('region', { name: '재검 확인' })).not.toContainText(
      '두 사람 확인',
    );
    await queueRow.getByRole('button', { name: /맡고 확인 시작/ }).click();
    await expect(second.getByRole('heading', { name: '두 사람 확인', level: 1 })).toBeVisible();
    const review = second.getByLabel('한 장씩 확인');
    const heading = review.locator('h2 .mono');
    const position = second.getByLabel('두 사람 확인 위치');
    await expect(position).toHaveText('1번째 · 남은 3장');
    await expect(review).toContainText(/먼저 확정한 판정: 불합격/);
    // 첫 확인의 단추·되돌리기·넘기기·남은 재검·맡기 막대가 없다
    await expect(review.getByRole('button', { name: '불합격으로 확정' })).toHaveCount(0);
    await expect(review.getByRole('group', { name: '사진 넘기기' })).toHaveCount(0);
    await expect(review.locator('.review-remaining')).toHaveCount(0);
    await expect(review.getByRole('button', { name: '오늘로 돌아가기' })).toBeVisible();
    await second.keyboard.press('?');
    const help = second.getByRole('dialog', { name: /단축키/ });
    await expect(help).toContainText('판정에 동의');
    await expect(help).not.toContainText('불합격으로 확정');
    await second.keyboard.press('Escape');
    await expect(help).toBeHidden();
    await expect(second.locator('.claim-bar')).toHaveCount(0);

    const first = await heading.innerText();
    const ahead = (url: URL) =>
      url.pathname.endsWith(project + '/review') && url.searchParams.has('without');
    let agrees = 0;
    second.on('request', (request) => {
      if (request.url().endsWith('/review/actions') && request.postDataJSON().action === 'agree')
        agrees++;
    });
    await second.route(ahead, (route) => route.fulfill(refusal), { times: 1 });
    await pressDecision('a');
    await expect(review.getByRole('status').filter({ hasText: preparing })).toBeVisible();
    await expect(heading).toHaveText(first);
    await expect(review.getByRole('alert')).toHaveCount(0);
    await look(second, 'second-preparing');
    await expect(position).toHaveText('2번째 · 남은 2장');
    expect(agrees).toBe(1);
    await expect(heading).not.toHaveText(first);
    await expect(second).toHaveURL(/\/operate\/inspect\//);
    const middle = await heading.innerText();
    await expect(review).toContainText('이 사진과 그 판정을 이어받은 사진은 재검으로 돌아갑니다.');
    await review.getByRole('textbox', { name: '의견' }).fill('먼지로 보입니다.');
    await review.getByRole('textbox', { name: '의견' }).press('Tab');
    await pressDecision('d');
    await expect(position).toHaveText('3번째 · 남은 1장');
    await expect(heading).not.toHaveText(middle);
    await pressDecision('a');
    await expect(
      second.getByText('두 사람 확인을 모두 마쳤습니다. 이번에 3장을 확인했습니다.'),
    ).toBeVisible();
    await second.getByRole('button', { name: '오늘 화면 열기' }).click();
    await expect(second.getByRole('heading', { name: '오늘' })).toBeVisible();

    // 서버: 두 사람 확인이 모두 끝났고, 다른 의견을 낸 한 장은 이견이 있는 사진으로 남았다
    const queue = (await send(second, project + '/review')).value.items as { kind: string }[];
    expect(queue.filter((i) => i.kind === 'second')).toHaveLength(0);
    // 표본이 아닌 사진도 첫 판정이 풀린다. 동의한 두 장은 확정으로 남는다.
    const pendingAfterDisagreement = beforeDisagreement + 1;
    expect((await send(page, run)).value.reviewCount).toBe(pendingAfterDisagreement);
    const disagreements = (await send(page, project + '/review/disagreements')).value.items;
    expect(disagreements).toHaveLength(1);
    const returned = (await send(second, run + '/rows')).value.items as {
      id: number;
      name: string;
      decision: string | null;
      returnedForDisagreement?: boolean;
    }[];
    const disputed = returned.filter((r) => r.returnedForDisagreement);
    expect(disputed).toHaveLength(1);
    expect(disputed[0]!.decision).toBeNull();
    expect(middle).toBe('No. ' + disputed[0]!.id);
    expect(returned.filter((r) => r.decision === 'NG')).toHaveLength(2);
    expect(JSON.stringify(returned)).not.toContain('먼지로 보입니다.');
    // 오늘의 요약에서 일반 재검과 의견이 갈린 한 장을 나눠 세고, 바로 그 사진부터 맡는다.
    expect(beforeDisagreement).toBeGreaterThan(0);
    await page.keyboard.press('Escape');
    const pending = page.getByRole('group', { name: '판정별 사진 수' });
    await expect(pending).toContainText(`확인 대기 ${pendingAfterDisagreement}장`, {
      timeout: 25_000,
    });
    const today = second.getByRole('region', { name: '재검 확인' });
    const groups = today.locator('.queue-row', { hasText: name });
    await expect(groups.filter({ has: second.getByText('재검', { exact: true }) })).toContainText(
      `${beforeDisagreement}장`,
    );
    // 다른 의견을 낸 사람에게는 그 사진을 맡기지 않는다. 담당자의 이견 정리를 기다린다 (S443).
    await expect(groups.filter({ hasText: '의견이 갈린 사진' })).toHaveCount(0);
    await second.goto(`/p/${id}/operate/inspect/${upload.value.id}`);
    await second
      .locator(`[data-inspection-row="${disputed[0]!.id}"]`)
      .getByRole('button')
      .first()
      .click();
    await expect(heading).toHaveText(middle);
    await expect(review).toContainText('이 사진에 직접 다른 의견을 기록했습니다.');
    await expect(review).not.toContainText('먼지로 보입니다.');
    const notice = review.locator('.carry-panel');
    await expect(notice).toContainText('이 사진에 사람들의 의견이 갈렸습니다.');
    await expect(notice).not.toContainText('이전 검사에서 불합격이었거나');
    // 다른 사람의 불합격이 남아 있으므로 이 사람의 합격은 확정이 아니라 다른 의견이다 (S90).
    const pass = review.getByRole('button', { name: '다른 의견으로 기록', exact: true });
    await expect(pass).toBeEnabled();
    await second.keyboard.press('p');
    await expect(pass).toHaveAttribute('aria-describedby', 'decide-armed-note');
    const again = review.locator('#decide-armed-note');
    await expect(again).toContainText('이 사진에 사람들의 의견이 갈려 다시 확인해야 합니다.');
    await expect(again).toContainText(
      'Enter 키를 누르거나 ‘다른 의견으로 기록’ 단추를 한 번 더 누르십시오.',
    );
    await expect(again).not.toContainText('이전 검사');
    await expect(again).not.toContainText('먼지로 보입니다.');
    await expect(heading).toHaveText(middle);
    expect((await send(page, run)).value.reviewCount).toBe(pendingAfterDisagreement);
    // 검사자는 결과 파일·판정별 복사 권한이 없다. 첫 확인을 끝내고 결과로 돌아간다.
    await second.goto(`/p/${id}/operate/inspect/${upload.value.id}`);
    await second.getByRole('button', { name: '확인 시작', exact: true }).click();
    for (let left = pendingAfterDisagreement; left > 0; left--) {
      await expect(review.locator('.review-remaining')).toHaveText(`남은 사진 ${left}장`);
      await review.getByRole('button', { name: '불합격으로 확정', exact: true }).click();
    }
    const finish = review.locator('.review-done');
    await expect(finish).toContainText(
      `${pendingAfterDisagreement}장 확인을 마쳤습니다(합격 0 · 불합격 ${pendingAfterDisagreement})`,
    );
    // 프로젝트의 설정을 읽을 수 없는 검사자도 불합격이 다른 사람의 두 번째 확인을 기다린다는 말을 본다.
    await expect(finish).toContainText('두 사람 확인 대상은 다른 사람의 ‘오늘’에 표시됩니다.');
    await expect(finish).not.toContainText('내려받');
    await expect(finish).not.toContainText('복사');
    // 마친 뒤 되짚은 사진에는 그 사진의 확정 단추가 남고, 끝으로 돌아오면 마침을 다시 보인다.
    const endPhoto = await heading.innerText();
    await second.keyboard.press('[');
    await expect(heading).not.toHaveText(endPhoto);
    await expect(finish).toHaveCount(0);
    await expect(
      review.getByRole('button', { name: '불합격으로 확정', exact: true }),
    ).toBeDisabled();
    await second.keyboard.press(']');
    await expect(heading).toHaveText(endPhoto);
    await expect(finish).toBeVisible();
    // 마침 단추는 방금 누른 불합격 단추의 자리에 있다. 포인터를 옮기지 않은 누름은 받지 않으므로 사람처럼 옮긴 뒤 누른다.
    await finish.hover({ position: { x: 4, y: 4 } });
    await finish.getByRole('button', { name: '검사 결과로 돌아가기' }).click();
    await expect(review).toHaveCount(0);
    await expect(second.getByRole('cell', { name: /^확인 대기(?: · |$)/ })).toHaveCount(0);
    expect((await send(page, run)).value.reviewCount).toBe(0);
    // 새로고침하지 않은 관리자 창에도 검사자가 끝낸 작업을 반영한다.
    await expect(pending).not.toContainText('확인 대기', { timeout: 25_000 });
    await expect(
      page
        .locator('table.run-table tbody tr')
        .filter({ has: page.getByRole('cell', { name: /^확인 대기(?: · |$)/ }) }),
    ).toHaveCount(0);
    await test.step('두 번째 확인만 추가해도 이전 보고서임을 알리고 새 문서에 차수별 이력을 남긴다', async () => {
      const card = page.locator('.report-box');
      if (!(await card.isVisible()))
        await page.locator('summary').filter({ hasText: '판정별 폴더로 복사 · 보관' }).click();
      await card.getByRole('button', { name: /비운영 검사 보고서/ }).click();
      const ready = card.getByText('보고서를 만들었습니다.');
      await expect(ready).toBeVisible();
      const original = (await send(page, run)).value;
      expect(original.secondCheckVersion).toBe(6);
      expect(original.secondChecks).toEqual({
        pending: pendingAfterDisagreement,
        agreed: 2,
        disagreed: 0,
        unmatched: 0,
      });
      // 모두 불합격인 검사는 그 말이 먼저이고, 남은 두 번째 확인은 아래 줄이 말한다 (S133).
      await expect(page.getByRole('heading', { level: 1 })).toHaveText(
        '검사한 사진이 모두 불합격입니다',
      );
      await expect(
        page.getByText(`두 사람 확인 대상 ${held.length}장 중 대기 ${pendingAfterDisagreement}장`, {
          exact: false,
        }),
      ).toBeVisible();
      const fold = page.locator('summary').filter({ hasText: '두 사람 확인 대기 사진' });
      const waiting = page.getByRole('table', { name: '두 사람 확인 대기 사진' });
      await expect(waiting).toHaveCount(0);
      await fold.click();
      await expect(waiting.locator('tbody tr')).toHaveCount(pendingAfterDisagreement);
      await expect(waiting.getByRole('button')).toHaveCount(0);
      // 기다리는 장수는 담당자와 보기 전용에게만 알린다.
      await expect(second.getByText('두 사람 확인 대상')).toHaveCount(0);
      await expect(second.locator('summary').filter({ hasText: '두 사람 확인 대기' })).toHaveCount(
        0,
      );
      const rows = [
        page.locator('table.run-table tbody tr'),
        second.locator('table.inspector-results tbody tr'),
      ];
      for (const table of rows) {
        await expect(table.filter({ hasText: '두 사람 확인 대기' })).toHaveCount(
          pendingAfterDisagreement,
        );
        await expect(table.filter({ hasText: '두 사람 확인 동의' })).toHaveCount(2);
      }
      const overview = await page.context().newPage();
      try {
        const queue = (url: URL) =>
          url.pathname.endsWith(project + '/review') &&
          url.searchParams.get('kind') === 'second' &&
          url.searchParams.get('source') === 'inspection';
        await overview.route(queue, (route) => route.abort());
        await overview.goto(`/p/${id}/operate`);
        const todo = overview.getByRole('region', { name: '지금 할 일' });
        await expect(todo).toContainText('두 사람 확인 목록을 불러오지 못했습니다.');
        await expect(todo).not.toContainText('확인할 사진이 없습니다.');
        await look(overview, 'list-failed');
        await overview.unroute(queue);
        await overview.route(queue, (route) => route.fulfill(refusal), { times: 1 });
        await todo.getByRole('button', { name: '다시 시도' }).click();
        await expect(todo.getByRole('status').filter({ hasText: preparing })).toBeVisible();
        await expect(todo).not.toContainText('두 사람 확인 목록을 불러오지 못했습니다.');
        await look(overview, 'list-preparing');
        await expect(
          todo.getByRole('button', {
            name: `불합격 두 번째 확인 ${pendingAfterDisagreement}장 시작`,
          }),
        ).toBeVisible();
        await expect(todo).not.toContainText('확인할 사진이 없습니다.');
        await expect(todo.getByRole('button', { name: '폴더 검사 시작' })).toHaveCount(0);
      } finally {
        await overview.close();
      }
      const list = (await send(page, project + '/review?kind=second&source=inspection')).value
        .items;
      const selected = list.find(
        (row: { run: string; photoId: string }) =>
          row.run === upload.value.id && row.photoId === String(disputed[0]!.id),
      );
      expect(selected).toBeDefined();
      const item = selected.id;
      const first = await second.context().newPage();
      try {
        await first.goto(`/p/${id}/operate/inspect/${upload.value.id}`);
        await first
          .locator(`[data-inspection-row="${selected.photoId}"]`)
          .getByRole('button')
          .click();
        const saved = first.locator('.decide-status');
        await expect(saved).toContainText('두 사람 확인 대기');
        await expect(saved).toContainText('의견이 갈리면');
        for (const action of ['claim', 'agree']) {
          expect(
            (await send(page, project + '/review/actions', 'POST', { item, action })).status,
          ).toBe(200);
        }
        // 동의해도 첫 판정 번호는 바뀌지 않습니다. 열린 사진의 상태만 갱신해야 합니다.
        await expect(saved).toContainText('두 사람 확인 동의', { timeout: 25_000 });
        await expect(saved).not.toContainText('의견이 갈리면');
        await expect(saved).not.toContainText('먼지로 보입니다.');
      } finally {
        await first.close();
      }
      const changed = (await send(page, run)).value;
      expect(changed.decisionVersion).toBe(original.decisionVersion);
      expect(changed.secondCheckVersion).toBe(7);
      expect(changed.secondChecks).toEqual({
        pending: pendingAfterDisagreement - 1,
        agreed: 3,
        disagreed: 0,
        unmatched: 0,
      });
      const xlsx = card.getByRole('button', { name: 'XLSX로 내려받기' });
      const downloads: string[] = [];
      page.on('download', (file) => downloads.push(file.suggestedFilename()));
      if (await xlsx.isVisible()) await xlsx.click();
      await expect(card).toContainText('검사 기록이 바뀌었습니다.');
      await expect(xlsx).toBeHidden();
      expect(downloads).toEqual([]);
      await card.getByRole('button', { name: /다시 만들기/ }).click();
      await expect(ready).toBeVisible();
      const opened = page.waitForEvent('popup');
      await card.getByRole('button', { name: '인쇄·PDF로 저장' }).click();
      const popup = await opened;
      try {
        await expect(popup.locator('section.cover')).toContainText('동의 6건 · 다른 의견 1건');
        await expect(popup.locator('section.cover')).toContainText(
          `대상 ${held.length}장 중 대기 ${pendingAfterDisagreement - 1}장`,
        );
        const detail = popup.locator('main.detail table').filter({ hasText: '처리 상태' });
        await expect(detail.getByRole('cell', { name: '대기', exact: true })).toHaveCount(
          pendingAfterDisagreement - 1,
        );
        await expect(detail.getByRole('cell', { name: '동의', exact: true })).toHaveCount(3);
        const checks = popup.locator('main.detail table').filter({ hasText: '두 번째 확인자' });
        await expect(checks.locator('tbody tr')).toHaveCount(7);
        await expect(checks).toContainText(username);
        await expect(checks).not.toContainText('먼지로 보입니다.');
      } finally {
        await popup.close();
      }
      await expect(waiting.locator('tbody tr')).toHaveCount(pendingAfterDisagreement - 1, {
        timeout: 25_000,
      });
      await fold.click();
      await expect(waiting).toHaveCount(0);
      for (const table of rows) {
        await expect(table.filter({ hasText: '두 사람 확인 대기' })).toHaveCount(
          pendingAfterDisagreement - 1,
          {
            timeout: 25_000,
          },
        );
        await expect(table.filter({ hasText: '두 사람 확인 동의' })).toHaveCount(3);
      }
    });
    await test.step('결정 기록도 현재 판정의 두 번째 확인만 표시한다', async () => {
      await second.getByRole('link', { name: '결정 기록', exact: true }).click();
      const rows = second.locator('table.decision-table tbody tr');
      await expect(rows.filter({ hasText: '두 사람 확인 대기' })).toHaveCount(
        pendingAfterDisagreement - 1,
      );
      await expect(rows.filter({ hasText: '두 사람 확인 동의' })).toHaveCount(3);
      // 이전 차수의 다른 의견은 보고서 이력에 남는다. 새 판정에는 새 확인 결과만 보인다.
      await expect(rows.filter({ hasText: '두 사람 확인 · 다른 의견' })).toHaveCount(0);
      const redone = rows.filter({ hasText: disputed[0]!.name });
      await expect(redone).toHaveCount(1);
      await expect(redone).toContainText('두 사람 확인 동의');
      await redone.getByRole('button').click();
      const drawer = second.getByRole('dialog');
      await expect(drawer).toContainText('두 사람 확인 동의');
      await expect(drawer).not.toContainText('두 사람 확인 · 다른 의견');
      await expect(drawer).not.toContainText('먼지로 보입니다.');
      await second.keyboard.press('Escape');
    });

    async function checkCalibration(access: 'inspector' | 'viewer') {
      const calibration = await send(second, project + '/models/' + modelId + '/calibration');
      expect(calibration.status).toBe(200);
      await expect(second.getByRole('link', { name: '폴더 검사 열기' })).toHaveCount(0);
      if (!calibration.value.available) {
        // 사전 학습 파일 없는 팀 시험의 분류 모델에는 합격 기준이 없을 수 있습니다.
        expect(calibration.value.unavailableReason).toBe('no_pass_gate');
        await expect(
          second.getByText(/품질 담당자에게 양품 이름표와 학습 결과 확인을 요청하십시오/),
        ).toBeVisible();
        await expect(second.getByText(/다시 학습하십시오/)).toHaveCount(0);
        await expect(second.getByRole('link', { name: '모델 결과 확인' })).toHaveAttribute(
          'href',
          `/p/${id}/result`,
        );
        return false;
      }
      if (access === 'viewer') {
        await expect(
          second.getByText(/검사자나 담당자에게 판정 확인을 요청하십시오/),
        ).toBeVisible();
        await expect(second.getByText(/재검을 마치십시오|그 사진도 확정하십시오/)).toHaveCount(0);
      } else {
        await expect(
          second.getByText(/검사 기록에서 해당 검사를 열어 재검을 마치십시오/),
        ).toBeVisible();
      }
      await second.getByRole('link', { name: '검사 기록 열기' }).click();
      await expect(second.getByRole('heading', { level: 1, name: '검사 기록' })).toBeVisible();
      return true;
    }
    await test.step('검사자의 보고서도 새 학습이 아닌 화면에 표시된 운영 모델을 쓴다', async () => {
      const designated = await send(page, project + '/models/' + modelId + '/active', 'PUT', {
        reason: '검사자 보고서 확인',
      });
      expect(designated.status).toBe(200);
      await test.step('검사자의 오늘 화면은 연결 중단 때 자동 합격을 미확인으로 표시하고 복구 후 새로 읽는다', async () => {
        await second.goto('/');
        const resume = second.getByRole('region', { name: '이어하기', exact: true });
        await expect(resume).toHaveAttribute('aria-busy', 'false');
        const all = resume.getByRole('button', { name: /^프로젝트 모두 보기/ });
        if (await all.isVisible()) await all.click();
        const card = resume.locator('.recent-row').filter({ hasText: name });
        await expect(card).toContainText('자동 합격 보류');
        const original = await card.locator('.next').innerText();
        try {
          await ctx.setOffline(true);
          await expect(
            second.getByText('서버에 연결하지 못했습니다. 연결을 확인한 뒤 다시 시도하십시오.'),
          ).toBeVisible();
          await expect(
            second.getByText(/자동 합격 표시가 없으면 합격 허용으로 판단하지 마십시오/),
          ).toBeVisible();
          await expect(card).toContainText('자동 합격 상태 미확인');
          await expect(card).not.toContainText('자동 합격 보류');
          await expect(card.locator('.next')).toHaveText('프로젝트 열기');
          await expect(card.locator('.recent-open')).toHaveAccessibleName(/자동 합격 상태 미확인/);
        } finally {
          await ctx.setOffline(false);
        }
        await expect(card).toContainText('자동 합격 보류');
        await expect(card.locator('.next')).toHaveText(original);
        await expect(card).not.toContainText('자동 합격 상태 미확인');
      });
      const later = await send(page, project + '/training', 'POST', { speed: 'fast' });
      expect(later.status).toBeLessThan(300);
      await expect
        .poll(async () => (await send(page, `${project}/jobs/${later.value.id}`)).value?.state, {
          timeout: 300_000,
          intervals: [2_000],
        })
        .toBe('done');
      expect((await send(page, project)).value.latestModelId).toBe(later.value.id);
      expect(later.value.id).not.toBe(modelId);
      const changed = await send(page, project + '/inspection-region', 'PUT', {
        expectedRevision: 0,
        include: [
          {
            kind: 'rect',
            points: [
              [0, 0],
              [0.93, 0.92],
            ],
          },
        ],
        outside: 'review',
        exclude: [],
      });
      expect(changed.status).toBe(200);
      await second.goto(`/p/${id}/operate/model/calibration`);
      await expect(second.locator('#main .page-head')).toContainText(
        '번호 ' + modelId.replace(/^job_/, '').slice(0, 6),
      );
      const hasPassGate = await checkCalibration('inspector');
      await second.goto(`/p/${id}/result`);
      await expect(second.getByTestId('result-region')).toContainText('이전 검사 영역');
      // 이번 버전은 자동 합격을 열지 않으므로 검사 영역 때문에 합격을 보류한다고 말하지 않는다.
      await expect(second.getByTestId('result-region')).not.toContainText('합격 후보도');
      await expect(second.locator('.result-title')).toContainText(
        '이 모델 뒤에 학습한 모델이 있습니다',
      );
      const previous = await send(second, project + '/models/' + modelId + '/results');
      expect(previous.status).toBe(200);
      const evidence = second.locator('#pass-evidence');
      if (previous.value.validationPolicy === null) {
        expect(hasPassGate).toBe(false);
        expect(previous.value.operatingEvidence).toMatchObject({
          modelId,
          status: 'no_evidence',
          reason: 'no_recorded_policy',
        });
      } else {
        expect(previous.value.operatingEvidence).toMatchObject({ modelId, status: 'held' });
      }
      // 영역이 바뀐 뒤 다시 평가할 때까지 이전 평가의 근거를 보이지 않고, 합격 후보를 사람이 확인한다는 말은 남긴다.
      expect(previous.value.evaluationRequired).toBeTruthy();
      await expect(evidence).toHaveCount(0);
      await expect(second.locator('#main')).toContainText('합격 후보는 사람이 확인합니다.');
      const request = second.waitForRequest(
        (r) => r.method() === 'POST' && r.url().endsWith('/reports'),
      );
      await second.getByRole('button', { name: '모델 결과 보고서' }).click();
      expect(new URL((await request).url()).pathname).toBe(
        `/api/v2${project}/models/${modelId}/reports`,
      );
      await expect(second.getByRole('button', { name: '인쇄·PDF로 저장' })).toBeVisible();
    });
    await test.step('영역 변경 후 다시 판정할 근거를 검사자와 품질 담당자가 함께 본다', async () => {
      const previous = files.find((file) => file.name === held[0]!.name)!;
      const again = await post(page, endpoint, [previous]);
      expect(again.status).toBe(202);
      const next = `${project}/inspections/${again.value.id}`;
      await expect
        .poll(async () => (await send(page, next)).value?.needsReviewCount, { timeout: 60_000 })
        .toBe(1);
      const path = `/p/${id}/operate/inspect/${again.value.id}`;
      const notice = '검사 영역 판 1 · 사진 전체를 함께 판정합니다.';
      await page.goto(path);
      await expect(page.getByText(notice)).toBeVisible();
      await second.goto(path);
      await expect(second.getByText(notice)).toBeVisible();
      await expect(second.getByText(/사진 1장은 이번 검사의 판정 근거가 달라/)).toBeVisible();
      await expect(second.locator('.inspector-results .carry-tag')).toContainText(
        '불합격으로 확정했지만',
      );
      await second.getByRole('button', { name: '확인 시작', exact: true }).click();
      await expect(second.getByText(notice)).toBeVisible();
    });
    await test.step('보기 전용으로 바꾸면 같은 검사 사진을 다시 보되 키로 확정하거나 되돌릴 수 없다', async () => {
      expect(
        (
          await send(page, project + '/access/assignment', 'PUT', {
            userId: user.value.id,
            role: 'viewer',
          })
        ).status,
      ).toBe(200);
      const selected = held[0]!;
      const original = await send(second, run + '/photos?after=' + (selected.id - 1) + '&limit=1');
      const path = `/p/${id}/operate/inspect/${upload.value.id}`;
      await second.goto(path);
      const source = second.getByRole('button', { name: selected.name, exact: true });
      await expect(source).toBeVisible();
      await source.click();
      await expect(second.getByRole('heading', { name: '검사 기록의 사진' })).toBeVisible();
      await expect(
        second.getByText('판정을 확정할 권한은 없습니다.', { exact: false }),
      ).toBeVisible();
      const photo = second.locator('.review-image .zs-photo').first();
      await expect(photo).toBeVisible();
      await expect(photo).toHaveAttribute('alt', selected.name);
      await expect(second.locator('.review-opinion')).toContainText('모델 판단');
      await expect(second.getByRole('button', { name: /합격으로 확정|확정 되돌리기/ })).toHaveCount(
        0,
      );
      const writes: string[] = [];
      second.on('request', (request) => {
        if (request.url().includes('/inspections/') && request.method() !== 'GET')
          writes.push(request.method());
      });
      for (const key of ['p', 'f', 'z']) await second.keyboard.press(key);
      await second.getByRole('button', { name: '검사 결과로' }).click();
      await expect(source).toBeVisible();
      await expect(source).toBeFocused();
      const after = await send(second, run + '/photos?after=' + (selected.id - 1) + '&limit=1');
      expect(after.status).toBe(200);
      expect(after.value.items[0].decisionRevision).toBe(original.value.items[0].decisionRevision);
      expect(writes).toEqual([]);
    });
    await test.step('보기 전용 사용자는 첫날 기준 맞춤에서 확인을 요청할 사람을 봅니다', async () => {
      await second.goto(`/p/${id}/operate/model/calibration`);
      await checkCalibration('viewer');
    });
    await test.step('보기 전용 결과와 보고서는 함께 읽은 운영 모델이 일치할 때만 연다', async () => {
      const next = (await send(page, project)).value.latestModelId as string;
      expect(next).not.toBe(modelId);
      const oldResult = second.waitForResponse(
        (r) => new URL(r.url()).pathname === `/api/v2${project}/models/${modelId}/results`,
      );
      let resume!: () => void;
      const ready = new Promise<void>((resolve) => {
        resume = resolve;
      });
      await second.route(
        `**/api/v2${project}/models*`,
        async (route) => {
          await ready;
          await route.continue();
        },
        { times: 1 },
      );
      try {
        await second.goto(`/p/${id}/result`, { waitUntil: 'domcontentloaded' });
        expect((await oldResult).status()).toBe(200);
        const active = await send(page, project + '/models/' + next + '/active', 'PUT', {
          reason: '보고서와 모델 일치 확인',
        });
        expect(active.status).toBe(200);
      } finally {
        resume();
      }
      await expect(second.getByRole('alert')).toContainText(
        '결과를 읽는 동안 모델이 바뀌었습니다.',
      );
      await expect(second.locator('.result-title')).toHaveCount(0);
      const report = second.getByRole('button', { name: '모델 결과 보고서' });
      await expect(report).toHaveCount(0);
      await second.getByRole('button', { name: '다시 시도' }).click();
      await expect(second.locator('.result-title')).toContainText(
        '번호 ' + next.replace(/^job_/, '').slice(0, 6),
      );
      await expect(report).toBeVisible();
    });
    expect(errors).toEqual([]);
  } finally {
    await ctx.close();
    rmSync(work, { recursive: true, force: true });
  }
});

async function samplingSettings(page: Page) {
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  const project = await send(page, '/projects', 'POST', {
    name: '두 사람 비율 ' + randomBytes(4).toString('hex'),
    task: 'classification',
  });
  expect(project.status).toBe(201);
  const id = project.value.id;
  const base = '/projects/' + id + '/review';
  const set = async (n: number) => {
    expect((await send(page, base + '/settings', 'PUT', { secondCheckPercent: n })).status).toBe(
      200,
    );
  };
  const get = async () => (await send(page, base + '/settings')).value.secondCheckPercent;
  const card = page
    .locator('details.adv')
    .filter({ has: page.locator('summary').filter({ hasText: '두 사람 확인' }) });
  const claims = page
    .locator('details.adv')
    .filter({ has: page.locator('summary').filter({ hasText: '맡은 확인' }) });
  // 이 판의 두 사람 확인은 꺼짐(0) 또는 모든 합격(100)이다 (round 6 C3)
  const off = card.getByRole('radio', { name: '사용 안 함' });
  const on = card.getByRole('radio', { name: '모든 합격을 두 사람이 확인' });
  const apply = card.getByRole('button', { name: '설정 적용' });
  const open = async () => {
    await page.goto('/p/' + id + '/settings');
    await card.locator('summary').click();
  };
  return { open, set, get, base, card, claims, off, on, apply };
}

test('두 사람 확인 설정을 덮기 전에 현재 값을 대조하고 변경된 설정을 다시 불러온다', async ({
  page,
}) => {
  const { open, set, get, base, card, off, on, apply } = await samplingSettings(page);
  await set(0);
  await open();
  await expect(off).toBeChecked();
  await on.check();
  await set(100);
  await apply.click();
  await expect(card).toContainText('설정이 다른 곳에서 바뀌었습니다');
  await expect(apply).toBeDisabled();
  expect(await get()).toBe(100);
  await card.getByRole('button', { name: '현재 설정 불러오기' }).click();
  await expect(on).toBeChecked();
  await expect(apply).toBeDisabled();
  await off.check();
  await apply.click();
  await expect(card).toContainText('두 사람 확인을 껐습니다');
  expect(await get()).toBe(0);
  await on.check();
  await expect(card).not.toContainText('두 사람 확인을 껐습니다');
  await apply.click();
  await expect(card).toContainText('두 사람 확인을 켰습니다');
  expect(await get()).toBe(100);
  // 그 사이 값은 서버가 받지 않는다
  expect((await send(page, base + '/settings', 'PUT', { secondCheckPercent: 35 })).status).toBe(
    422,
  );
  expect(await get()).toBe(100);
});

test('두 사람 확인과 맡은 확인을 읽지 못하면 저장 공간을 안내하고 잘못된 설정 적용을 막는다', async ({
  page,
}) => {
  const { open, set, get, base, card, claims, off, on, apply } = await samplingSettings(page);
  await set(100);
  let fail = true;
  let saves = 0;
  await page.route('**' + base + '**', async (route) => {
    const method = route.request().method();
    if (method === 'PUT') saves++;
    if (fail && method === 'GET') {
      await route.fulfill({
        status: 507,
        json: { code: 'disk_nearly_full', message: '장치 오류' },
      });
    } else await route.continue();
  });
  await open();
  await claims.locator('summary').click();
  await expect(claims.getByRole('alert')).toContainText('저장 공간');
  const alerts = card.getByRole('alert');
  const pace = card.getByRole('region', { name: '검토 속도' });
  await expect(alerts).toHaveCount(3);
  await expect(pace.getByRole('alert')).toContainText('검토 속도 기록을 읽지 못했습니다.');
  for (const alert of await alerts.all()) await expect(alert).toContainText('저장 공간');
  await expect(on).toBeDisabled();
  await expect(off).toBeDisabled();
  await expect(apply).toBeDisabled();
  expect(saves).toBe(0);
  fail = false;
  await pace.getByRole('button', { name: '다시 시도' }).click();
  await expect(pace).toContainText('이 기간에 기록된 사람의 판정이 없습니다.');
  await expect(alerts).toHaveCount(2);
  const retry = card.getByRole('button', { name: '다시 시도' }).first();
  await retry.click();
  await expect(on).toBeChecked();
  await retry.click();
  await expect(card).toContainText('이견이 있는 사진이 없습니다');
  await claims.getByRole('button', { name: '다시 시도' }).click();
  await expect(claims.locator('summary')).toContainText('0건 맡음');
  await off.check();
  fail = true;
  await apply.click();
  await expect(card.getByRole('alert')).toContainText('저장 공간');
  await expect(apply).toBeDisabled();
  expect(saves).toBe(0);
  fail = false;
  await retry.click();
  await expect(off).toBeChecked();
  await apply.click();
  await expect(card).toContainText('두 사람 확인을 껐습니다');
  expect(saves).toBe(1);
  expect(await get()).toBe(0);
});

test('모델 변경으로 보류한 합격은 오늘과 지금 할 일에 한 줄만 표시하고 사진 수에서 뺀다', async ({
  page,
}) => {
  await login(page, 'admin', process.env.MV_TEAM_TEST_PASSWORD!);
  await expect(page.getByRole('heading', { name: '오늘' })).toBeVisible();
  const create = async (title: string) => {
    const name = title + ' ' + randomBytes(3).toString('hex');
    const result = await send(page, '/projects', 'POST', { name, task: 'classification' });
    expect(result.status).toBe(201);
    return { name, id: result.value.id as string };
  };
  const a = await create('운영 모델 교체');
  const b = await create('검사 영역 변경');
  const rows = [
    {
      kind: 'inspection',
      id: 'inspection/run-1',
      run: 'run',
      photoId: '1',
      claimedBy: null,
      group: { total: 1, mine: 0, rejected: 0, runCount: 1 },
    },
    {
      kind: 'inspection',
      id: 'inspection/run-2',
      run: 'run',
      photoId: '2',
      claimedBy: null,
      earlierPass: true,
      group: { total: 4, mine: 0, rejected: 0, runCount: 4 },
    },
  ];
  const stop = { projectId: a.id, reason: 'model_not_designated', count: 3, page: 'model' };
  const other = { projectId: b.id, reason: 'inspection_region_changed', count: 4, page: 'region' };
  const outside = { ...stop, projectId: 'outside', count: 99 };
  await page.route(
    (url) => url.pathname.endsWith('/review') && url.searchParams.has('summary'),
    async (route) => {
      const url = new URL(route.request().url());
      if (url.searchParams.has('includeOtherProjects')) {
        const primary = url.pathname.split('/').at(-2)!;
        // 앞선 시험의 프로젝트도 빈 묶음으로 답한다. 빠뜨리면 실제 조회 실패 안내가 함께 나온다.
        const actual = await (await route.fetch()).json();
        const groups = Object.fromEntries(
          Object.keys(actual.otherProjects ?? {}).map((id) => [id, id === a.id ? rows : []]),
        );
        groups[outside.projectId] = [];
        const items = primary === a.id ? rows : [];
        return route.fulfill({
          json: { items, otherProjects: groups, modelStops: [stop, other, outside] },
        });
      }
      if (
        url.pathname.endsWith('/' + a.id + '/review') &&
        url.searchParams.get('kind') !== 'line'
      ) {
        return route.fulfill({
          json: { items: url.searchParams.has('kind') ? [] : rows, modelStops: [stop, other] },
        });
      }
      return route.continue();
    },
  );
  // 홈 요약만 준비 중이어도 받은 확인 목록은 그대로 쓴다.
  await page.route(homeSummary, (route) => route.fulfill(refusal), { times: 1 });
  await page.goto('/');
  const progress = page.getByRole('status').filter({ hasText: preparing });
  await expect(progress).toBeVisible();
  await expect(page.getByRole('alert').filter({ hasText: /오늘 화면/ })).toHaveCount(0);
  const held = page.locator('.held-note').filter({ hasText: '합격 3장 보류' });
  await expect(held).toContainText(a.name);
  await expect(held).toContainText('운영 모델이 바뀌었습니다.');
  const region = page.locator('.held-note').filter({ hasText: '합격 4장 보류' });
  await expect(region).toContainText(b.name);
  await expect(region.getByRole('link')).toHaveAttribute('href', '/p/' + b.id + '/settings/region');
  await expect(page.getByText('합격 99장 보류')).toHaveCount(0);
  await expect(page.locator('.queue-row')).toHaveCount(1);
  await expect(page.locator('.queue-row .st')).toHaveText(/^5장/);
  await expect(page.locator('.queue-row .st')).not.toContainText('장이 있는 검사부터');
  await expect(page.getByText('일부 프로젝트의 할 일을 불러오지 못했습니다.')).toHaveCount(0);
  await look(page, 'home-preparing');
  await expect(progress).toHaveCount(0, { timeout: 12_000 });
  await expect(page.getByRole('alert').filter({ hasText: /오늘 화면/ })).toHaveCount(0);
  await held.scrollIntoViewIfNeeded();
  await look(page, 'holds-today');
  await held.getByRole('link').click();
  await expect(page).toHaveURL('/p/' + a.id + '/operate/model');
  await page.goto('/p/' + a.id + '/operate');
  const todo = page.getByRole('region', { name: '지금 할 일' });
  await expect(todo.locator('.held-note')).toHaveCount(1);
  await expect(todo.locator('.held-note')).toContainText('합격 3장 보류');
  await expect(todo.locator('.op-big')).toHaveText('재검 5장');
  await todo.scrollIntoViewIfNeeded();
  await look(page, 'holds-list');
  await todo.locator('.held-note').getByRole('link').click();
  await expect(page).toHaveURL('/p/' + a.id + '/operate/model');
});
