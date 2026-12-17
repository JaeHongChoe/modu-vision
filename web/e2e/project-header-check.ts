import { expect, type Page } from '@playwright/test';

/** 링크 칸은 좁아져도 그 안의 글자와 아이콘이 옆 칸까지 나올 수 있다. */
export async function checkProjectHeader(page: Page) {
  const top = page.locator('header.top');
  await expect(top.locator('.project-settings-link')).toBeVisible();
  for (const width of [
    320, 360, 390, 420, 421, 680, 681, 740, 741, 768, 800, 801, 820, 860, 861, 900, 901, 930, 1024,
    1025, 1061, 1092, 1101, 1180, 1200, 1201, 1280, 1366, 1920,
  ]) {
    await page.setViewportSize({ width, height: 768 });
    await expect
      .poll(
        () =>
          top.evaluate((header) => {
            const rect = (selector: string) =>
              header.querySelector(selector)!.getBoundingClientRect();
            const name = rect('.brand-name');
            const icon = rect('.brand > svg');
            const project = rect('.brand .proj');
            const gear = rect('.project-settings-link');
            const nav = rect('nav');
            const tools = rect('.top-tools > :first-child');
            const last = rect('.top-tools > :last-child');
            const errors: string[] = [];
            if (Math.max(name.right, icon.right, project.right) > gear.left)
              errors.push('이름과 설정');
            if (gear.right > tools.left || last.right > innerWidth) errors.push('설정과 도구');
            if (nav.top < tools.bottom && (gear.right > nav.left || nav.right > tools.left))
              errors.push('단계와 단추');
            if (innerWidth >= 768 && nav.top >= tools.bottom)
              errors.push('단계가 다음 줄로 넘어감');
            for (const label of header.querySelectorAll('.journey button :is(.lb,.lb-short)')) {
              const box = label.getBoundingClientRect();
              if (box.height > parseFloat(getComputedStyle(label).lineHeight) + 1)
                errors.push('단계의 줄바꿈');
            }
            return errors;
          }),
        { message: `머리글 ${width}px` },
      )
      .toEqual([]);
  }
}
