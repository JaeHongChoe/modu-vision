import { expect, test, type Page } from '@playwright/test';
import { confirmKey, slowContinuation } from './confirm';

// 확정 입력 보호 (src/screens/inspection/confirmGate.ts). 구매자 평가(2026-12-19)에서 잰 순서를 그대로 재현한다:
// 모델이 양품으로 본 사진에서 P를 누르자 다음 사진이 26 ms 뒤에 열렸고, 첫 누름 50 ms 뒤의 두 번째 P가
// 보지 않은 다음 사진을 합격으로 확정했다. 이제 두 번째 P는 버려지고 다음 사진은 재검 대기로 남는다.
// 가짜 어댑터 위에서 돈다 (사진을 바로 그려 다음 사진이 수 ms 안에 열린다).

async function openReview(page: Page) {
  await page.goto('/p/recent-screw/operate/inspect?fake=fast');
  const [chooser] = await Promise.all([
    page.waitForEvent('filechooser'),
    page.getByRole('button', { name: '사진 선택', exact: true }).click(),
  ]);
  await chooser.setFiles(
    Array.from({ length: 24 }, (_, i) => ({
      name: `DW_${String(i + 1).padStart(3, '0')}.png`,
      mimeType: 'image/png',
      buffer: Buffer.from('x'.repeat(200)),
    })),
  );
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(
    '검사를 마쳤지만 확인할 사진이 남아 있습니다',
    { timeout: 30_000 },
  );
  await page.getByRole('button', { name: '확인 시작' }).click();
  const review = page.getByLabel('한 장씩 확인');
  await expect(review).toBeVisible();
  return review;
}

const remaining = async (page: Page) =>
  Number(/(\d+)장/.exec(await page.locator('.review-remaining').innerText())?.[1] ?? 0);

/** 모델이 양품으로 본 사진(합격을 한 번에 확정하는 사진)까지 넘긴다 */
async function toModelGood(page: Page) {
  const review = page.getByLabel('한 장씩 확인');
  const opinion = review.locator('.review-opinion dd').first();
  for (let i = 0; i < 40; i++) {
    await page.locator('.review[data-confirm-photo]').waitFor();
    if (
      (await opinion.count()) > 0 &&
      (await opinion.innerText()).startsWith('양품') &&
      (await review.locator('.warn-text').count()) === 0
    )
      return;
    await page.keyboard.press(']');
  }
  throw new Error('모델이 양품으로 본 재검 사진을 찾지 못했습니다');
}

test.describe('확정 입력 보호', () => {
  test('평가의 26 ms·50 ms 연속 P: 보지 않은 다음 사진은 합격으로 확정하지 않는다', async ({
    page,
  }) => {
    const review = await openReview(page);
    await toModelGood(page);
    const number = review.getByRole('heading').locator('.mono');
    const first = await number.innerText();
    const before = await remaining(page);
    // 사람이 사진을 본 뒤(0.4초) 첫 P를 누르고, 다음 사진이 다 그려진 직후 두 번째 P를 누른다.
    // 키 이벤트를 페이지 안에서 정확한 시각에 보낸다 (브라우저 왕복 지연 없이 평가의 간격을 재현).
    const timing = await page.evaluate(async (firstNo) => {
      const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));
      const key = (type: 'keydown' | 'keyup') =>
        (document.activeElement ?? document.body).dispatchEvent(
          new KeyboardEvent(type, { key: 'p', code: 'KeyP', bubbles: true, cancelable: true }),
        );
      const heading = () => document.querySelector('.review h2 .mono')?.textContent?.trim() ?? '';
      const drawn = () =>
        heading() !== firstNo &&
        document.querySelector('.review-image')?.getAttribute('aria-busy') === 'false';
      const t0 = performance.now();
      key('keydown');
      let opened = -1;
      while (performance.now() - t0 < 1000) {
        if (drawn()) {
          opened = performance.now() - t0;
          break;
        }
        await new Promise((r) => requestAnimationFrame(() => r(null)));
      }
      await sleep(Math.max(0, 10 - (performance.now() - t0)));
      key('keyup');
      // 두 번째 누름: 첫 누름 50 ms 뒤 (다음 사진이 더 늦게 열렸으면 열린 직후)
      await sleep(Math.max(0, Math.max(50, opened + 1) - (performance.now() - t0)));
      const second = performance.now() - t0;
      const unseen = heading();
      key('keydown');
      await sleep(10);
      key('keyup');
      return { opened, second, unseen };
    }, first);
    test.info().annotations.push({
      type: 'timing',
      description: `다음 사진이 열림 ${Math.round(timing.opened)} ms, 두 번째 P ${Math.round(timing.second)} ms`,
    });
    // 다음 사진이 두 번째 누름 전에 열려 있었다 (평가에서 본 상황 그대로)
    expect(timing.opened).toBeGreaterThanOrEqual(0);
    expect(timing.opened).toBeLessThan(timing.second);
    expect(timing.unseen).not.toBe(first);
    await page.waitForTimeout(800);
    // 첫 사진만 기록되었다
    await expect(page.locator('.review-last')).toContainText(`${first} · 합격으로 확정`);
    await expect.poll(() => remaining(page)).toBe(before - 1);
    // 보지 않은 다음 사진은 그대로 재검 대기다
    await expect(number).toHaveText(timing.unseen);
    await expect(review.locator('.decide-saved')).toHaveCount(0);
    await expect(review.getByRole('button', { name: '합격으로 확정', exact: true })).toBeEnabled();
    await expect(review.locator('.decide-status')).toContainText(
      '사진이 화면에 나온 직후의 누름은 받지 않았습니다',
    );
  });

  test('누르고 있는 키와 떼지 않은 키는 확정하지 않고, 사진을 본 뒤 다시 누르면 확정한다', async ({
    page,
  }) => {
    const review = await openReview(page);
    const number = review.getByRole('heading').locator('.mono');
    const reject = review.getByRole('button', { name: '불합격으로 확정' });
    for (let i = 0; i < 30 && !(await reject.isVisible()); i++) await page.keyboard.press(']');
    await page.locator('.review[data-confirm-photo]').waitFor();
    const first = await number.innerText();
    const before = await remaining(page);
    // F를 누른 채로 둔다: 첫 사진만 확정하고, 다음 사진이 0.4초 넘게 보여도 키를 떼기 전에는 받지 않는다
    await page.keyboard.down('f');
    await expect(number).not.toHaveText(first);
    const second = await number.innerText();
    await page.waitForTimeout(700);
    // 누르고 있는 동안 브라우저가 보내는 반복 입력
    for (let i = 0; i < 5; i++) await page.keyboard.down('f');
    await expect(number).toHaveText(second);
    expect(await remaining(page)).toBe(before - 1);
    await page.keyboard.up('f');
    // 뗀 뒤 다시 누르면 지금 사진을 확정한다
    await confirmKey(page, 'f');
    await expect(page.locator('.review-last')).toContainText(`${second} · 불합격으로 확정`);
    await expect.poll(() => remaining(page)).toBe(before - 2);
  });

  test('마우스 두 번 누름의 두 번째는 다음 사진에 닿지 않는다', async ({ page }) => {
    const review = await openReview(page);
    const number = review.getByRole('heading').locator('.mono');
    const reject = review.getByRole('button', { name: '불합격으로 확정' });
    for (let i = 0; i < 30 && !(await reject.isVisible()); i++) await page.keyboard.press(']');
    await expect(reject).toBeEnabled();
    const first = await number.innerText();
    const before = await remaining(page);
    await reject.dblclick();
    await page.waitForTimeout(800);
    await expect(page.locator('.review-last')).toContainText(`${first} · 불합격으로 확정`);
    expect(await remaining(page)).toBe(before - 1);
    await expect(review.locator('.decide-saved')).toHaveCount(0);
    // 꺼진 단추를 누른 것도 받지 않았다고 말하고, 단추는 제자리에 있다. 다음에 받은 누름과 함께 사라진다.
    const status = review.locator('.decide-status');
    await expect(status).toContainText('사진이 화면에 나온 직후의 누름은 받지 않았습니다');
    const place = await reject.boundingBox();
    await expect(reject).toBeEnabled();
    await reject.click();
    await expect.poll(() => remaining(page)).toBe(before - 2);
    await expect(status).not.toContainText('직후의 누름');
    await expect(reject).toBeVisible();
    expect(await reject.boundingBox()).toEqual(place);
  });
});

async function openReject(page: Page) {
  await page.goto('/p/sample-detection/operate/inspect?fake=fast&record=dense-moderate');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await page.getByRole('radio', { name: /^불합격/ }).check({ force: true });
  await page.locator('table.run-table tbody tr').first().getByRole('button').first().click();
}

test('한 장씩 확인에서 늦은 두 번째 클릭은 합격을 기록하지 않는다', async ({ page }) => {
  await openReject(page);
  const pass = page.getByRole('button', { name: '합격으로 확정', exact: true });
  const heading = page.locator('.review h2 .mono');
  const first = await heading.innerText();
  const note = page.locator('.decide-armed');
  await pass.click();
  await expect(note).toBeVisible();
  await slowContinuation(pass);
  await expect(note).toBeVisible();
  await expect(heading).toHaveText(first);
  await expect(page.locator('.review-last:not(.no-last)')).toHaveCount(0);
  await pass.press('Enter');
  await expect(page.locator('.review-last')).toContainText(first + ' · 합격으로 확정');
});

for (const input of ['키', '단추']) {
  test('재확인 안내가 나온 직후에는 합격을 기록하지 않는다 · ' + input, async ({ page }) => {
    await openReject(page);
    const pass = page.getByRole('button', { name: '합격으로 확정', exact: true });
    const heading = page.locator('.review h2 .mono');
    const first = await heading.innerText();
    await expect(pass).toBeEnabled();
    if (input === '키') await page.keyboard.press('p');
    else await pass.click();
    const note = page.locator('.decide-armed');
    await expect(note).toBeVisible();
    const start = await page.evaluate(() => performance.now());
    if (input === '키') {
      await page.keyboard.down('Enter');
      await page.keyboard.down('Enter');
      await page.keyboard.up('Enter');
    } else {
      const bounds = (await pass.boundingBox())!;
      await page.mouse.click(bounds.x + 10, bounds.y + 10);
    }
    expect((await page.evaluate(() => performance.now())) - start).toBeLessThan(400);
    await expect(pass).toBeDisabled();
    await expect(pass).toBeEnabled();
    await expect(heading).toHaveText(first);
    await expect(note).toBeVisible();
    await expect(page.locator('.review-last:not(.no-last)')).toHaveCount(0);
    await pass.click();
    await expect(page.locator('.review-last')).toContainText(first + ' · 합격으로 확정');
  });
}
