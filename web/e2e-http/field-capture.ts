import type { Page } from '@playwright/test';
import { shot } from './site-helpers';

/** 합성 프로젝트만 캡처한다. 시험의 원래 뷰포트로 돌아가 다음 조작의 위치를 보존한다. */
export async function fieldCapture(page: Page, state: string) {
  const viewport = page.viewportSize();
  for (const width of [1280, 820]) {
    await page.setViewportSize({ width, height: 860 });
    const size = await page.locator('main').evaluate((main) => ({
      words: (main as HTMLElement).innerText.trim().split(/\s+/).length,
      height: document.documentElement.scrollHeight,
    }));
    console.log('FIELD_STATE', state, width, size);
    await shot(page, `field-${state}-${width}`);
  }
  if (viewport) await page.setViewportSize(viewport);
}
