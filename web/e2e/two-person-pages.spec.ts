import { expect, test, type Page } from '@playwright/test';
import { confirmKey } from './confirm';
import { openFaultApp, readNow, startFolderRun } from './fault-app';

/**
 * 두 사람이 함께 보는 화면이 말하는 것: 저장하지 못한 두 번째 답의 사진, 맡지 못한 까닭, 읽을 수 없어 목록에서 뺀
 * 검사, 다른 검사의 불합격 때문에 재검인 사진. 서버의 답은 시험이 바꾼다.
 */
const sizes = [
  { width: 1366, height: 768 },
  { width: 1920, height: 1080 },
];
const capture = async (page: Page, state: string) => {
  const dir = process.env.MV_REVIEW_CAPTURES;
  if (dir && test.info().repeatEachIndex === 0)
    await page.screenshot({ path: `${dir}/${page.viewportSize()!.width}-${state}.png` });
};
const number = (page: Page) => page.locator('.review h2 .mono');
const today = (page: Page) => page.getByRole('link', { name: /^모두비전 오늘로/ }).click();

async function openReview(page: Page, query: string) {
  await startFolderRun(page, query);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(/^검사를 마쳤지만/, {
    timeout: 20_000,
  });
  await page.getByRole('button', { name: '확인 시작' }).first().click();
  const reject = page.getByRole('button', { name: '불합격으로 확정' });
  for (let i = 0; i < 30 && !(await reject.isVisible()); i++) await page.keyboard.press(']');
  await expect(reject).toBeEnabled();
}

/** 두 장을 먼저 확정하고(가짜 서버에서는 민수가 확정한 것이 된다) 오늘로 간다. */
async function firstAnswers(page: Page) {
  await openReview(page, '?fake=fast&review=second-inspection');
  for (let i = 0; i < 2; i++) {
    const no = await number(page).innerText();
    await confirmKey(page, 'f');
    await expect(page.locator('.review-last')).toContainText(`${no} · `);
  }
  await today(page);
  return page.locator('.queue-row', { hasText: '두 사람 확인' }).first();
}

for (const viewport of sizes)
  test.describe(`두 사람의 화면 ${viewport.width}`, () => {
    test.use({ viewport });

    test('저장하지 못한 두 번째 답의 사진은 다시 열어 볼 때까지 오늘에 이름이 남는다', async ({
      page,
    }) => {
      const row = await firstAnswers(page);
      await row.getByRole('button', { name: /맡고 확인 시작/ }).click();
      const no = (await number(page).innerText()).replace(' ', '\u00a0');
      await page.evaluate(() => {
        const access = window.runFaults.api.projectAccess!;
        const act = access.act.bind(access);
        access.act = async (id, action) => {
          if (action.action !== 'decide') return act(id, action);
          access.act = act;
          throw Object.assign(new Error('서버에 연결하지 못했습니다.'), { code: 'unreachable' });
        };
      });
      await confirmKey(page, 'f');
      // 저장을 기다리지 않고 다음 사진을 열었으므로, 어느 사진의 답이 저장되지 않았는지 이름으로 말한다.
      await expect(page.locator('.review')).toContainText('저장되지 않은 판정이 1장 있습니다');
      await expect(page.locator('.review')).not.toContainText(`${no} · 불합격으로 기록했습니다`);
      await today(page);
      const notice = page.getByRole('status').filter({ hasText: '저장되지 않은 판정' });
      await expect(notice).toContainText('저장되지 않은 판정이 1장 있습니다');
      await expect(notice).toContainText(no);
      await capture(page, 'unsaved-answer');
      await notice.getByRole('button', { name: /다시 확인$/ }).click();
      await expect(number(page)).toHaveText(no.replace('\u00a0', ' '));
      await page.locator('.review[data-confirm-photo]').waitFor();
      await today(page);
      await expect(page.getByRole('heading', { name: '오늘', exact: true })).toBeVisible();
      await expect(notice).toHaveCount(0);
    });

    test('맡지 못한 까닭은 그 줄이 목록에서 사라져도 보인다', async ({ page }) => {
      const row = await firstAnswers(page);
      await expect(row).toBeVisible();
      await page.evaluate(() => {
        const access = window.runFaults.api.projectAccess!;
        access.act = async () => {
          access.today = async (ids) => ({
            groups: Object.fromEntries(ids.map((id) => [id, []])),
            unavailable: {},
          });
          throw new Error('다른 사람이 먼저 맡은 항목입니다.');
        };
      });
      await row.getByRole('button', { name: /맡고 확인 시작/ }).click();
      await expect(page.locator('.queue-row')).toHaveCount(0);
      await expect(page.getByRole('alert')).toContainText('다른 사람이 먼저 맡은 항목입니다.');
      await capture(page, 'claim-refused');
    });

    test('읽을 수 없는 검사의 사진은 몇 장을 뺐는지 말하고 운영 현황의 안내로 보낸다', async ({
      page,
    }) => {
      await openFaultApp(page, '/?fake=fast&review=left-out');
      const line = page.locator('.held-note').filter({ hasText: '읽을 수 없는 검사 2건' }).first();
      await expect(line).toContainText('사진 1,284장은 이 목록에 없습니다.');
      await capture(page, 'left-out');
      await line.getByRole('link', { name: '운영 현황에서 검사 확인' }).click();
      await expect(page).toHaveURL(/\/operate#op-notices$/);
    });

    test('다른 검사의 불합격 때문에 재검인 사진은 그 검사와 사진을 말하고 연다', async ({
      page,
    }) => {
      await openReview(page, '?fake=fast');
      await page.evaluate(() => {
        const run = location.pathname.split('/').pop()!;
        const held = {
          verdict: 'REVIEW',
          recordedVerdict: 'OK',
          decision: null,
          handoutStop: {
            code: 'conflicting_decisions',
            message: '같은 사진에 사람이 내린 판정이 서로 달라 다시 확인해야 합니다.',
          },
          rejectElsewhere: {
            run,
            runDisplayName: '2라인 입고 · 오전 2차 검사',
            photoId: 3,
            photoName: 'DW_20261229_front_000123.png',
          },
        };
        window.runFaults.change.listInspectionRows = ((value: { items: object[] }) => ({
          ...value,
          items: value.items.map((row) => ({ ...row, ...held })),
        })) as never;
      });
      await readNow(page);
      const side = page
        .locator('.review .note-line')
        .filter({ hasText: '불합격으로 판정된 같은 사진' });
      await expect(side).toContainText(
        '검사 2라인 입고 · 오전 2차 검사 · DW_20261229_front_000123.png',
      );
      // 낮은 창에서도 글을 넘기지 않고 보인다.
      await expect(side.getByRole('link')).toBeInViewport({ ratio: 1 });
      await capture(page, 'reject-elsewhere');
      await expect(page.locator('body')).toHaveJSProperty('scrollWidth', viewport.width);
      await side.getByRole('link').click();
      await expect(number(page)).toHaveText('No. 3');
    });
  });
