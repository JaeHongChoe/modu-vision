import { test, type Page } from '@playwright/test';
import { mkdirSync, writeFileSync } from 'node:fs';

/**
 * 2차 검토가 쓴 숫자를 다시 잰다: 자동 합격 블록의 높이·시작 y·낱말, 결과 본문 낱말, 첫 화면의 질문.
 * 잴 때만 돈다: `MV_MEASURE=1 MV_MEASURE_OUT=<파일> npx playwright test round2-measure`
 */
test.skip(!process.env.MV_MEASURE, '잴 때만 돈다');
test.setTimeout(240_000);

const words = (s: string) => s.split(/\s+/).filter(Boolean).length;

async function measure(page: Page, url: string, width: number) {
  await page.setViewportSize({ width, height: width === 1280 ? 900 : 1000 });
  await page.goto(url);
  await page.waitForSelector('#main h1');
  await page.waitForTimeout(400);
  return page.evaluate(
    (vh) => {
      const main = document.querySelector('#main') as HTMLElement;
      const block = document.querySelector('.pass-evidence') as HTMLElement | null;
      const r = block?.getBoundingClientRect();
      const firstWrong = [...document.querySelectorAll('#main h2')].find((h) =>
        /오판정|놓친 불량/.test(h.textContent ?? ''),
      );
      const primary = [
        ...document.querySelectorAll('.usebar .btn.primary, .usebar button.primary'),
      ].map((b) => b.textContent?.trim());
      const big = block
        ? [...block.querySelectorAll('b, strong')]
            .filter((b) => parseFloat(getComputedStyle(b).fontSize) >= 20)
            .map((b) => b.textContent?.trim())
        : [];
      const visibleBlockText = block ? block.innerText : '';
      return {
        mainWords: main.innerText.split(/\s+/).filter(Boolean).length,
        pageHeight: document.documentElement.scrollHeight,
        block: r
          ? {
              height: Math.round(r.height),
              top: Math.round(r.top + window.scrollY),
              words: visibleBlockText.split(/\s+/).filter(Boolean).length,
              text: visibleBlockText.slice(0, 600),
              bigNumbers: big,
            }
          : null,
        wrongTitleY: firstWrong
          ? Math.round(firstWrong.getBoundingClientRect().top + window.scrollY)
          : null,
        wrongVisibleFirstScreen: firstWrong
          ? firstWrong.getBoundingClientRect().top + window.scrollY < vh
          : null,
        applyPrimary: primary,
      };
    },
    width === 1280 ? 900 : 1000,
  );
}

test('measure', async ({ page }) => {
  const out: Record<string, unknown> = {};
  for (const w of [1280, 820]) {
    out[`held-${w}`] = await measure(page, '/p/recent-screw/result?fake=fast', w);
    out[`open-${w}`] = await measure(
      page,
      '/p/recent-screw/result?fake=fast&record=auto-pass-open',
      w,
    );
    out[`team-${w}`] = await measure(page, '/p/recent-screw/result?fake=fast&role=team', w);
  }
  const file = process.env.MV_MEASURE_OUT ?? 'test-results/round2-measure.json';
  mkdirSync(file.replace(/\/[^/]+$/, ''), { recursive: true });
  writeFileSync(file, JSON.stringify(out, null, 2));
  void words;
});
