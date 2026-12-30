import { expect, test, type Page } from '@playwright/test';
import { confirmKey } from './confirm';

// 재검이 많은 검사의 한 장씩 확인: 키보드만으로 빠르게(사진마다 확정 보호의 0.4초가 지나자마자) 확정해도 남은 수가 멈추지 않고 목록의 쪽 경계(100행)를
// 넘어 다음 사진으로 간다. 확대한 사진은 화살표로 옮기고, 단축키 안내를 Esc로 닫아도 확인 화면은 그대로다.
// 가짜 어댑터 위에서 돈다. 서버 요청 수는 실서버 시험(e2e-http/review-state)이 잰다.

const PHOTOS = 160;

/** 자동 합격이 보류된 장면에 사진 PHOTOS장을 올려 검사한다 */
async function runBig(page: Page) {
  await page.goto('/p/recent-screw/operate/inspect?fake=fast');
  const [chooser] = await Promise.all([
    page.waitForEvent('filechooser'),
    page.getByRole('button', { name: '사진 선택', exact: true }).click(),
  ]);
  await chooser.setFiles(
    Array.from({ length: PHOTOS }, (_, i) => ({
      name: `CAM_${String(i + 1).padStart(4, '0')}.png`,
      mimeType: 'image/png',
      buffer: Buffer.from('x'.repeat(200)),
    })),
  );
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(
    '검사를 마쳤지만 확인할 사진이 남아 있습니다',
    { timeout: 30_000 },
  );
}

/** 큰 검사를 돌리고 한 장씩 확인을 연다 */
async function openBigReview(page: Page) {
  await runBig(page);
  await page.getByRole('button', { name: '확인 시작' }).click();
  const review = page.getByLabel('한 장씩 확인');
  await expect(review).toBeVisible();
  return review;
}

async function remaining(page: Page): Promise<number> {
  const text = await page.locator('.review-remaining').innerText();
  return Number(/(\d+)장/.exec(text)?.[1] ?? 0);
}

test.describe('한 장씩 확인 (재검이 많을 때)', () => {
  test('F를 받을 수 있게 되자마자 연달아 눌러도 모두 기록하고 남은 수가 줄며 100장 쪽 경계를 넘는다', async ({
    page,
  }) => {
    test.setTimeout(180_000);
    const review = await openBigReview(page);
    // 처리하지 못한 사진(사유를 적어 마감)이 먼저 온다: 점수가 있는 첫 사진까지 넘긴다
    const reject = review.getByRole('button', { name: '불합격으로 확정' });
    for (let i = 0; i < 30 && !(await reject.isVisible()); i++) await page.keyboard.press(']');
    await expect(reject).toBeEnabled();
    const start = await remaining(page);
    // 쪽 경계를 넘을 만큼 재검이 있어야 이 시험이 뜻이 있다
    expect(start).toBeGreaterThan(110);
    const presses = 110;
    let stalls = 0;
    let last = start;
    for (let i = 0; i < presses; i++) {
      await confirmKey(page, 'f');
      await page.waitForTimeout(60);
      const now = await remaining(page);
      if (now >= last) stalls += 1;
      last = Math.min(last, now);
    }
    // 서버 응답이 끝나면 남은 수는 정확히 누른 만큼 줄어 있다
    await expect.poll(() => remaining(page), { timeout: 15_000 }).toBe(start - presses);
    // 누를 때마다 줄어든다 (응답을 기다리는 동안 한두 번 같을 수는 있다)
    expect(stalls).toBeLessThanOrEqual(5);
    // 마지막으로 기록한 확정이 보이고, 다음 사진(쪽 경계 뒤)이 열려 있다
    await expect(page.locator('.review-last')).toContainText(
      '불합격으로 확정해 서버에 기록했습니다.',
    );
    await expect(reject).toBeEnabled();
  });

  test('확대하면 화살표가 같은 사진을 옮기고, 맞춤으로 돌아오면 다음 사진으로 넘긴다', async ({
    page,
  }) => {
    const review = await openBigReview(page);
    const heading = review.getByRole('heading');
    const first = await heading.innerText();
    const viewport = review.locator('.zs-viewport');
    // 확인 화면을 열면 초점이 사진에 있어 마우스 없이 확대·이동한다
    await expect(viewport).toBeFocused();
    for (let i = 0; i < 3; i++) await page.keyboard.press('+');
    await expect(viewport).toHaveClass(/can-pan/);
    for (let i = 0; i < 10; i++) await page.keyboard.press('ArrowRight');
    await expect(heading).toHaveText(first);
    // 맞춤(0)이면 화살표가 사진을 넘기고, [ 로 돌아온다
    await page.keyboard.press('0');
    await expect(viewport).not.toHaveClass(/can-pan/);
    await page.keyboard.press('ArrowRight');
    await expect(heading).not.toHaveText(first);
    await page.keyboard.press('[');
    await expect(heading).toHaveText(first);
  });

  test('결과 목록은 50장씩 쪽으로 나누고, 위치는 읽은 장수가 아니라 목록 전체의 장수로 말한다', async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1366, height: 768 });
    await runBig(page);
    const table = page.locator('table.run-table');
    const pages = page.getByRole('group', { name: '검사 결과 목록의 쪽' });
    await expect(table.locator('tbody tr')).toHaveCount(50);
    const seen: string[] = [];
    const numbers = async () =>
      (await table.locator('tbody tr td:first-child').allInnerTexts()).map((t) => t.trim());
    seen.push(...(await numbers()));
    const range = pages.locator('[aria-live]');
    await expect(range).toHaveText(/^\d+장 중 1–50번째$/);
    const total = Number(/^(\d+)장/.exec(await range.innerText())?.[1]);
    // 읽은 쪽(100행)보다 많아야 이 시험이 뜻이 있다
    expect(total).toBeGreaterThan(100);
    await pages.getByRole('button', { name: '다음 쪽' }).click();
    await expect(range).toHaveText(`${total}장 중 51–100번째`);
    await expect(table.locator('thead')).toBeInViewport({ ratio: 1 });
    await expect(table.locator('tbody tr').first()).toBeInViewport({ ratio: 1 });
    seen.push(...(await numbers()));
    // 읽지 않은 쪽은 넘길 때 읽는다
    await pages.getByRole('button', { name: '다음 쪽' }).click();
    await expect(range).toHaveText(`${total}장 중 101–${Math.min(150, total)}번째`);
    await expect(table.locator('tbody tr')).toHaveCount(Math.min(50, total - 100));
    await page.waitForTimeout(1_000);
    seen.push(...(await numbers()));
    // 다음 쪽을 읽어도 이미 본 쪽이 밀리지 않는다: 같은 사진이 두 쪽에 나오지 않는다
    expect(new Set(seen).size).toBe(seen.length);
    await pages.getByRole('button', { name: '이전 쪽' }).click();
    await expect(range).toHaveText(`${total}장 중 51–100번째`);
    const chosenRow = table.locator('tbody tr').nth(26);
    const openRow = chosenRow.getByRole('button');
    const selected = await chosenRow.locator('th').innerText();
    await openRow.click();
    await expect(page.locator('.review-nav')).toBeInViewport({ ratio: 1 });
    await expect(page.locator('.review-side .name')).toHaveText(selected);
    await page.keyboard.press('Escape');
    await expect(range).toHaveText(`${total}장 중 51–100번째`);
    await expect(chosenRow.locator('th')).toHaveText(selected);
    await expect(openRow).toBeInViewport({ ratio: 1 });
    await expect(openRow).toBeFocused();
    // 한 쪽만 그리므로 화면이 끝없이 길지 않다 (예전에는 200행에 14,757 px)
    const height = await page.evaluate(() => document.documentElement.scrollHeight);
    expect(height).toBeLessThan(6_000);
    // 한 장씩 확인의 머리는 남은 사진의 수 하나만 적는다
    await page.getByRole('button', { name: '확인 시작' }).first().click();
    const nav = page.getByRole('group', { name: '사진 넘기기' });
    await expect(page.locator('.review-remaining')).toHaveText(/^남은 사진 [\d,]+장$/);
    await expect(nav).not.toContainText(/\d+ \/ \d+/);
  });

  test('단축키 안내는 Esc로 닫히고 확인 화면은 열려 있다', async ({ page }) => {
    const review = await openBigReview(page);
    await page.keyboard.press('?');
    const sheet = page.getByRole('dialog', { name: /단축키/ });
    await expect(sheet).toBeVisible();
    await expect(sheet).toContainText('확대한 사진 옮기기');
    await page.keyboard.press('Escape');
    await expect(sheet).toBeHidden();
    await expect(review).toBeVisible();
    // 두 번째 Esc는 확인 화면을 닫는다
    await page.keyboard.press('Escape');
    await expect(review).toBeHidden();
  });
});
