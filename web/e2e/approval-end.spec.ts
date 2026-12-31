import { expect, test, type Locator, type Page } from '@playwright/test';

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
  await expect(yes).not.toHaveAttribute('aria-disabled');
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
  // 글이 보이는 높이씩 내려간다. 남은 거리에 드는 만큼보다 더 누르게 하지 않는다.
  const presses = await card.evaluate((el) => {
    const area = el.closest('.ap-body')!;
    const seen = area.clientHeight;
    const rest = el.getBoundingClientRect().bottom - area.getBoundingClientRect().top - seen + 8;
    return rest <= seen ? 1 : 1 + Math.ceil((rest - seen) / (seen - 24));
  });
  for (let press = 0; press < presses; press += 1) {
    await expect(yes).toHaveAttribute('aria-disabled', 'true');
    await more.click();
    await page.waitForTimeout(200);
  }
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
  await expect(yes).not.toHaveAttribute('aria-disabled');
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
  /** 카드 안에서 끝이 보이지 않을 만큼만 되돌아간다. 맨 위까지 가면 카드가 창 밖에 있다. */
  const back = () =>
    body.evaluate((el) => {
      const below =
        el.getBoundingClientRect().bottom -
        el.querySelector('.approval')!.getBoundingClientRect().bottom;
      el.scrollTop -= Math.max(0, below) + 80;
    });
  await end();
  await expect(yes).not.toHaveAttribute('aria-disabled');
  // 되돌아가 읽어도 이미 본 내용은 다시 묻지 않는다
  await back();
  expect(await covered(card)).toBeGreaterThan(24);
  await expect(yes).not.toHaveAttribute('aria-disabled');
  await card
    .locator('.tl-lines.affected li')
    .first()
    .evaluate((line) => (line.firstChild!.nodeValue = '선택한 사진 30장을 삭제합니다.'));
  await expect(yes).toHaveAttribute('aria-disabled', 'true');
  await expect(card.getByText(SENTENCE)).toBeVisible();
  await expect(no).toBeEnabled();
  await end();
  await expect(yes).not.toHaveAttribute('aria-disabled');
  await back();
  await no.click();
  await expect(card).toHaveCount(0);
});

/** 아직 내려야 보이는 끝의 높이: 글이 보이는 자리의 끝은 단추 줄의 위 끝이다 */
const covered = (card: Locator) =>
  card.evaluate((el) => {
    const bar = el.querySelector('.tl-actbar')!;
    return (
      bar.previousElementSibling!.getBoundingClientRect().bottom - bar.getBoundingClientRect().top
    );
  });

for (const scale of [1, 2]) {
  test(`글의 끝까지 내리기 전에는 누름도 Enter도 받지 않고, 다 내리면 받는다 (화면 ${scale}배)`, async ({
    page,
  }) => {
    const { card, yes, body, panel } = await asked(page, 560, true);
    if (scale > 1) {
      const session = await page.context().newCDPSession(page);
      await session.send('Emulation.setPageScaleFactor', { pageScaleFactor: scale });
      await page.waitForFunction(() => window.visualViewport!.scale > 1.5);
    }
    /** 끝이 이만큼 남은 자리로 내린다 */
    const cover = async (px: number) => {
      const now = await covered(card);
      await body.evaluate((el, dy) => (el.scrollTop += dy), now - px);
      await expect.poll(() => covered(card)).toBeLessThan(px + 0.6);
      return covered(card);
    };
    // 확대하면 보이는 창 안에 단추 줄 전체가 있어야 단추가 열린다. 여기서 보는 것은 남은 글이므로 먼저 줄을 보인다.
    const press = async () => {
      await yes.evaluate((el) => {
        el.parentElement!.scrollIntoView({ block: 'nearest', inline: 'nearest' });
        el.focus({ preventScroll: true });
      });
      await page.waitForTimeout(700);
      await page.keyboard.press('Enter');
      await page.waitForTimeout(500);
    };
    for (const px of [22.77, 2]) {
      expect(await cover(px)).toBeGreaterThan(1);
      await press();
      expect(await covered(card)).toBeGreaterThan(1);
      await expect(card.getByText(SENTENCE)).toHaveCount(1);
      await expect(yes).toHaveAttribute('aria-disabled', 'true');
      if (scale === 1) {
        const box = (await yes.boundingBox())!;
        await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
        await page.waitForTimeout(500);
      }
      await expect(panel).not.toContainText(RUNS);
      await expect(card).toHaveCount(1);
    }
    await body.evaluate((el) => (el.scrollTop = el.scrollHeight));
    await expect(card.getByText(SENTENCE)).toHaveCount(0);
    expect(await covered(card)).toBeLessThanOrEqual(1);
    await press();
    await expect(panel).toContainText(RUNS);
  });
}

/** 스크롤되는 글의 자리와 단추 줄이 겹치지 않는가 */
const apart = (card: Locator) =>
  card.evaluate((el) => {
    const area = el.closest('.ap-body')!;
    const end = area.getBoundingClientRect().top + area.clientTop + area.clientHeight;
    const bar = el.querySelector('.tl-actbar')!.getBoundingClientRect();
    return bar.top >= end - 1 && bar.bottom <= area.getBoundingClientRect().bottom + 1;
  });

test('낮은 창에서도 단추 줄은 글과 다른 자리에 있고, 까닭을 읽고 키보드만으로 승인한다 (V22)', async ({
  page,
}) => {
  const { card, yes, no, body, panel } = await asked(page, 560, true);
  // 200% 확대한 작은 창의 크기
  await page.setViewportSize({ width: 683, height: 336 });
  await body.evaluate((el) => (el.scrollTop = 0));
  await card.evaluate((el) => el.scrollIntoView({ block: 'start' }));
  await expect(card.getByText(SENTENCE)).toBeInViewport({ ratio: 1 });
  await expect(no).toBeInViewport({ ratio: 1 });
  await expect(yes).toBeInViewport({ ratio: 1 });
  expect(await apart(card)).toBe(true);
  await expect(yes).toHaveAttribute('aria-disabled', 'true');
  await yes.focus();
  await page.keyboard.press('End');
  await expect(yes).not.toHaveAttribute('aria-disabled');
  await expect(yes).toBeFocused();
  expect(await apart(card)).toBe(true);
  // 단추 줄 위에서도 휠로 글을 옮기고, 되돌아가 읽은 뒤에도 같은 글이면 받는다 (V23)
  const at = await body.evaluate((el) => el.scrollTop);
  await yes.hover();
  await page.mouse.wheel(0, -40);
  await expect.poll(() => body.evaluate((el) => el.scrollTop)).toBeLessThan(at);
  await page.keyboard.press('Home');
  await expect.poll(() => body.evaluate((el) => el.scrollTop)).toBe(0);
  await expect(yes).not.toHaveAttribute('aria-disabled');
  await page.waitForTimeout(700);
  await page.keyboard.press('Enter');
  await expect(panel).toContainText(RUNS);
});

// 사진이 있는 카드와 없는 카드를 실제 도우미 창에서 승인한다. 카드가 창보다 길면 사진과 글의 끝은 함께 보이지 않는다.
for (const [width, height] of [
  [1366, 768],
  [1920, 1080],
  [1366, 480],
] as const)
  for (const scenario of ['decision', 'approvals'] as const)
    test(`${scenario === 'decision' ? '사진이 있는' : '사진이 없는'} 카드가 일부만 보이다가 내려온 뒤에도 승인할 수 있다 (${width}x${height})`, async ({
      page,
    }) => {
      await page.route('**/photos/2/image?*', (route) =>
        route.fulfill({
          contentType: 'image/svg+xml',
          body: '<svg xmlns="http://www.w3.org/2000/svg" width="640" height="480"><circle cx="320" cy="240" r="90"/></svg>',
        }),
      );
      await page.setViewportSize({ width, height });
      await page.goto(`/?fake=fast&assistant=${scenario}`);
      await page.getByRole('button', { name: '샘플로 시작' }).click();
      await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
      await page.locator('.assistant-toggle').click();
      const panel = page.locator('[data-assistant-panel]');
      await panel.getByLabel('도우미에게 요청').fill('진행해 주십시오.');
      await panel.getByRole('button', { name: '보내기', exact: true }).click();
      const card = panel.locator('[data-approval].approval');
      const yes = card.getByRole('button', { name: '승인하고 실행', exact: true });
      const body = panel.locator('.ap-body');
      const picture = card.locator('.tl-decision-picture');
      await expect(yes).toBeVisible();
      if (scenario === 'decision') {
        await expect(picture.locator('img')).toBeVisible();
        await card.getByRole('checkbox').check();
      }
      // 카드의 위쪽만 보이게 두었다가, 마우스 휠로 끝까지 내린다
      await body.evaluate((el) => (el.scrollTop = 0));
      await body.hover();
      await page.mouse.wheel(0, 5000);
      // 휠은 조금 뒤에 옮긴다. 끝에 닿은 뒤에 되돌아간다.
      await expect
        .poll(() => body.evaluate((el) => el.scrollHeight - el.scrollTop - el.clientHeight))
        .toBeLessThanOrEqual(1);
      await expect(card.locator('[data-unread]')).toHaveCount(0);
      if (scenario === 'decision') {
        // 사진이 창 밖으로 나갔으면 까닭을 말하고, 돌아가 보면 받는다. 단추 줄은 그대로 보인다.
        const away = await picture.evaluate((el) => {
          const area = el.closest('.ap-body')!.getBoundingClientRect();
          return el.getBoundingClientRect().bottom <= area.top;
        });
        if (height === 480) expect(away).toBe(true);
        if (away) await expect(yes).toHaveAttribute('aria-disabled', 'true');
        await picture.evaluate((el) => el.scrollIntoView({ block: 'nearest' }));
      }
      await expect(yes).not.toHaveAttribute('aria-disabled');
      await expect(yes).toBeInViewport({ ratio: 1 });
      await yes.click();
      if (scenario === 'decision') await expect(panel).toContainText('판정을 바꿨습니다.');
      else await expect(panel).toContainText('자료 시점 저장 작업을 승인하시겠습니까?');
    });
