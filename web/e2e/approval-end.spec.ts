import { expect, test, type Page } from '@playwright/test';

// 도우미가 제안한 일은 내용의 끝이 한 번 보인 뒤에만 승인한다. 가짜 어댑터 위에서 돈다.

const SENTENCE = '내용을 끝까지 확인하면 승인할 수 있습니다.';
const RUNS = '사진 3장을 삭제했습니다.';

/** long: 이 높이에서 카드가 창보다 길어야 하는가. 글꼴 때문에 달라지면 그 사실을 먼저 말하고 멈춘다. */
async function asked(page: Page, height: number, long: boolean) {
  await page.setViewportSize({ width: 1366, height });
  await page.goto('/?fake=fast&assistant=approval');
  await page.getByRole('button', { name: '샘플로 시작' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
  await page.locator('.assistant-toggle').click();
  const panel = page.locator('[data-assistant-panel]');
  await panel.getByLabel('도우미에게 요청').fill('사진 3장을 삭제해 주십시오.');
  await panel.getByRole('button', { name: '보내기', exact: true }).click();
  const card = panel.locator('[data-approval].approval');
  await expect(card.locator('[data-approval-targets] li')).toHaveCount(3);
  const longer = () =>
    card.evaluate((el) => el.clientHeight > el.closest('.ap-body')!.clientHeight);
  await expect.poll(longer, { message: '카드가 창보다 긴가' }).toBe(long);
  return {
    panel,
    card,
    body: panel.locator('.ap-body'),
    yes: card.getByRole('button', { name: '승인하고 실행', exact: true }),
    no: card.getByRole('button', { name: '거절', exact: true }),
  };
}

test('창에 다 들어오는 승인 카드는 안내 없이 바로 승인을 받는다', async ({ page }) => {
  const { card, yes, no, panel } = await asked(page, 1000, false);
  await expect(yes).toBeEnabled();
  await expect(no).toBeEnabled();
  await expect(yes).not.toHaveAttribute('aria-describedby');
  await expect(card.getByText(SENTENCE)).toHaveCount(0);
  await yes.click();
  await expect(panel).toContainText(RUNS);
});

test('긴 승인 카드는 끝을 보기 전의 누름으로 아무 일도 하지 않고, 끝을 본 뒤에 실행한다', async ({
  page,
}) => {
  const { card, yes, no, panel } = await asked(page, 560, true);
  await expect(card.getByText(SENTENCE)).toBeInViewport({ ratio: 1 });
  await expect(yes).toBeInViewport({ ratio: 1 });
  await expect(no).toBeInViewport({ ratio: 1 });
  await expect(yes).toHaveAttribute('aria-disabled', 'true');
  await expect(no).toBeEnabled();
  // 승인을 받기 시작하는 0.4초가 지난 뒤에도, 마우스로도 키보드로도 받지 않는다
  await page.waitForTimeout(700);
  const box = (await yes.boundingBox())!;
  await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
  await yes.focus();
  await page.keyboard.press('Enter');
  await page.waitForTimeout(700);
  await expect(card).toHaveCount(1);
  await expect(panel).not.toContainText(RUNS);
  const more = panel.getByRole('button', { name: '승인 내용 더 보기' });
  await expect(async () => {
    if (await more.count()) await more.click({ timeout: 1000 });
    await expect(card.getByText(SENTENCE)).toHaveCount(0, { timeout: 500 });
  }).toPass({ timeout: 15_000 });
  await expect(card.getByText(SENTENCE)).toHaveCount(0);
  await yes.click();
  await expect(panel).toContainText(RUNS);
});

test('키보드만으로 승인 카드의 끝을 보고 승인한다', async ({ page }) => {
  const { card, yes, body } = await asked(page, 560, true);
  // 닫혀 있는 동안에도 초점을 받고, 이유가 단추의 설명으로 이어진다
  await yes.focus();
  await expect(yes).toBeFocused();
  await expect(yes).toHaveAccessibleDescription(SENTENCE);
  await page.keyboard.press('End');
  await expect(yes).toBeEnabled();
  await expect(yes).toBeFocused();
  await expect(yes).toHaveAccessibleDescription('');
  expect(await body.evaluate((el) => el.scrollTop)).toBeGreaterThan(0);
  await page.keyboard.press('Enter');
  await expect(card).toHaveCount(0);
});

test('끝을 본 뒤에 승인 카드의 내용이 바뀌면 새 끝을 볼 때까지 승인을 다시 닫고 거절은 열어 둔다', async ({
  page,
}) => {
  const { card, yes, no, body } = await asked(page, 560, true);
  const end = () => body.evaluate((el) => (el.scrollTop = el.scrollHeight));
  /** 카드 안에서 끝이 단추 뒤로 들어갈 만큼만 되돌아간다. 맨 위까지 가면 카드가 창 밖에 있다. */
  const back = () =>
    body.evaluate((el) => {
      const below =
        el.getBoundingClientRect().bottom -
        el.querySelector('.approval')!.getBoundingClientRect().bottom;
      el.scrollTop -= Math.max(0, below) + 80;
    });
  await end();
  await expect(yes).toBeEnabled();
  // 되돌아가 읽어도 이미 본 내용은 다시 묻지 않는다
  await back();
  await expect(yes).toBeEnabled();
  await card
    .locator('.tl-lines.affected li')
    .first()
    .evaluate((line) => (line.firstChild!.nodeValue = '선택한 사진 30장을 삭제합니다.'));
  await expect(yes).toHaveAttribute('aria-disabled', 'true');
  await expect(card.getByText(SENTENCE)).toBeVisible();
  await expect(no).toBeEnabled();
  await end();
  await expect(yes).toBeEnabled();
  await back();
  await no.click();
  await expect(card).toHaveCount(0);
});
