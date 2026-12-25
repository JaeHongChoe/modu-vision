import { expect, test, type Page } from '@playwright/test';
import { confirmKey, slowContinuation } from './confirm';

// 두 사람 확인(검사 사진): 오늘에서 한 번 맡으면 한 장을 판정할 때마다 다음 두 사람 확인을 맡아 바로 연다.
// 첫 확인의 확정 단추·되돌리기·이전/다음·남은 재검을 빌려 쓰지 않고, 자기 위치를 보인다. 다 보면 오늘로 돌아간다.
// 처음 설정(첫 확인자의 이름과 의견 표시 안 함)에서는 첫 의견을 보이지 않고 합격(P)·불합격(F)을 직접 고른다.
// 첫 확인자의 이름과 의견을 표시하는 프로젝트(?review=second-inspection-shown)에서는 첫 판정을 보이고 동의(A)·다른 의견(D)을 고른다.

/** 세 장을 불합격으로 먼저 확정하고(가짜 서버는 민수가 확정한 것으로 본다) 오늘에서 두 사람 확인을 맡는다. */
async function openSecondCheck(page: Page, scene: string) {
  await page.goto(`/p/recent-screw/operate/inspect?fake=fast&review=${scene}`);
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(
    '검사를 마쳤지만 확인할 사진이 남아 있습니다',
    { timeout: 15_000 },
  );
  const run = /\/inspect\/([^/?]+)/.exec(page.url())?.[1] as string;
  await page.getByRole('button', { name: '확인 시작' }).first().click();
  const reject = page.getByRole('button', { name: '불합격으로 확정' });
  for (let i = 0; i < 30 && !(await reject.isVisible()); i++) await page.keyboard.press(']');
  for (let i = 0; i < 3; i++) {
    await expect(reject).toBeEnabled();
    await confirmKey(page, 'f');
    await expect(page.locator('.review-last')).toContainText('기록했습니다');
  }
  await page.getByRole('link', { name: /^모두비전 오늘로/ }).click();
  // Record when each photo is first drawn. Do not wait for the enabled button before testing.
  await page.evaluate(() => {
    let start = 0;
    const observer = new MutationObserver(() => {
      const review = document.querySelector<HTMLElement>('.review');
      if (!review || !review.querySelector('.review-image[aria-busy="false"]')) {
        start = 0;
        return;
      }
      if (!start) start = performance.now();
      if (review.hasAttribute('data-confirm-photo') && !review.hasAttribute('data-first-dwell'))
        review.setAttribute('data-first-dwell', String(performance.now() - start));
    });
    observer.observe(document.body, { childList: true, subtree: true, attributes: true });
  });
  return run;
}

/** 다른 의견이 나온 두 장은 첫 확정이 풀려 재검으로 돌아오고, 한 장씩 확인에서 돌아온 이유를 말한다. */
async function expectReturned(page: Page, run: string) {
  await page.evaluate((path) => {
    window.history.pushState({}, '', path);
    window.dispatchEvent(new PopStateEvent('popstate'));
  }, `/p/recent-screw/operate/inspect/${run}`);
  await page.getByRole('radio', { name: /^전체/ }).check({ force: true });
  const back = page
    .locator('table.run-table tbody tr')
    .filter({ hasText: '두 사람 확인에서 의견이 갈려 재검 대기' });
  await expect(back).toHaveCount(2);
  await back.first().locator('.row-open').click();
  await expect(
    page
      .getByRole('note')
      .filter({ hasText: '두 사람 확인에서 의견이 갈렸습니다. 사진을 다시 확인하십시오.' }),
  ).toBeVisible();
  await expect(page.getByRole('button', { name: '불합격으로 확정' })).toBeEnabled();
}

test('두 사람 확인: 첫 확인자의 이름과 의견을 보이지 않고 합격·불합격을 직접 고르며, 한 장씩 이어서 확인한다', async ({
  page,
}) => {
  const run = await openSecondCheck(page, 'second-inspection');
  const row = page.locator('.queue-row', { hasText: '두 사람 확인' }).first();
  await expect(row).toContainText('3장');
  await expect(row).toContainText('첫 사진 · 민수님이 먼저 확인함');
  await expect(row).not.toContainText('불합격');
  await row.getByRole('button', { name: /맡고 확인 시작/ }).click();
  await expect(page.getByRole('heading', { name: '두 사람 확인', level: 1 })).toBeVisible();
  const review = page.getByLabel('한 장씩 확인');
  const heading = review.locator('h2 .mono');
  const position = page.getByLabel('두 사람 확인 위치');
  await expect(position).toHaveText('1번째 · 남은 3장');
  await expect(review).toContainText('첫 확인자의 이름과 의견은 판정을 저장한 뒤 표시합니다.');
  await expect(review).not.toContainText('민수');
  await expect(review).toContainText('이 사진을 직접 판정하십시오.');
  await expect(review).not.toContainText('먼저 확정한 판정');
  // 현재 판정은 모든 사람에게 같게 표시한다
  await expect(review.locator('.review-verdict')).toContainText('불합격');
  await expect(review.getByRole('button', { name: /동의/ })).toHaveCount(0);
  await expect(review.getByRole('button', { name: '불합격으로 확정' })).toHaveCount(0);
  await expect(review.getByRole('button', { name: '확정 되돌리기' })).toHaveCount(0);
  await expect(review.getByRole('group', { name: '사진 넘기기' })).toHaveCount(0);
  // A·D는 아무것도 하지 않는다
  await confirmKey(page, 'a');
  expect(Number(await review.getAttribute('data-first-dwell'))).toBeGreaterThanOrEqual(400);
  await expect(position).toHaveText('1번째 · 남은 3장');

  // 첫 판정과 같은 불합격: 동의로 기록된다
  const first = await heading.innerText();
  await confirmKey(page, 'f');
  await expect(position).toHaveText('2번째 · 남은 2장');
  await expect(heading).not.toHaveText(first);
  await expect(page).toHaveURL(/\/operate\/inspect\//);
  // 단추로 고른 합격: 다른 의견으로 기록된다
  const second = await heading.innerText();
  await review.getByRole('textbox', { name: '의견' }).fill('긁힘이 아니라 먼지로 보입니다.');
  await review.getByRole('button', { name: /^합격/ }).click();
  await expect(position).toHaveText('3번째 · 남은 1장');
  await expect(heading).not.toHaveText(second);
  await expect(review.getByRole('textbox', { name: '의견' })).toHaveValue('');
  await confirmKey(page, 'p');
  await expect(
    page.getByText('두 사람 확인을 모두 마쳤습니다. 이번에 3장을 확인했습니다.'),
  ).toBeVisible();
  await expect(page.locator('.queue-row', { hasText: '두 사람 확인' })).toHaveCount(0);
  await expectReturned(page, run);
});

test('두 사람 확인: 첫 확인자의 이름과 의견을 표시하는 프로젝트는 첫 판정을 보이고 동의·다른 의견을 받는다', async ({
  page,
}) => {
  const run = await openSecondCheck(page, 'second-inspection-shown');
  const row = page.locator('.queue-row', { hasText: '두 사람 확인' }).first();
  await expect(row).toContainText('3장');
  await expect(row).toContainText('첫 사진 · 민수님이 먼저 확인함 · 불합격');
  await row.getByRole('button', { name: /맡고 확인 시작/ }).click();
  await expect(page.getByRole('heading', { name: '두 사람 확인', level: 1 })).toBeVisible();
  const review = page.getByLabel('한 장씩 확인');
  const heading = review.locator('h2 .mono');
  const position = page.getByLabel('두 사람 확인 위치');
  await expect(position).toHaveText('1번째 · 남은 3장');
  await expect(review).toContainText('민수님이 먼저 확정한 판정: 불합격');
  // 첫 확인의 단추·되돌리기·넘기기·남은 재검은 없다
  await expect(review.getByRole('button', { name: '불합격으로 확정' })).toHaveCount(0);
  await expect(review.getByRole('button', { name: '확정 되돌리기' })).toHaveCount(0);
  await expect(review.getByRole('group', { name: '사진 넘기기' })).toHaveCount(0);
  await expect(review.locator('.review-remaining')).toHaveCount(0);
  await expect(review).not.toContainText('잘못 눌렀다면 되돌릴 수 있으며');
  await expect(review).not.toContainText('재검, 불합격, 확정한 재검, 합격 순서입니다.');
  // F는 아무것도 하지 않는다
  await confirmKey(page, 'f');
  expect(Number(await review.getAttribute('data-first-dwell'))).toBeGreaterThanOrEqual(400);
  await expect(position).toHaveText('1번째 · 남은 3장');

  const first = await heading.innerText();
  await confirmKey(page, 'a');
  await expect(position).toHaveText('2번째 · 남은 2장');
  await expect(heading).not.toHaveText(first);
  await expect(page).toHaveURL(/\/operate\/inspect\//);
  const second = await heading.innerText();
  await review.getByRole('textbox', { name: '의견' }).fill('긁힘이 아니라 먼지로 보입니다.');
  await review.getByRole('button', { name: /다른 의견/ }).click();
  await expect(position).toHaveText('3번째 · 남은 1장');
  await expect(heading).not.toHaveText(second);
  await expect(review.getByRole('textbox', { name: '의견' })).toHaveValue('');
  await confirmKey(page, 'd');
  await expect(
    page.getByText('두 사람 확인을 모두 마쳤습니다. 이번에 3장을 확인했습니다.'),
  ).toBeVisible();
  await expect(page.locator('.queue-row', { hasText: '두 사람 확인' })).toHaveCount(0);
  await expectReturned(page, run);
});

test('두 사람 확인에서 늦은 두 번째 클릭은 다음 사진의 판정을 기록하지 않는다', async ({
  page,
}) => {
  await openSecondCheck(page, 'second-inspection');
  const row = page.locator('.queue-row', { hasText: '두 사람 확인' }).first();
  await row.getByRole('button', { name: /맡고 확인 시작/ }).click();
  const review = page.getByLabel('한 장씩 확인');
  const pass = review.getByRole('button', { name: /^합격/ });
  const position = page.getByLabel('두 사람 확인 위치');
  await pass.click();
  await expect(position).toHaveText('2번째 · 남은 2장');
  const heading = review.locator('h2 .mono');
  const second = await heading.innerText();
  await slowContinuation(pass);
  await expect(review).toContainText('이 사진을 직접 판정하십시오.');
  await expect(position).toHaveText('2번째 · 남은 2장');
  await expect(heading).toHaveText(second);
  // 보조 기술의 단일 활성화는 그대로 받습니다.
  await pass.dispatchEvent('click', { detail: 0 });
  await expect(position).toHaveText('3번째 · 남은 1장');
});
