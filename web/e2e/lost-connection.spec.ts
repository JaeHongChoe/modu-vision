import { expect, test, type Page } from '@playwright/test';
import {
  openFaultApp,
  openLinkedPhoto,
  openRunList,
  readNow,
  setConnection,
  setRefused,
  startFolderRun,
} from './fault-app';

test.describe.configure({ mode: 'parallel' });

const sizes = [
  { width: 1366, height: 768 },
  { width: 1920, height: 1080 },
];
const number = (page: Page) => page.locator('.review h2 .mono');
/** 저장하지 못했거나, 저장되었는지 모르는 판정의 안내 */
const failed = (page: Page) => page.locator('.unsaved-decisions[role="status"]:not(:empty)');
const attempts = (page: Page) =>
  page.evaluate(() => window.runFaults.asked.decideInspection.length);
const capture = async (page: Page, state: string) => {
  const dir = process.env.MV_REVIEW_CAPTURES;
  if (dir && test.info().repeatEachIndex === 0)
    await page.screenshot({ path: `${dir}/${page.viewportSize()!.width}-${state}.png` });
};

async function storeVerdict(page: Page, photo: string, decision: 'OK' | 'NG') {
  await page.evaluate(
    async ({ id, decision }) => {
      const { api } = window.runFaults;
      const run = await api.getInspection('recent-screw', location.pathname.split('/').pop()!);
      const rows = await api.listInspectionRows('recent-screw', run.id, {
        after: id - 1,
        limit: 1,
      });
      await api.decideInspection('recent-screw', run.id, id, decision, {
        revision: rows.items[0]!.decisionRevision,
        policyRevision: run.policyRevision,
      });
    },
    { id: Number(photo.split(' ')[1]), decision },
  );
}

async function openReview(page: Page) {
  await startFolderRun(page);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(/^검사를 마쳤지만/, {
    timeout: 20_000,
  });
  await page.getByRole('button', { name: '확인 시작' }).first().click();
  await number(page).waitFor();
  for (let i = 0; i < 5 && !(await page.locator('.decide-btn.fail').count()); i++)
    await page.keyboard.press(']');
  await expect(page.locator('.decide-btn.fail')).toBeEnabled();
}

for (const viewport of sizes)
  test.describe(`연결과 저장 ${viewport.width}`, () => {
    test.use({ viewport });
    test('프로젝트를 다시 읽을 때 서버 오류이면 사진을 유지하고 삭제되면 닫는다', async ({
      page,
    }) => {
      await openReview(page);
      const photo = await number(page).innerText();
      const attempts = () => page.evaluate(() => window.runFaults.asked.getProject.length);
      const before = await attempts();
      await setRefused(page, {
        getProject: { code: 'http-503', message: '잠시 후 다시 시도하십시오.' },
      });
      await readNow(page);
      await expect.poll(attempts).toBeGreaterThan(before);
      await expect(number(page)).toHaveText(photo);
      await setRefused(page, {
        getProject: { code: 'not_found', message: '프로젝트를 찾을 수 없습니다.' },
      });
      await readNow(page);
      await expect(page.getByText('프로젝트를 찾을 수 없습니다.').first()).toBeVisible();
      await expect(number(page)).toHaveCount(0);
      await expect(page.getByRole('button', { name: '다시 시도' })).toHaveCount(0);
      await capture(page, 'gone');
    });

    for (const key of ['p', 'f'])
      test(`${key} 저장 실패 후 안내가 남고 연결을 복구해도 직접 눌러야 저장한다`, async ({
        page,
      }) => {
        await openReview(page);
        const first = await number(page).innerText();
        const reject = page.locator('.decide-btn.fail');
        const place = await reject.boundingBox();
        await setConnection(page, false);
        await page.keyboard.press(key);
        if (key === 'p') {
          await expect(page.locator('.decide-armed')).toBeVisible();
          await expect(page.locator('.decide-btn.pass')).toBeEnabled();
          await page.keyboard.press('Enter');
        }
        // 연결이 끊겨 다시 읽지도 못했다: 저장되지 않았다고 단정하지 않는다.
        await expect(failed(page)).toContainText(
          `저장되었는지 확인하지 못한 판정이 1장 있습니다: ${first}`,
        );
        await expect(page.locator('.run-read-notice')).toContainText('판정을 저장할 수 없습니다');
        await expect(number(page)).not.toHaveText(first);
        const second = await number(page).innerText();
        await expect(page.locator('.toast')).toHaveCount(0, { timeout: 8000 });
        await expect(failed(page)).toBeInViewport({ ratio: 1 });
        await expect(page.locator('.review-image')).toBeInViewport({ ratio: 1 });
        for (const button of await page.locator('.decide-btn').all()) {
          await expect(button).toBeDisabled();
          await expect(button).toBeInViewport({ ratio: 1 });
        }
        expect(await reject.boundingBox()).toEqual(place);
        await capture(page, 'offline-' + key);
        await page.keyboard.press('p');
        await page.keyboard.press('f');
        await expect(number(page)).toHaveText(second);
        await page.keyboard.press(']');
        await expect(number(page)).not.toHaveText(second);
        const shown = await number(page).innerText();
        await setConnection(page, true);
        await readNow(page);
        await page.locator('.run-read-notice').waitFor({ state: 'hidden' });
        await page.keyboard.press('f');
        await expect(reject).toBeEnabled();
        await expect(number(page)).toHaveText(shown);
        expect(await attempts(page)).toBe(1);
        await capture(page, 'restored');
        await page.keyboard.press('Escape');
        await expect(failed(page)).toContainText(first);
        await expect(failed(page)).toBeInViewport({ ratio: 1 });
        await capture(page, 'list');
        await page.getByRole('button', { name: first + ' 다시 확인' }).click();
        await expect(number(page)).toHaveText(first);
        await expect(reject).toBeEnabled();
        await page.keyboard.press('f');
        await expect(failed(page)).toHaveCount(0);
        expect(await attempts(page)).toBe(2);
      });

    for (const flag of ['settledPassAsks', 'rejectOnly'])
      test(`${flag}의 기존 합격은 저장하지 못한 불합격을 지우지 않는다`, async ({ page }) => {
        await startFolderRun(page);
        await expect(page.getByRole('heading', { level: 1 })).toHaveText(/^검사를 마쳤지만/, {
          timeout: 20_000,
        });
        await page.evaluate((flag) => {
          window.runFaults.change.listInspectionRows = (rows: {
            items: { id: number; decision: string | null }[];
          }) => ({
            ...rows,
            items: rows.items.map((row) =>
              row.id === 5 && !row.decision ? { ...row, decision: 'OK', [flag]: true } : row,
            ),
          });
        }, flag);
        await openLinkedPhoto(page, '5');
        const reject = page.locator('.decide-btn.fail');
        await expect(number(page)).toHaveText('No. 5');
        await expect(reject).toBeEnabled();
        if (flag === 'rejectOnly') await expect(page.locator('.decide-btn.pass')).toHaveCount(0);
        await setConnection(page, false);
        await reject.click();
        await expect(failed(page)).toContainText('No. 5');
        await setConnection(page, true);
        await readNow(page);
        await page.locator('.run-read-notice [role=alert]').waitFor({ state: 'hidden' });
        await expect(failed(page)).toContainText('No. 5');
        // 링크 상단 안내 때문에 움직인 단추는 0.4초 동안 누름을 받지 않는다.
        await page.waitForTimeout(600);
        await page.getByRole('button', { name: 'No. 5 다시 확인' }).click();
        await expect(number(page)).toHaveText('No. 5');
        await expect(reject).toBeEnabled();
        await capture(page, flag);
        await reject.click();
        await expect(failed(page)).toHaveCount(0);
        expect(await attempts(page)).toBe(2);
      });

    for (const decision of ['OK', 'NG'] as const)
      test(`불합격 저장 실패 뒤 다른 사람이 ${decision} 판정을 저장한다`, async ({ page }) => {
        await openReview(page);
        const photo = await number(page).innerText();
        await setConnection(page, false);
        await page.keyboard.press('f');
        await expect(failed(page)).toContainText(photo);
        await storeVerdict(page, photo, decision);
        await setConnection(page, true);
        await readNow(page);
        if (decision === 'OK') {
          await expect(page.locator('.decide-btn.fail')).toBeEnabled();
          await expect(failed(page)).toContainText(photo);
          await page.getByRole('button', { name: photo + ' 다시 확인' }).click();
          await expect(number(page)).toHaveText(photo);
          await expect(page.locator('.decide-saved')).toContainText('합격');
          await capture(page, 'other-pass');
        }
        await expect(failed(page)).toHaveCount(0);
        expect(await attempts(page)).toBe(1);
      });

    test('불합격을 저장하고 응답만 잃으면 다음 조회에서 안내를 지운다', async ({ page }) => {
      await openReview(page);
      const photo = await number(page).innerText();
      await setConnection(page, false);
      await page.evaluate(() => {
        const faults = window.runFaults;
        delete faults.refuse.decideInspection;
        faults.change.decideInspection = () => {
          throw new Error('응답이 끊겼습니다.');
        };
      });
      await page.keyboard.press('f');
      await expect(failed(page)).toContainText(photo);
      await setConnection(page, true);
      await readNow(page);
      await expect(failed(page)).toHaveCount(0);
      expect(await attempts(page)).toBe(1);
    });

    test('사진 없는 기록의 처리 완료가 실패하면 입력한 내용으로 다시 닫는다', async ({ page }) => {
      await startFolderRun(page);
      await expect(page.getByRole('heading', { level: 1 })).toHaveText(/^검사를 마쳤지만/, {
        timeout: 20_000,
      });
      await page.evaluate(() => {
        const { change, instead } = window.runFaults;
        let handled: { note: string; by: string; at: string } | null = null;
        let record = {};
        change.listInspectionRows = (rows: { items: { id: number }[] }) => ({
          ...rows,
          items: rows.items.map((row) => {
            if (row.id !== 5) return row;
            record = { ...row, reason: 'removed_before_inspection', handled };
            return record;
          }),
        });
        instead.closeInspectionRecord = (_p, _run, _id, note: string) => {
          handled = { note, by: '검사자', at: new Date().toISOString() };
          return { ...record, handled };
        };
      });
      await openLinkedPhoto(page, '5');
      const note = '부품을 분리했습니다.';
      const input = page.getByLabel('부품 처리 내용');
      const close = page.getByRole('button', { name: '처리 완료로 닫기' });
      await input.fill(note);
      await expect(close).toBeEnabled();
      await setConnection(page, false);
      await close.click();
      await expect(failed(page)).toContainText('No. 5');
      await expect(number(page)).not.toHaveText('No. 5');
      await setConnection(page, true);
      await readNow(page);
      await page.locator('.run-read-notice [role=alert]').waitFor({ state: 'hidden' });
      await page.waitForTimeout(600);
      await page.getByRole('button', { name: 'No. 5 다시 확인' }).click();
      await expect(input).toHaveValue(note);
      await expect(close).toBeEnabled();
      await capture(page, 'closure');
      await close.click();
      await expect(failed(page)).toHaveCount(0);
      expect(await page.evaluate(() => window.runFaults.asked.closeInspectionRecord.length)).toBe(
        2,
      );
    });

    test('보기 전용 목록과 사진은 연결이 끊겨도 판정 안내를 하지 않는다', async ({ page }) => {
      await openRunList(page, 'viewer');
      await page.getByRole('link', { name: /열기/ }).click();
      await expect(page.locator('.inspector-results tbody tr').first()).toBeVisible();
      for (const state of ['list', 'photo']) {
        if (state === 'photo') {
          await openLinkedPhoto(page, '5');
          await expect(page.locator('.review strong.mono').first()).toHaveText('No. 5');
        }
        await setConnection(page, false);
        await readNow(page);
        const notice = page.locator('.run-read-notice [role=alert]');
        await expect(notice).toContainText('마지막으로 읽은 내용');
        await expect(notice).not.toContainText('판정을 저장할 수 없습니다');
        await capture(page, 'viewer-' + state);
        await setConnection(page, true);
        await readNow(page);
        await expect(notice).toHaveCount(0);
      }
    });

    test('행을 다시 읽으면 사진을 한 번 다시 요청하고 다른 실패는 직접 재시도한다', async ({
      page,
    }) => {
      await startFolderRun(page);
      await expect(page.getByRole('heading', { level: 1 })).toHaveText(/^검사를 마쳤지만/, {
        timeout: 20_000,
      });
      let available = false;
      await page.route('**/retry-photo.png*', (route) =>
        available
          ? route.fulfill({
              contentType: 'image/svg+xml',
              body: '<svg xmlns="http://www.w3.org/2000/svg" width="320" height="240"><circle cx="160" cy="120" r="80" fill="gray"/></svg>',
            })
          : route.abort(),
      );
      await page.evaluate(() => {
        const { api } = window.runFaults;
        const viewUrl = api.inspectionViewUrl;
        api.inspectionViewUrl = (...args) =>
          args[2] === 5 ? '/retry-photo.png' : viewUrl.apply(api, args);
      });
      await openLinkedPhoto(page, '5');
      const retry = page.locator('.review-image-failed button');
      await expect(retry).toHaveText('다시 시도');
      await expect(page.locator('.review-image-failed')).toContainText(
        '부품을 따로 보관한 뒤 담당자에게',
      );
      await expect(page.locator('.decide-btn.fail')).toBeDisabled();
      await setConnection(page, false);
      await readNow(page);
      await expect(page.locator('.run-read-notice [role=alert]')).toBeVisible();
      await expect(retry).toBeVisible();
      await capture(page, 'photo-failed');
      available = true;
      await setConnection(page, true);
      await readNow(page);
      await expect(page.locator('.decide-btn.fail')).toBeEnabled();
      await expect(retry).toHaveCount(0);
      await expect(number(page)).toHaveText('No. 5');
      await capture(page, 'photo-restored');
    });

    test('기준 변경으로 저장되지 않은 세 장과 다섯 장, 다른 사람의 확정', async ({ page }) => {
      await openReview(page);
      await setRefused(page, { decideInspection: { code: 'policy_changed', message: '' } });
      const ids: string[] = [];
      for (let n = 1; n <= 5; n++) {
        await expect(page.locator('.decide-btn.fail')).toBeEnabled();
        ids.push(await number(page).innerText());
        await page.keyboard.press('f');
        await expect(failed(page)).toContainText(`판정이 ${n}장`);
        await expect(page.locator('.toast')).toContainText('판정 기준이 다른 곳에서 바뀌어');
        if (n === 3 || n === 5) {
          await expect(failed(page)).toContainText(
            ids.slice(0, 3).join(', ') + (n === 5 ? ' 외 2장' : ''),
          );
          await capture(page, 'unsaved-' + n);
        }
      }
      expect(new Set(ids).size).toBe(5);
      await setRefused(page, {});
      await storeVerdict(page, ids[0]!, 'NG');
      await readNow(page);
      await expect(failed(page)).toContainText(
        `판정이 4장 있습니다: ${ids.slice(1, 4).join(', ')} 외 1장`,
      );
      await expect(page.getByRole('button', { name: ids[1] + ' 다시 확인' })).toBeVisible();
    });
  });

for (const viewport of [...sizes, { width: 1093, height: 768 }])
  test(`폴더 감시의 첫 재검과 마지막 확정, 중지 대기 수와 중단 안내 ${viewport.width}`, async ({
    page,
  }) => {
    await page.setViewportSize(viewport);
    await page.addInitScript(() => localStorage.setItem('mv-assistant-open', '0'));
    await openFaultApp(page, '/p/recent-screw/operate/inspect?fake=fast&role=admin');
    await page.getByRole('link', { name: '검사', exact: true }).first().waitFor();
    await page.evaluate(async () => {
      const { api, change } = window.runFaults;
      const run = await api.site!.startWatch('recent-screw', { folder: '2라인 입고' });
      const state = document.body.dataset;
      state.empty = 'yes';
      change.getInspection = (value: object) => ({
        ...value,
        queueLength: state.empty ? 0 : 3,
        ...(state.empty ? { reviewCount: 0, unconfirmedPassCount: 0 } : { reviewCount: 1 }),
        ...(state.interrupted
          ? {
              state: 'failed',
              stopReason:
                '폴더 연결이 끊겨 실시간 검사가 중단되었습니다. 입력 폴더에 다시 연결할 수 있는지 확인하십시오. 폴더를 열 수 없으면 관리자에게 폴더 위치와 서버의 읽기 권한을 확인해 달라고 요청하십시오.',
            }
          : {}),
      });
      change.listInspectionRows = (rows: { items: { id: number }[] }) => ({
        ...rows,
        items: rows.items.filter((row) => row.id === 5),
      });
      change.decideInspection = (value: object) => {
        state.empty = 'yes';
        return value;
      };
      history.pushState({ key: 'watch', idx: 9 }, '', location.pathname + '/' + run.id);
      dispatchEvent(new PopStateEvent('popstate', { state: history.state }));
    });
    const stop = page.getByRole('button', { name: '감시 중지', exact: true });
    const start = page.getByRole('button', { name: '확인 시작', exact: true });
    const dialog = page.getByRole('alertdialog');
    // 기다리는 사진이 없으면 확인 시작도, 없다는 안내도 두지 않는다
    await expect(stop).toBeEnabled();
    await expect(start).toHaveCount(0);
    const place = await stop.boundingBox();
    await capture(page, 'empty');
    await stop.click();
    await expect(dialog).not.toContainText('검사 대기 중인 파일');
    await capture(page, 'stop-empty');
    await page.keyboard.press('Escape');
    await page.evaluate(() => delete document.body.dataset.empty);
    await expect(start).toBeEnabled({ timeout: 15000 });
    expect(await stop.boundingBox()).toEqual(place);
    const before = await start.boundingBox();
    await capture(page, 'waiting');
    await stop.click();
    await expect(dialog).toContainText('검사 대기 중인 파일 3개는 판정하지 않습니다.');
    await capture(page, 'stop');
    await page.keyboard.press('Escape');
    await page.evaluate(() => {
      document.body.dataset.interrupted = 'yes';
    });
    const warning = page.getByRole('alert').filter({ hasText: '폴더 연결이 끊겨' });
    await expect(warning).toBeVisible();
    expect(
      await warning.evaluate((node) => {
        const range = document.createRange();
        range.selectNodeContents(node);
        return new Set([...range.getClientRects()].map((r) => r.top)).size;
      }),
    ).toBe(2);
    expect(await start.boundingBox()).toEqual(before);
    // 멈춘 감시는 멈췄다고 말한다
    await expect(page.locator('.watch-panel .pill')).toHaveText('멈춤');
    await expect(page.getByRole('button', { name: '다시 시작', exact: true })).toBeVisible();
    await capture(page, 'interrupted');
    await page.evaluate(() => delete document.body.dataset.interrupted);
    await readNow(page);
    // 연결이 돌아와 다시 받으면 멈춤이 남지 않는다
    await expect(page.locator('.watch-panel .pill')).toHaveText('받는 중');
    await expect(page.getByRole('button', { name: '일시 정지', exact: true })).toBeVisible();
    await start.click();
    await page.locator('.decide-btn.fail').click();
    await expect(page.locator('.review-last')).toContainText('서버에 기록했습니다');
    await page.keyboard.press('Escape');
    await expect(start).toHaveCount(0);
    expect(await stop.boundingBox()).toEqual(place);
  });
