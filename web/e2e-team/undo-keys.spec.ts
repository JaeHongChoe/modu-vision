import { expect, test, type Page } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { confirmKey } from '../e2e/confirm';
import { partImage, writeFolder } from '../e2e-http/images';

/**
 * 되돌리기와 이전 다음의 키가 보고 있는 사진에 닿는지 실제 팀 서버에서 걷는다. 가짜 서버로는 볼 수 없는 세 가지를 본다:
 * 서버가 되돌리기를 거절하고 목록을 다시 읽어 그 사진이 목록에서 빠진 때, 기록 번호가 바뀌지 않는 두 번째 의견의
 * 되돌리기, 그리고 서버에 실제로 보낸 판정의 수. 사진은 시험이 만든 합성 PNG다.
 * MV_LOOK_DIR을 주면 사람이 볼 화면을 그 폴더에 남긴다 (저장소 밖).
 */
test.skip(!process.env.MV_TEAM_TEST_PASSWORD, 'Requires an isolated team server.');
test.use({ viewport: { width: 1366, height: 768 }, actionTimeout: 20_000 });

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
      for (const { name, data } of files) {
        const bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0));
        form.append('files', new Blob([bytes], { type: 'image/png' }), name);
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

const number = (page: Page) => page.locator('.review h2 .mono');
/** 열린 사진: 검사마다 번호가 1부터라 두 사람 확인이 이어서 여는 다른 검사의 사진은 번호가 같을 수 있다 */
const opened = async (page: Page) =>
  `${new URL(page.url()).pathname} ${await number(page).innerText()}`;
const line = (page: Page) => page.locator('.review-last');
const status = (page: Page) => page.locator('.decide-status');
const READ_ONLY = '방금 판정한 사진입니다. 바꾸려면 확정 되돌리기(Z)를 누르십시오.';
const STORING = '판정을 저장하는 중입니다. 저장된 뒤 다시 누르십시오.';
const undoButton = (page: Page) => line(page).getByRole('button', { name: '확정 되돌리기' });

async function look(page: Page, name: string) {
  const dir = process.env.MV_LOOK_DIR;
  if (!dir) return;
  for (const [width, height] of [
    [1920, 1080],
    [1366, 768],
  ] as const) {
    await page.setViewportSize({ width, height });
    await page.waitForTimeout(300);
    await page.screenshot({ path: join(dir, `${name}-${width}.png`) });
  }
}

/** 이 화면이 서버에 보낸 확정(POST)과 되돌리기(DELETE): 'POST 3'처럼 사진 번호와 함께 */
function sent(page: Page) {
  const seen: string[] = [];
  page.on('request', (request) => {
    const photo = /\/photos\/(\d+)\/decision$/.exec(new URL(request.url()).pathname)?.[1];
    if (photo) seen.push(`${request.method()} ${photo}`);
  });
  return seen;
}

/** 열린 사진을 합격으로 확정하고 번호를 돌려준다. 한 번 더 물으면 다시 누른다. */
async function pass(page: Page) {
  const no = await number(page).innerText();
  const button = page.getByRole('button', { name: '합격으로 확정', exact: true });
  await expect(button).toBeEnabled();
  const recorded = page.waitForResponse(
    (r) => r.request().method() === 'POST' && r.url().endsWith('/decision'),
  );
  await confirmKey(page, 'p');
  const armed = page.locator('.decide-armed');
  await Promise.race([recorded, armed.waitFor()]);
  if ((await armed.count()) && (await number(page).innerText()) === no) {
    await expect(button).toBeEnabled();
    await confirmKey(page, 'Enter');
  }
  expect((await recorded).status()).toBe(200);
  await expect(line(page)).toContainText(`${no} · 합격`);
  return no;
}

/** Z(또는 first)를 누른 직후 300 ms 동안 확정 키를 되풀이한다 */
async function undoThenHammer(page: Page, keys = ['p', 'f'], first = 'z') {
  await page.evaluate(
    async ([again, opening]) => {
      const press = (key: string) => {
        for (const type of ['keydown', 'keyup'])
          (document.activeElement ?? document.body).dispatchEvent(
            new KeyboardEvent(type, {
              key,
              code: `Key${key.toUpperCase()}`,
              bubbles: true,
              cancelable: true,
            }),
          );
      };
      press(opening);
      // 이전·다음이면 화면이 그 사진으로 바뀐 뒤부터 누른다
      if (opening !== 'z')
        for (let i = 0; i < 2; i++) await new Promise((r) => requestAnimationFrame(r));
      const start = performance.now();
      while (performance.now() - start < 300) {
        again.forEach(press);
        await new Promise((r) => setTimeout(r, 15));
      }
    },
    [keys, first] as const,
  );
}

const digits = (no: string) => no.replace(/[^0-9]/g, '');

test('되돌리기와 이전 다음에 누른 키는 보고 있는 사진에만 닿는다', async ({ page, browser }) => {
  test.setTimeout(600_000);
  const work = mkdtempSync(join(tmpdir(), 'undo-keys-'));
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
  ctx.setDefaultTimeout(20_000);
  const second = await ctx.newPage();
  await login(second, username, temporary);
  await second.getByLabel('새 비밀번호', { exact: true }).fill(password);
  await second.getByLabel('새 비밀번호 확인').fill(password);
  await second.getByRole('button', { name: '비밀번호 바꾸기' }).click();
  await expect(second.getByRole('heading', { name: '오늘' })).toBeVisible();
  try {
    const created = await send(page, '/projects', 'POST', {
      name: '되돌린 사진 ' + randomBytes(3).toString('hex'),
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
    const set = async (path: string, method: string, body: object) =>
      expect((await send(page, project + path, method, body)).status).toBe(200);
    await set('/access/assignment', 'PUT', { userId: user.value.id, role: 'inspector' });
    await set('/review/settings', 'PUT', { secondCheckPercent: 0, secondCheckBlind: true });
    // 모델의 확신도와 무관하게 모두 재검으로 보낸다
    await set('', 'PATCH', { reviewThreshold: 1 });
    await set(`/models/${modelId}/active`, 'PUT', { reason: '되돌리기 확인' });
    const inspect = async (seed: number) => {
      const added = await upload(
        page,
        `${project}/models/${modelId}/inspections/upload`,
        Array.from({ length: 7 }, (_, i) => ({
          name: `part-${seed + i}.png`,
          data: partImage(seed + i, i % 3 === 0).toString('base64'),
        })),
      );
      expect(added.status).toBe(202);
      const run = `${project}/inspections/${added.value.id}`;
      await expect
        .poll(async () => (await send(page, run)).value?.state, { timeout: 120_000 })
        .toMatch(/^(completed|needs_review)$/);
      return { run, path: `/p/${id}/operate/inspect/${added.value.id}` };
    };
    const stored = async (run: string, no: string) =>
      (await send(page, `${run}/photos?after=${Number(digits(no)) - 1}&limit=1`)).value.items[0];
    const open = async (as: Page, path: string) => {
      await as.goto(path);
      await as.getByRole('button', { name: '확인 시작', exact: true }).first().click();
      await expect(number(as)).toBeVisible();
    };

    const alone = await inspect(3100);
    const requests = sent(page);
    await test.step('Z 다음의 키: 되돌린 사진이 열리고, 사진을 본 뒤의 합격만 그 사진에 기록된다', async () => {
      await open(page, alone.path);
      const a = await pass(page);
      await expect(number(page)).not.toHaveText(a);
      await page.locator('.review[data-confirm-photo]').waitFor();
      await look(page, '1-after-first-pass');
      requests.length = 0;
      await undoThenHammer(page);
      await expect(number(page)).toHaveText(a);
      await expect(page.getByText(`${a} · 확정을 되돌렸습니다.`, { exact: false })).toBeVisible();
      await expect(page.getByRole('button', { name: '합격으로 확정', exact: true })).toBeEnabled();
      await look(page, '2-after-undo');
      expect(requests).toEqual([`DELETE ${digits(a)}`]);
      expect((await stored(alone.run, a)).decision).toBeNull();
      expect(await pass(page)).toBe(a);
      expect((await stored(alone.run, a)).decision).toBe('OK');
    });

    await test.step('이전으로 연 사진은 읽기만 하고, 다음은 떠나온 사진에서 끝난다', async () => {
      const b = await pass(page);
      await expect(number(page)).not.toHaveText(b);
      const c = await number(page).innerText();
      requests.length = 0;
      await page.keyboard.press('[');
      await expect(number(page)).toHaveText(b);
      await expect(status(page)).toContainText('확정함: 합격');
      await expect(status(page)).toContainText(READ_ONLY);
      await expect(status(page).getByText(READ_ONLY)).toBeInViewport({ ratio: 1 });
      await expect(undoButton(page)).toBeInViewport({ ratio: 1 });
      for (const key of ['p', 'p', 'f']) await confirmKey(page, key);
      await look(page, '3-previous');
      await page.keyboard.press(']');
      await expect(number(page)).toHaveText(c);
      expect(requests).toEqual([]);
    });

    await test.step('거절된 되돌리기: 목록에서 빠진 사진이어도 알림이 말하는 그 사진에 선다', async () => {
      const taken = await pass(page);
      await expect(number(page)).not.toHaveText(taken);
      const refuse = '**/photos/*/decision?*';
      await page.route(refuse, (route) =>
        route.request().method() === 'DELETE'
          ? route.fulfill({
              status: 409,
              contentType: 'application/json',
              body: JSON.stringify({ code: 'revision_conflict', message: '' }),
            })
          : route.fallback(),
      );
      const reread = page.waitForResponse(
        (r) => r.request().method() === 'GET' && /\/photos\?/.test(r.url()),
      );
      requests.length = 0;
      await undoThenHammer(page);
      await reread;
      await expect(page.locator('.toast').first()).toContainText(`${taken} · `);
      // 다시 읽은 목록(재검·불합격)에는 합격으로 확정한 사진이 없다. 그래도 다른 사진이 대신 열리지 않는다.
      await page.waitForTimeout(1_000);
      await expect(number(page)).toHaveText(taken);
      await expect(status(page)).toContainText('확정함: 합격');
      expect(requests).toEqual([`DELETE ${digits(taken)}`]);
      await look(page, '4-undo-refused');
      await page.unroute(refuse);
      requests.length = 0;
      await undoThenHammer(page);
      await expect(
        page.getByText(`${taken} · 확정을 되돌렸습니다.`, { exact: false }),
      ).toBeVisible();
      await expect(number(page)).toHaveText(taken);
      expect(requests).toEqual([`DELETE ${digits(taken)}`]);
      expect(await pass(page)).toBe(taken);
      expect((await stored(alone.run, taken)).decision).toBe('OK');
    });

    await test.step('이견으로 남는 되돌리기: 첫 누름은 그 사진을 열고 묻기만 하며, 본 뒤의 두 번째 누름만 보낸다', async () => {
      const decision = '**/photos/*/decision*';
      const expected: (string | null)[] = [];
      await page.setViewportSize({ width: 1366, height: 768 });
      // 그사이 다른 사람의 확정이 된 사진: 서버는 이 되돌리기가 다른 의견으로 남는다고 답한다
      await page.route(decision, async (route) => {
        if (route.request().method() === 'DELETE') {
          expected.push(new URL(route.request().url()).searchParams.get('records'));
          return route.fulfill({
            status: 409,
            contentType: 'application/json',
            body: JSON.stringify({ code: 'revision_conflict', message: '' }),
          });
        }
        const response = await route.fetch();
        const body = await response.json();
        const answer = JSON.stringify(body).replace(
          '"undoRecords":"undo"',
          '"undoRecords":"disagreement"',
        );
        expect(answer).toContain('"undoRecords":"disagreement"');
        return route.fulfill({ response, body: answer });
      });
      const list = '**/photos?*';
      await page.route(list, async (route) => {
        const response = await route.fetch();
        const body = (await response.text()).replace(
          /"undoRecords":\s*"undo"/g,
          '"undoRecords":"disagreement"',
        );
        return route.fulfill({ response, body });
      });
      const taken = await pass(page);
      await expect(number(page)).not.toHaveText(taken);
      await page.locator('.review[data-confirm-photo]').waitFor();
      requests.length = 0;
      const armed = line(page).locator('.decide-armed');
      // 곧바로 이어 누른 Z와 P·F는 아무것도 보내지 않는다
      await undoThenHammer(page, ['z', 'p', 'f']);
      await expect(number(page)).toHaveText(taken);
      await expect(armed).toContainText('기록하려면 한 번 더 누르십시오.');
      await expect(armed).toBeInViewport({ ratio: 1 });
      expect(requests).toEqual([]);
      await look(page, '5-dispute-asked');
      await page.locator('.review[data-confirm-photo]').waitFor();
      await page.waitForTimeout(600);
      await page.keyboard.press('z');
      await expect.poll(() => requests).toEqual([`DELETE ${digits(taken)}`]);
      expect(expected).toEqual(['disagreement']); // 화면이 알린 기록을 서버에도 말한다
      await expect(number(page)).toHaveText(taken);
      // 이전·다음으로 막 연 사진도 0.4초 보이기 전에는 두 번째 누름을 받지 않는다
      await page.keyboard.press('[');
      await expect(number(page)).not.toHaveText(taken);
      await page.locator('.review[data-confirm-photo]').waitFor();
      requests.length = 0;
      await undoThenHammer(page, ['z'], ']');
      await expect(number(page)).toHaveText(taken);
      await expect(armed).toBeVisible();
      expect(requests).toEqual([]);
      await page.unroute(decision);
      await page.unroute(list);
      await open(page, alone.path);
    });

    await test.step('저장되기 전의 Z는 저장하는 중이라고 말하고, 저장된 뒤의 Z가 되돌린다', async () => {
      let release = () => {};
      const answered = new Promise<void>((resolve) => (release = resolve));
      const decision = '**/photos/*/decision*';
      await page.route(decision, async (route) => {
        await answered;
        await route.fallback();
      });
      const taken = await number(page).innerText();
      requests.length = 0;
      await confirmKey(page, 'f');
      await expect(number(page)).not.toHaveText(taken);
      await page.keyboard.press('z');
      await expect(page.locator('.toast')).toHaveText(STORING);
      await page.keyboard.press('z');
      await expect(page.locator('.toast')).toHaveCount(1);
      await expect(page.locator('.toast')).toHaveText(STORING);
      await look(page, '5-storing');
      expect(requests).toEqual([`POST ${digits(taken)}`]);
      release();
      await expect(line(page)).toContainText(`${taken} · 불합격으로 확정`);
      await page.keyboard.press('z');
      await expect(number(page)).toHaveText(taken);
      await expect(
        page.getByText(`${taken} · 확정을 되돌렸습니다.`, { exact: false }),
      ).toBeVisible();
      expect(requests).toEqual([`POST ${digits(taken)}`, `DELETE ${digits(taken)}`]);
      await page.unroute(decision);
    });

    await test.step('연결이 끊겨 실패한 되돌리기: 그 사진에 서고, 바로 누른 키는 기록되지 않는다', async () => {
      const decision = '**/photos/*/decision?*';
      const taken = await pass(page);
      await expect(number(page)).not.toHaveText(taken);
      await page.route(decision, (route) =>
        route.request().method() === 'DELETE' ? route.abort('failed') : route.fallback(),
      );
      requests.length = 0;
      await undoThenHammer(page);
      await expect(page.locator('.toast').first()).toContainText(`${taken} · `);
      await expect(number(page)).toHaveText(taken);
      await expect(status(page)).toContainText('확정함: 합격');
      expect(requests).toEqual([`DELETE ${digits(taken)}`]);
      expect((await stored(alone.run, taken)).decision).toBe('OK');
      await page.unroute(decision);
      await expect(undoButton(page)).toBeEnabled();
      requests.length = 0;
      await undoThenHammer(page);
      await expect(
        page.getByText(`${taken} · 확정을 되돌렸습니다.`, { exact: false }),
      ).toBeVisible();
      await expect(number(page)).toHaveText(taken);
      expect(requests).toEqual([`DELETE ${digits(taken)}`]);
    });

    await test.step('두 번째 의견의 되돌리기: 기록 번호가 그대로여도 처음부터 다시 잰다', async () => {
      await set('/review/settings', 'PUT', { secondCheckPercent: 100, secondCheckBlind: true });
      const both = await inspect(3200);
      await open(page, both.path);
      const firsts = [await pass(page), await pass(page), await pass(page)];
      await look(page, '5-second-check-first-person');
      // 모델이 불량으로 본 사진의 합격에는 한 줄이 더 있다: 어느 사진에서도 까닭과 단추가 함께 보인다
      for (const no of [...firsts].reverse()) {
        await page.keyboard.press('[');
        await expect(number(page)).toHaveText(no);
        await expect(undoButton(page)).toBeInViewport({ ratio: 1 });
        await expect(
          status(page).getByText('바꾸려면 확정 되돌리기(Z)를 누르십시오.'),
        ).toBeInViewport({ ratio: 1 });
      }
      await look(page, '6-second-check-previous');

      const mine = sent(second);
      await second.goto(both.path);
      await second
        .locator(`[data-inspection-row="${digits(firsts[0]!)}"]`)
        .getByRole('button')
        .first()
        .click();
      await expect(number(second)).toHaveText(firsts[0]!);
      expect(await pass(second)).toBe(firsts[0]);
      const agreed = await stored(both.run, firsts[0]!);
      expect([agreed.decision, agreed.secondCheck]).toEqual(['OK', 'agreed']);
      await expect(number(second)).not.toHaveText(firsts[0]!);
      await second.keyboard.press('[');
      await expect(number(second)).toHaveText(firsts[0]!);
      await second.locator('.review[data-confirm-photo]').waitFor();
      await expect(undoButton(second)).toBeInViewport({ ratio: 1 });
      await look(second, '7-second-person-previous');
      mine.length = 0;
      await undoThenHammer(second);
      await expect(second.locator('.toast').first()).toContainText(`${firsts[0]} · `);
      await expect(number(second)).toHaveText(firsts[0]!);
      await look(second, '8-second-person-after-undo');
      expect(mine).toEqual([`DELETE ${digits(firsts[0]!)}`]);
      const waits = await stored(both.run, firsts[0]!);
      expect(waits.decisionRevision).toBe(agreed.decisionRevision);
      expect(waits.secondCheck).toBe('pending');
      expect(await pass(second)).toBe(firsts[0]);

      // 같은 사람이 다른 창에서 이미 되돌린 동의: 이 창의 되돌리기를 서버가 거절하고 아무것도 기록하지 않는다
      const refusedAfterElsewhere = async (no: string, code: string) => {
        await expect(number(second)).not.toHaveText(no);
        const { policyRevision } = (await send(second, both.run)).value;
        const query = new URLSearchParams({
          revision: String((await stored(both.run, no)).decisionRevision),
          policyRevision,
          records: 'undo',
        });
        const elsewhere = `${both.run}/photos/${digits(no)}/decision?${query}`;
        expect((await send(second, elsewhere, 'DELETE')).status).toBe(200);
        mine.length = 0;
        const refused = second.waitForResponse((r) => r.request().method() === 'DELETE');
        await second.locator('.review[data-confirm-photo]').waitFor();
        await undoThenHammer(second, ['z', 'p', 'f']);
        const answer = await refused;
        expect([answer.status(), (await answer.json()).code]).toEqual([409, code]);
        await expect(number(second)).toHaveText(no);
        expect(mine).toEqual([`DELETE ${digits(no)}`]);
        const still = await stored(both.run, no);
        expect([still.decision, still.secondCheck]).toEqual(['REVIEW', 'pending']);
      };
      // 첫 의견을 가리면 서버는 누구의 기록이 남았는지도 말하지 않는다
      await refusedAfterElsewhere(firsts[0]!, 'no_decision');
      await second.goto(both.path);
      await second
        .locator(`[data-inspection-row="${digits(firsts[1]!)}"]`)
        .getByRole('button')
        .first()
        .click();
      await expect(number(second)).toHaveText(firsts[1]!);
      expect(await pass(second)).toBe(firsts[1]);
      await set('/review/settings', 'PUT', { secondCheckPercent: 100, secondCheckBlind: false });
      await refusedAfterElsewhere(firsts[1]!, 'undo_records_changed');
    });

    await test.step('두 사람 확인: 저장되기 전의 Z와 거절된 되돌리기', async () => {
      await set('/review/settings', 'PUT', { secondCheckPercent: 100, secondCheckBlind: false });
      // 한 장만 판정한 다른 검사를 먼저 맡는다. 그다음은 반드시 앞 검사의 사진이다.
      const extra = await inspect(3800);
      await open(page, extra.path);
      const no = await pass(page);
      const pending = (await send(second, project + '/review?kind=second')).value.items as {
        id: string;
        run: string;
      }[];
      const item = pending.find((entry) => entry.run === extra.run.split('/').at(-1))!.id;
      expect(
        (await send(second, project + '/review/actions', 'POST', { item, action: 'claim' })).status,
      ).toBe(200);
      const answers: string[] = [];
      second.on('request', (request) => {
        if (!/\/review\/actions$/.test(request.url())) return;
        const { action } = request.postDataJSON() as { action: string };
        if (action === 'agree' || action === 'disagree') answers.push(action);
      });
      await second.goto('/');
      await second
        .locator('.queue-row')
        .filter({ hasText: '두 사람 확인' })
        .getByRole('button', { name: /계속 확인/ })
        .click();
      const agree = second.getByRole('button', { name: /판정에 동의/ });
      await expect(agree).toBeEnabled();
      const first = await number(second).innerText();
      const firstOpened = await opened(second);
      expect(firstOpened).toBe(`${extra.path} ${no}`);
      let release = () => {};
      const answered = new Promise<void>((resolve) => (release = resolve));
      const actions = '**/review/actions';
      await second.route(actions, async (route) => {
        const { action } = route.request().postDataJSON() as { action: string };
        if (action === 'agree') await answered;
        await route.fallback();
      });
      await confirmKey(second, 'a');
      const armed = second.locator('.decide-armed');
      await expect.poll(async () => answers.length + (await armed.count())).toBeGreaterThan(0);
      if (!answers.length) {
        await expect(agree).toBeEnabled();
        await confirmKey(second, 'Enter');
      }
      await expect.poll(() => answers).toEqual(['agree']);
      await second.keyboard.press('z');
      await expect(second.locator('.toast')).toHaveText(STORING);
      await look(second, '9-second-check-storing');
      release();
      await expect(line(second).locator('span').first()).toHaveText(
        `다른 검사의 ${first} · 동의로 기록했습니다`,
      );
      await expect.poll(() => opened(second)).not.toBe(firstOpened);
      await second.unroute(actions);
      const nextOpened = await opened(second);
      await second.locator('.review[data-confirm-photo]').waitFor();

      const refuse = '**/photos/*/decision?*';
      await second.route(refuse, (route) =>
        route.fulfill({
          status: 409,
          contentType: 'application/json',
          body: JSON.stringify({ code: 'revision_conflict', message: '되돌리지 못했습니다.' }),
        }),
      );
      const reply = second.waitForResponse((r) => r.request().method() === 'DELETE');
      await undoThenHammer(second, ['a', 'd']);
      expect((await reply).status()).toBe(409);
      await expect(line(second).getByRole('alert')).toBeVisible();
      expect(await opened(second)).toBe(nextOpened);
      expect(answers).toEqual(['agree']);
      await second.unroute(refuse);
      // 거절된 뒤에도 다시 누르면 되돌린다
      await second.waitForTimeout(500);
      await undoThenHammer(second, ['a', 'd']);
      await expect.poll(() => opened(second)).toBe(firstOpened);
      await expect(
        second.getByText(`${first} · 방금 기록한 판정을 되돌렸습니다.`, { exact: false }),
      ).toBeVisible();
      expect(answers).toEqual(['agree']);
    });
  } finally {
    await ctx.close();
    rmSync(work, { recursive: true, force: true });
  }
});
