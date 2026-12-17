import { expect, test } from '@playwright/test';

// 두 사람 확인(검사 사진): 오늘에서 한 번 맡으면 동의(A)·다른 의견(D)마다 다음 두 사람 확인을 맡아 바로 연다.
// 첫 확인의 확정 단추·되돌리기·이전/다음·남은 재검을 빌려 쓰지 않고, 자기 위치를 보인다. 다 보면 오늘로 돌아간다.
test('두 사람 확인: 단축키로 한 장씩 이어서 확인하고, 첫 확인의 단추와 위치를 보이지 않는다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/operate/inspect?fake=fast&review=second-inspection');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(
    '검사를 마쳤지만 확인할 사진이 남아 있습니다',
    { timeout: 15_000 },
  );
  // 첫 확인: 세 장을 불합격으로 확정한다 (가짜 서버는 이것을 다른 사람이 먼저 확정한 것으로 본다)
  await page.getByRole('button', { name: '확인 시작' }).first().click();
  const reject = page.getByRole('button', { name: '불합격으로 확정' });
  for (let i = 0; i < 30 && !(await reject.isVisible()); i++) await page.keyboard.press(']');
  for (let i = 0; i < 3; i++) {
    await expect(reject).toBeEnabled();
    await page.keyboard.press('f');
    await expect(page.locator('.review-last')).toContainText('기록했습니다');
  }
  await page.getByRole('link', { name: /^모두비전 오늘로/ }).click();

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
  await page.keyboard.press('f');
  await expect(position).toHaveText('1번째 · 남은 3장');

  const first = await heading.innerText();
  await page.keyboard.press('a');
  await expect(position).toHaveText('2번째 · 남은 2장');
  await expect(heading).not.toHaveText(first);
  // 첫 화면으로 돌아가지 않는다
  await expect(page).toHaveURL(/\/operate\/inspect\//);
  const second = await heading.innerText();
  await review.getByRole('textbox', { name: '의견' }).fill('긁힘이 아니라 먼지로 보입니다.');
  await review.getByRole('button', { name: /다른 의견/ }).click();
  await expect(position).toHaveText('3번째 · 남은 1장');
  await expect(heading).not.toHaveText(second);
  // 의견 칸은 다음 사진에서 비어 있다
  await expect(review.getByRole('textbox', { name: '의견' })).toHaveValue('');
  await page.keyboard.press('d');
  // 남은 것이 없으면 오늘로 돌아가 몇 장을 확인했는지 말한다
  await expect(
    page.getByText('두 사람 확인을 모두 마쳤습니다. 이번에 3장을 확인했습니다.'),
  ).toBeVisible();
  await expect(page.locator('.queue-row', { hasText: '두 사람 확인' })).toHaveCount(0);
});
