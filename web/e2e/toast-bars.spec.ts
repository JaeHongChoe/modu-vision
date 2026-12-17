import { expect, test, type Page } from '@playwright/test';

// 알림은 화면 아래에 붙은 막대(다음 단계 막대, 선택한 사진 막대)의 글자를 가리지 않는다.
// 실제로 그려진 상자의 경계로 겹친 면적을 잰다. 가짜 어댑터(?fake=fast) 위에서 돈다.

type Rect = { left: number; top: number; right: number; bottom: number };

const overlap = (a: Rect, b: Rect) =>
  Math.max(0, Math.min(a.right, b.right) - Math.max(a.left, b.left)) *
  Math.max(0, Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top));

/** 알림, 다음: 학습 단추, 다음 단계 막대, 선택 막대(있으면)의 실제 상자 */
async function boxes(page: Page) {
  return page.evaluate(() => {
    const r = (el: Element | null) => {
      if (!el) return null;
      const b = el.getBoundingClientRect();
      return { left: b.left, top: b.top, right: b.right, bottom: b.bottom };
    };
    const next = [...document.querySelectorAll('.footbar.sticky button')].find((b) =>
      b.textContent?.includes('다음: 학습'),
    );
    return {
      viewport: window.innerHeight,
      toast: r(document.querySelector('.toast')),
      next: r(next ?? null),
      footbar: r(document.querySelector('.footbar.sticky')),
      selbar: r(document.querySelector('.selbar')),
    };
  });
}

async function openSample(page: Page, width: number) {
  await page.setViewportSize({ width, height: 900 });
  await page.goto('/?fake=fast');
  await page.getByRole('button', { name: '샘플로 시작' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
}

const bin = (page: Page, name: string) =>
  page.locator('[id^="bin-"]', { has: page.locator('.tag', { hasText: new RegExp(`^${name}$`) }) });

for (const width of [1280, 1440]) {
  test(`${width} 폭: 이름표를 옮긴 알림이 다음: 학습 단추와 선택 막대에 겹치지 않는다`, async ({
    page,
  }) => {
    await openSample(page, width);

    // 1) 선택 막대가 사라지는 경우: 양품 한 장을 불량으로 옮긴다. 막대는 다음 단계 막대 하나다.
    await bin(page, '양품').locator('button.thumb').first().click();
    await page.getByRole('button', { name: '→ 불량' }).click();
    await expect(page.locator('.toast')).toHaveText('이름표 변경 완료 · 불량 · 사진 1장');
    let b = await boxes(page);
    expect(b.toast && b.next && b.footbar).toBeTruthy();
    // 다음 단계 막대는 화면 아래에 붙어 있다 (겹침을 재는 의미가 있는 배치)
    expect(b.footbar!.bottom).toBeGreaterThan(b.viewport - 4);
    expect(overlap(b.toast!, b.next!)).toBe(0);
    expect(overlap(b.toast!, b.footbar!)).toBe(0);
    expect(b.footbar!.top - b.toast!.bottom).toBeGreaterThanOrEqual(8);

    // 2) 선택 막대가 남는 경우: 이미 불량에 있는 사진은 옮기지 않으므로 선택이 남는다.
    await expect(page.locator('.toast')).toHaveCount(0, { timeout: 5_000 });
    await bin(page, '양품').locator('button.thumb').first().click();
    await bin(page, '불량').locator('button.thumb').first().click();
    await page.getByRole('button', { name: '→ 불량' }).click();
    await expect(page.locator('.toast')).toHaveText('이름표 변경 완료 · 불량 · 사진 1장');
    await expect(page.locator('.selbar')).toBeVisible();
    b = await boxes(page);
    expect(overlap(b.toast!, b.next!)).toBe(0);
    expect(overlap(b.toast!, b.footbar!)).toBe(0);
    expect(overlap(b.toast!, b.selbar!)).toBe(0);
    expect(b.selbar!.top - b.toast!.bottom).toBeGreaterThanOrEqual(8);
  });
}
