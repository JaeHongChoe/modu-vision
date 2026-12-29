import { expect, test, type Page } from '@playwright/test';
import { openDecidedElsewhere } from './confirm';

async function checkNotice(page: Page, state: string) {
  const toast = page.locator('.toast');
  if (state !== 'confirmed') await expect(toast).toBeVisible();
  const width = page.viewportSize()!.width;
  if (process.env.SB_SHOTS) {
    for (const colorScheme of ['light', 'dark'] as const) {
      await page.emulateMedia({ colorScheme });
      await page.waitForTimeout(200);
      await page.screenshot({
        path: `${process.env.SB_SHOTS}/${state}-${width}-${colorScheme}.png`,
      });
    }
  }
  if (state === 'confirmed' && !(await toast.count())) return;
  expect(
    await toast.evaluate((node) => {
      const r = node.getBoundingClientRect();
      const targets = document.querySelectorAll(
        '.zs-viewport, .review-decide, .decide-definition, .review-info :is(a, button, label), .review-last:not(.no-last), .review-side form, .decide-armed',
      );
      return [...targets]
        .filter((target) => {
          const b = target.getBoundingClientRect();
          return b.left < r.right && b.right > r.left && b.top < r.bottom && b.bottom > r.top;
        })
        .map((target) => target.className);
    }),
  ).toEqual([]);
}

/** 처리하지 못한 사진은 그 사진까지 검사한 뒤에야 맨 앞에서 열리므로, 검사가 끝난 뒤에 연다. */
async function openReview(page: Page) {
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(/^검사를 마쳤지만/, {
    timeout: 15000,
  });
  await page.getByRole('button', { name: '확인 시작' }).click();
}

for (const [width, height] of [
  [1366, 768],
  [1920, 1080],
] as const) {
  test(`이견 정리의 두 번째 누름을 알림이 가리지 않습니다 (${width})`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await page.goto(
      '/p/recent-screw/operate/inspect?fake=fast,decided-elsewhere&record=auto-pass-open',
    );
    await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
    await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
    await page.getByRole('button', { name: '검사 시작', exact: true }).click();
    await openReview(page);
    const review = page.getByLabel('한 장씩 확인');
    await review.getByLabel('처리 불가 사유').fill('파일 손상');
    await review.getByRole('button', { name: '불합격으로 마감' }).click();
    await page.keyboard.press('Escape');
    await openDecidedElsewhere(page);
    const record = review.getByRole('button', { name: '다른 의견으로 기록', exact: true });
    await record.click();
    await record.click();
    const settle = review.getByRole('form', { name: '이견 정리' });
    await settle.getByRole('radio', { name: '합격', exact: true }).check();
    await settle.getByLabel('정리 사유').fill('표면 얼룩');
    await settle.getByRole('button', { name: '이견 정리 기록' }).click();
    await expect(settle.locator('.decide-armed')).toBeInViewport();
    await checkNotice(page, 'armed');
  });
  for (const failed of [true, false]) {
    test(`확정 알림과 사유, 마감, 확정 줄이 겹치지 않습니다 (${width}, ${failed ? '거절' : '되돌리기'})`, async ({
      page,
    }) => {
      await page.setViewportSize({ width, height });
      await page.goto(
        `/p/recent-screw/operate/inspect?fake=fast${failed ? ',stale-policy' : ''}&record=auto-pass-open`,
      );
      await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
      await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
      await page.getByRole('button', { name: '검사 시작', exact: true }).click();
      await openReview(page);
      const review = page.getByLabel('한 장씩 확인');
      await review.getByLabel('처리 불가 사유').fill('파일 손상');
      await expect(review.getByRole('button', { name: '불합격으로 마감' })).toBeEnabled();
      await page.keyboard.press('Tab');
      const close = review.getByRole('button', { name: '불합격으로 마감' });
      await expect(close).toBeFocused();
      await expect(close).toBeInViewport({ ratio: 0.999 });
      await close.click();
      if (failed) {
        await checkNotice(page, 'failed');
        return;
      }
      await expect(review.locator('.review-last')).toContainText('서버에 기록했습니다');
      await checkNotice(page, 'confirmed');
      await page.keyboard.press('z');
      await checkNotice(page, 'undo');
    });
  }
}
