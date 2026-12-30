import { expect, test, type Page } from '@playwright/test';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { confirmKey } from '../e2e/confirm';
import { partImage, writeFolder } from '../e2e-http/images';

/**
 * 도우미 패널 안에서 누른 키는 뒤의 화면이 받지 않는다. 받으면 P 한 번이 보지 않은 사진의 합격이 된다.
 * 진짜 서버에서 판정을 기록하는 네 화면(한 장씩 확인, 라인 재검, 두 사람 확인, 이견 정리)을 걷고, 기록이 그대로인지
 * 서버에 묻는다. 라인 재검은 이번 버전이 닫아 두므로 라인 연동과 자동 합격을 연 시험용 서버(e2e-line/serve_opened.py)에서
 * 따로 걷고, 나머지 셋은 제품이 나가는 값 그대로인 서버에서 걷는다.
 * 나머지 화면은 e2e/assistant-keys.spec.ts, 키를 듣는 곳의 표는 src/assistant/activity.test.ts에 있다.
 */
test.use({
  viewport: { width: 1440, height: 900 },
  actionTimeout: 30_000,
});

const PASSWORD = process.env.MV_E2E_PASSWORD ?? 'fixture-password-123';
/** 네 화면이 듣는 모든 키. Enter와 Space는 초점이 있는 단추의 것이고 Tab은 초점을 옮긴다. */
const KEYS = [
  ...[
    'p',
    'f',
    'a',
    'd',
    'n',
    'b',
    'u',
    'z',
    'o',
    'j',
    'k',
    '[',
    ']',
    '1',
    '2',
    '9',
    '?',
    '+',
    '-',
    '0',
  ],
  ...['ArrowRight', 'ArrowLeft', 'Control+z', 'Escape', 'P', 'F'],
];

async function send(page: Page, path: string, method = 'GET', body?: object) {
  return page.evaluate(
    async ({ path, method, body }) => {
      const csrf = document.cookie.split('; ').find((p) => p.startsWith('__Host-mv-csrf='));
      const r = await fetch(path.startsWith('/api/') ? path : '/api/v2' + path, {
        method,
        headers: {
          ...(csrf ? { 'X-CSRF-Token': csrf.split('=')[1]! } : {}),
          ...(body ? { 'Content-Type': 'application/json' } : {}),
        },
        body: body ? JSON.stringify(body) : undefined,
      });
      return { status: r.status, value: await r.json().catch(() => null) };
    },
    { path, method, body },
  );
}

async function upload(page: Page, path: string, seeds: number[]) {
  const files = seeds.map((seed) => partImage(seed, false).toString('base64'));
  return page.evaluate(
    async ({ path, files }) => {
      const csrf = document.cookie.split('; ').find((p) => p.startsWith('__Host-mv-csrf='))!;
      const form = new FormData();
      files.forEach((data, i) =>
        form.append(
          'files',
          new Blob([Uint8Array.from(atob(data), (c) => c.charCodeAt(0))], { type: 'image/png' }),
          `part-${i + 1}.png`,
        ),
      );
      const r = await fetch('/api/v2' + path, {
        method: 'POST',
        headers: { 'X-CSRF-Token': csrf.split('=')[1]! },
        body: form,
      });
      return { status: r.status, value: await r.json().catch(() => null) };
    },
    { path, files },
  );
}

async function login(page: Page, user: string) {
  await page.goto('/');
  await page.getByLabel('로그인 아이디').fill(user);
  await page.getByLabel('비밀번호', { exact: true }).fill(PASSWORD);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
  await expect(page.getByLabel(`계정 메뉴 (${user})`, { exact: true })).toBeVisible();
}

const focusInPanel = (page: Page) =>
  page.evaluate(() => !!document.activeElement?.closest('[data-assistant-panel]'));

const TITLE = '도우미에서 누른 키는 뒤의 화면에서 판정을 기록하거나 되돌리거나 닫지 않는다';
for (const line of [false, true])
  test.describe(() => {
    const baseURL = line
      ? process.env.MV_E2E_OPENED_ASSISTANT_URL
      : process.env.MV_E2E_ASSISTANT_URL;
    test.use({ baseURL });
    test(line ? TITLE + ' · 라인 재검' : TITLE, async ({ page, browser }) => {
      test.setTimeout(900_000);
      const work = mkdtempSync(join(tmpdir(), 'assistant-keys-'));
      const other = await browser.newContext({
        baseURL,
        ignoreHTTPSErrors: true,
        viewport: { width: 1440, height: 900 },
      });
      const two = await other.newPage();
      try {
        for (const each of [page, two])
          await each.addInitScript(() => localStorage.setItem('mv-assistant-open', '1'));
        await login(page, 'admin');
        await login(two, 'member');
        // 순서와 관계없이: 앞선 파일이 이미 연결했으면 그대로 쓴다.
        if (!(await send(page, '/assistant/status')).value.configured) {
          await page.goto('/admin/assistant');
          await page.getByLabel('새 API 키').fill('sk-' + crypto.randomUUID());
          await page.getByRole('button', { name: '설정 저장' }).click();
          await expect(page.getByText('설정과 키를 저장했습니다.')).toBeVisible();
        }
        const name = `키 확인 ${Date.now()}`;
        const id: string = (await send(page, '/projects', 'POST', { name, task: 'classification' }))
          .value.id;
        const project = '/projects/' + id;
        await page.goto(`/p/${id}/data`);
        const chooser = page.waitForEvent('filechooser');
        await page.locator('#main').getByRole('button', { name: '폴더 선택' }).click();
        await (
          await chooser
        ).setFiles(writeFolder(join(work, 'train'), 8, ['OK', 'NG'], false, 2100));
        await expect(page.getByText(/사진 16장을 가져왔습니다/)).toBeVisible({ timeout: 60_000 });
        const training = await send(page, project + '/training', 'POST', { speed: 'fast' });
        await expect
          .poll(
            async () => (await send(page, `${project}/jobs/${training.value.id}`)).value?.state,
            {
              timeout: 400_000,
              intervals: [2_000],
            },
          )
          .toBe('done');
        const modelId: string = (await send(page, project)).value.latestModelId;
        const users = (await send(page, '/api/session/users')).value;
        const member = (users.items ?? users.users ?? users).find(
          (u: { username: string }) => u.username === 'member',
        ).id;
        for (const [path, method, body] of [
          ['/access/assignment', 'PUT', { userId: member, role: 'inspector' }],
          ['/review/settings', 'PUT', { secondCheckPercent: 100, secondCheckBlind: false }],
          ['', 'PATCH', { reviewThreshold: 1 }],
          [`/models/${modelId}/active`, 'PUT', { reason: '키 확인' }],
        ] as const)
          expect((await send(page, project + path, method, body)).status, path).toBe(200);

        const inspect = async (seeds: number[]) => {
          const sent = await upload(page, `${project}/models/${modelId}/inspections/upload`, seeds);
          expect(sent.status).toBe(202);
          const run = `${project}/inspections/${sent.value.id}`;
          await expect
            .poll(async () => (await send(page, run)).value?.state, { timeout: 120_000 })
            .toMatch(/^(completed|needs_review)$/);
          const policyRevision: string = (await send(page, run)).value.policyRevision;
          const decide = async (as: Page, photo: number, decision: string, revision = 0) => {
            const path = `${run}/photos/${photo}`;
            await as.evaluate(
              async (p) => (await fetch(`/api/v2${p}/image?view=${Date.now()}`)).arrayBuffer(),
              path,
            );
            await as.waitForTimeout(500);
            return send(as, path + '/decision', 'POST', {
              decision,
              revision,
              policyRevision,
              visibleMs: 900,
            });
          };
          return { id: sent.value.id as string, run, policyRevision, decide };
        };
        const many = await inspect([4000, 4100, 4200]);
        /** 도우미가 카드로 묻는 사진. 화면에는 열지 않는다. */
        const asked = await inspect([4300]);
        const waiting = await inspect([4400, 4500]);
        const split = await inspect([4600]);
        for (const photo of [1, 2])
          expect((await waiting.decide(page, photo, 'OK')).status).toBe(200);
        expect((await split.decide(page, 1, 'OK')).status).toBe(200);
        expect((await split.decide(two, 1, 'NG', 1)).status).toBe(200);
        /** 모든 판정 기록과 그 이력. 도우미에서 누른 키 뒤에 그대로여야 한다. */
        const ledger = async () =>
          JSON.stringify(
            (await send(page, project + '/decisions?limit=200')).value.items.map(
              (r: { decisionId: string; verdict: string; overrideHistory: unknown[] }) => [
                r.decisionId,
                r.verdict,
                r.overrideHistory.length,
              ],
            ),
          );

        /** 화면이 열려 있는 동안 도우미의 네 자리에서 모든 키를 누른다. */
        const quiet = async (as: Page, title: () => Promise<string>) => {
          const panel = as.locator('[data-assistant-panel]');
          const review = as.locator('.review');
          const input = panel.getByLabel('도우미에게 요청');
          const card = panel.locator('[data-approval].approval');
          const refuse = card.getByRole('button', { name: '거절', exact: true });
          const at = { url: as.url(), title: await title(), ledger: await ledger() };
          const sent: string[] = [];
          as.on('request', (request) => {
            const path = new URL(request.url()).pathname;
            if (request.method() !== 'GET' && !/^\/api\/(v2\/)?(assistant|session)\//.test(path))
              sent.push(`${request.method()} ${path}`);
          });
          const press = async (place: string) => {
            expect(await focusInPanel(as), place).toBe(true);
            for (const key of KEYS) await as.keyboard.press(key);
            await as.waitForTimeout(300);
            expect(await focusInPanel(as), place).toBe(true);
            expect(sent, place).toEqual([]);
            expect({ url: as.url(), title: await title(), ledger: await ledger() }, place).toEqual(
              at,
            );
            await expect(review, place).toBeVisible();
            await expect(as.locator('.toast'), place).toHaveCount(0);
            await expect(as.locator('[role="dialog"], [role="alertdialog"]'), place).toHaveCount(0);
          };
          await test.step('Enter로 보낸 뒤', async () => {
            const call = {
              tool: 'review_inspection',
              args: {
                project_id: id,
                jid: asked.id,
                pid: 1,
                body: {
                  decision: 'NG',
                  override: false,
                  revision: 0,
                  policyRevision: asked.policyRevision,
                },
              },
            };
            await input.fill(
              `다른 검사의 사진을 불합격으로 판정하십시오. [호출] ${JSON.stringify(call)}`,
            );
            await input.press('Enter');
            await press('보낸 바로 뒤');
            await expect(refuse).toBeVisible({ timeout: 60_000 });
            await press('카드가 나온 뒤');
          });
          await test.step('카드의 단추와 다른 단추', async () => {
            await refuse.focus();
            await press('거절');
            await panel.getByRole('button', { name: '도우미 멈추기' }).focus();
            await press('도우미 멈추기');
          });
          await test.step('패널의 빈 곳을 누른 뒤', async () => {
            await panel.getByRole('heading', { name: '도우미', exact: true }).click();
            await press('빈 곳');
          });
          await test.step('키보드로 거절하면 초점이 요청 칸으로 간다', async () => {
            await refuse.focus();
            await as.keyboard.press('Enter');
            await expect(card).toHaveCount(0);
            await expect(input).toBeFocused({ timeout: 60_000 });
            await as.keyboard.press('p');
            await expect(input).toHaveValue('p');
            await input.fill('');
          });
          await test.step('새 요청을 누른 뒤', async () => {
            await panel.getByRole('button', { name: '새 요청', exact: true }).focus();
            await as.keyboard.press('Enter');
            await expect(input).toBeFocused();
          });
          expect(sent).toEqual([]);
          expect(await ledger()).toBe(at.ledger);
          return sent;
        };

        if (line) {
          const key: string = (
            await send(page, project + '/inference-keys', 'POST', { name: '키 확인 라인' })
          ).value.key;
          const answer = await page.request.post(
            `/api/v2${project}/models/operating/infer?timeoutSeconds=24&partId=1`,
            {
              headers: { Authorization: 'Bearer ' + key },
              multipart: {
                file: { name: 'line-1.png', mimeType: 'image/png', buffer: partImage(4700, false) },
              },
            },
          );
          expect(answer.status()).toBe(200);
          const received = await answer.json();
          expect(received.verdict).toBe('재검');

          await test.step('라인 재검', async () => {
            await page.goto('/');
            await page.goto(`/p/${id}/operate/inspect/line/${received.decisionId}`);
            await page.getByRole('button', { name: '맡고 확인 시작', exact: true }).click();
            await expect(
              page.getByRole('button', { name: '불합격으로 확정', exact: true }),
            ).toBeEnabled();
            const photo = page.locator('.review p.name');
            const sent = await quiet(page, () => photo.innerText());
            await photo.click();
            await page.keyboard.press('f');
            await expect.poll(() => sent.filter((s) => s.endsWith('/confirmation')).length).toBe(1);
          });

          return;
        }

        await test.step('한 장씩 확인', async () => {
          await page.goto(`/p/${id}/operate/inspect/${many.id}`);
          await page.getByRole('button', { name: '확인 시작', exact: true }).click();
          const photo = page.locator('.review h2 .mono');
          await expect(page.locator('.review[data-confirm-photo]')).toBeVisible();
          const sent = await quiet(page, () => photo.innerText());
          // 화면을 누르면 화면의 키가 다시 판정한다.
          await photo.click();
          await confirmKey(page, 'f');
          await expect.poll(() => sent.filter((s) => s.endsWith('/decision')).length).toBe(1);
        });

        await test.step('두 사람 확인', async () => {
          await two.goto('/');
          await two
            .getByRole('region', { name: '재검 확인' })
            .locator('.queue-row', { hasText: name })
            .filter({ hasText: '두 사람 확인' })
            .getByRole('button', { name: /맡고 확인 시작/ })
            .click();
          await expect(two.getByRole('button', { name: '다른 의견' })).toBeEnabled();
          const title = async () => two.locator('.review h2').first().innerText();
          const sent = await quiet(two, title);
          await two.locator('.review h2').first().click();
          await confirmKey(two, 'd');
          await expect.poll(() => sent.length).toBeGreaterThan(0);
        });

        await test.step('이견 정리: 방금 정리한 것을 되돌리는 Z', async () => {
          await page.goto('/');
          // 정리하면 사진이 재검 목록에서 불합격 목록으로 옮겨 간다. 재검 목록이 먼저 답하면 사진이 어느 목록에도 없는
          // 순간에 확인 화면이 다시 만들어져 Z가 방금 한 정리를 잊는다. 그 결함은 S470이고 되돌리기 키의 작성자가 고친다.
          // 여기서는 키만 보므로 두 목록이 답하는 순서를 정한다. S470이 고쳐지면 이 순서를 없앤다.
          const lists = { asked: 0, answered: 0 };
          const listOf = (url: URL, verdict: string) =>
            url.pathname.endsWith(`/inspections/${split.id}/photos`) &&
            url.searchParams.get('verdict') === verdict;
          page.on('response', (r) => {
            if (listOf(new URL(r.url()), 'NG')) lists.answered += 1;
          });
          await page.route(
            (url) => listOf(url, 'REVIEW'),
            async (route) => {
              const turn = ++lists.asked;
              for (let n = 0; n < 100 && lists.answered < turn; n++) await page.waitForTimeout(50);
              await page.waitForTimeout(100);
              await route.continue();
            },
          );
          await page.goto(`/p/${id}/operate/inspect/${split.id}`);
          await page.locator('[data-inspection-row="1"]').getByRole('button').first().click();
          const form = page.getByRole('form', { name: '이견 정리' });
          await form.getByRole('radio', { name: '불합격', exact: true }).check();
          await form.getByRole('textbox').fill('찍힌 자국을 확인했습니다.');
          await form.getByRole('button', { name: '이견 정리 기록' }).click();
          await expect(page.getByRole('heading', { name: '마지막 이견 정리' })).toBeVisible();
          await expect(page.locator('.toast')).toHaveCount(0, { timeout: 30_000 });
          const sent = await quiet(page, async () =>
            page.locator('.review h2').first().innerText(),
          );
          await page.locator('.review h2').first().click();
          await page.keyboard.press('z');
          await expect.poll(() => sent.length).toBeGreaterThan(0);
          await page.unrouteAll({ behavior: 'ignoreErrors' });
        });
      } finally {
        await other.close();
        rmSync(work, { recursive: true, force: true });
      }
    });
  });
