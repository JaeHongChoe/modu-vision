import { existsSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, type Locator, type Page } from '@playwright/test';

/** 합격 취소의 경고를 보는 두 시험(withdrawn-pass, withdrawn-line)의 공통 도구 */
export const COPY =
  '합격 폴더에서 사본을 옮기지 못했습니다. 합격 폴더에 남은 사본을 출하에 사용하지 마십시오. 서버가 다시 시도합니다. 운영 현황에서 확인하십시오.';
export const NOTICE =
  '수신처에서 합격 취소 통보를 받았는지 아직 확인되지 않았습니다. 해당 부품을 출하하지 마십시오. 운영 현황에서 통보 상태를 확인하십시오.';
export const MARK = '합격 취소 미완료';

const kept = (name: string) => join(process.env.MV_TEAM_NOTICES!, name);
/** 수신기가 통보를 받고도 확인하지 않는다 (notice_receiver.py) */
export const refuse = (on: boolean) =>
  on ? writeFileSync(kept('refuse'), '') : rmSync(kept('refuse'), { force: true });
export const receiverUrl = () => readFileSync(kept('url'), 'utf8');
const verdicts = (decision: string) =>
  (existsSync(kept('received.jsonl')) ? readFileSync(kept('received.jsonl'), 'utf8') : '')
    .split('\n')
    .filter(Boolean)
    .map((line) => JSON.parse(line) as Record<string, unknown>)
    .filter((notice) => notice.decisionId === decision)
    .sort((a, b) => Number(a.noticeRevision) - Number(b.noticeRevision))
    .map((notice) => (notice.verdict === 'OK' ? '합격' : notice.verdict));
export const told = (decision: string) =>
  expect.poll(() => verdicts(decision).at(-1), { timeout: 60_000 });

/** 한 장씩 확인에서 경고와 함께 다 보여야 하는 것: 사진과 두 확정 단추 */
export const working = (page: Page) => [
  page.locator('.review .review-image'),
  page.locator('.review').getByRole('button', { name: '합격으로 확정', exact: true }),
  page.locator('.review').getByRole('button', { name: '불합격으로 확정', exact: true }),
];

export const warning = (page: Page) => page.locator('[data-withdrawal]').getByRole('alert');

/** 두 크기, 밝고 어두운 화면, 200% 확대에서 경고가 스크롤 없이 다 보이고 화면이 옆으로 넘치지 않는다. */
export async function standsInView(page: Page, name: string, also: Locator[] = []) {
  const box = warning(page);
  const dir = process.env.MV_REVIEW_CAPTURES;
  const whole = async (label: string) => {
    await page.evaluate(() => window.scrollTo(0, 0));
    for (const part of [box, ...also]) await expect(part).toBeInViewport({ ratio: 1 });
    // 경고가 자리를 차지해도 사진 전체가 보여 합격을 받는다.
    for (const part of also) await expect(part).toBeEnabled();
    expect(
      await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      ),
    ).toBeLessThanOrEqual(0);
    if (dir) await page.screenshot({ path: `${dir}/${name}-${label}.png` });
  };
  for (const colorScheme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme });
    for (const [width, height] of [
      [1920, 1080],
      [1366, 768],
    ] as const) {
      await page.setViewportSize({ width, height });
      await whole(`${width}-${colorScheme}`);
    }
  }
  await page.emulateMedia({ colorScheme: 'light' });
  // 1366x768을 200%로 확대한 화면의 CSS 크기. 옆으로 넘치지 않고, 경고까지 내려가 읽을 수 있다.
  await page.setViewportSize({ width: 683, height: 384 });
  await box.scrollIntoViewIfNeeded();
  await expect(box.locator('p').first()).toBeInViewport();
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
    ),
  ).toBeLessThanOrEqual(0);
  if (dir) await page.screenshot({ path: `${dir}/${name}-zoom200.png` });
  // 경고가 사진을 눌러 없애지 않는다: 내리면 볼 만한 크기의 사진과 확정 단추가 함께 보이고 합격도 받는다.
  if (also[0]) {
    await also[0].evaluate((photo) => photo.scrollIntoView({ block: 'end' }));
    for (const part of also) await expect(part).toBeInViewport({ ratio: 0.99 });
    for (const part of also) await expect(part).toBeEnabled();
    expect((await also[0].boundingBox())!.height).toBeGreaterThanOrEqual(200);
    if (dir) await page.screenshot({ path: `${dir}/${name}-zoom200-photo.png` });
  }
  await page.setViewportSize({ width: 1366, height: 768 });
}
