import { expect, test, type Locator, type Page } from '@playwright/test';
import { openFind } from './label-page';
import { mkdirSync } from 'node:fs';
import { join } from 'node:path';

/**
 * 사용 설명서의 자료 정리 그림(docs/manual/data-organize.md)을 가짜 어댑터의 샘플 프로젝트로 찍는다.
 * manual-capture.spec.ts와 같은 방법으로, 찍을 때만 돈다:
 *   npm run build && MV_SHOTS=1 MV_E2E_FAKE_PORT=<빈 포트> npx playwright test manual-capture
 */
test.skip(!process.env.MV_SHOTS, '캡처는 MV_SHOTS=1일 때만 찍는다');
test.setTimeout(90_000);
test.use({
  viewport: { width: 1280, height: 900 },
  locale: 'ko-KR',
  colorScheme: process.env.MV_SHOT_THEME === 'dark' ? 'dark' : 'light',
});

const OUT = process.env.MV_MANUAL_OUT ?? '../docs/manual/images';
mkdirSync(OUT, { recursive: true });

async function shot(page: Page, name: string, target?: Locator) {
  await page.waitForTimeout(3600);
  const file = join(OUT, `${name}.png`);
  if (target) await target.screenshot({ path: file });
  else {
    await page.evaluate(() => window.scrollTo(0, 0));
    await page.screenshot({ path: file, clip: { x: 0, y: 0, width: 1280, height: 900 } });
  }
}

const bar = (page: Page) => page.getByRole('region', { name: '자료 정리' });
const drawer = (page: Page) => page.getByRole('dialog');
const pick = (page: Page, name: string) => bar(page).getByRole('combobox', { name, exact: true });

async function openTool(page: Page, tool: string) {
  await page.locator('#main').getByRole('button', { name: '도구', exact: true }).click();
  await page.getByRole('menuitem', { name: tool }).click();
}

test('자료 정리 그림', async ({ page }) => {
  await page.goto('/?fake=fast');
  await page.getByRole('button', { name: '샘플로 시작' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');

  // 조건으로 좁힌 화면
  await openFind(page);
  await pick(page, '카메라').selectOption('시험 카메라 1');
  await bar(page).getByLabel('사진 이름 검색').fill('IMG_0');
  await expect(bar(page).getByRole('status')).toHaveText(/^조건에 맞는 사진 \d+장 · 전체 24장$/);
  await shot(page, 'organize-bar');

  // 맞는 사진 전체에 태그와 LOT 지정
  await bar(page)
    .getByRole('button', { name: /^맞는 사진 \d+장에 태그·정보 지정…$/ })
    .click();
  await drawer(page).getByLabel('붙일 태그').fill('조명 점검');
  await drawer(page).getByRole('button', { name: '추가', exact: true }).click();
  await drawer(page).getByRole('radiogroup', { name: 'LOT' }).getByLabel('지정').check();
  await drawer(page).getByLabel('LOT 값').fill('시험-A');
  await shot(page, 'organize-info');
  await drawer(page).getByRole('button', { name: '적용' }).click();
  await expect(drawer(page)).toHaveCount(0);
  await bar(page).getByRole('button', { name: '조건 지우기' }).click();

  // CSV 미리 보기
  await openTool(page, '촬영 정보 불러오기(CSV)');
  const csv = [
    '파일,LOT,카메라,촬영일,태그',
    'IMG_013.jpg,시험-B,,2026-12-01 09:30,야간',
    'IMG_014.jpg,시험-B,,2026-12-01 09:31,야간',
    'IMG_015.jpg,시험-B,,2026-12-01 09:32,',
    'IMG_099.jpg,시험-B,,,',
    'IMG_016.jpg,,,2026-13-01,',
  ].join('\n');
  await drawer(page)
    .locator('input[type="file"]')
    .setInputFiles({ name: '촬영정보.csv', mimeType: 'text/csv', buffer: Buffer.from(csv) });
  await drawer(page).getByRole('button', { name: '미리 보기' }).click();
  await expect(drawer(page)).toContainText('5줄 중 3줄이 사진과 맞습니다.');
  await shot(page, 'organize-csv');
  await drawer(page).getByRole('button', { name: '3장에 적용' }).click();
  await page.keyboard.press('Escape');

  // 자료 시점을 저장하고 이름표를 옮긴 뒤 비교
  await openTool(page, '자료 시점 저장');
  await drawer(page).getByLabel('시점 이름').fill('1차 학습 전');
  await drawer(page).getByLabel('메모 (선택)').fill('조명 점검 사진 확인 전');
  await drawer(page).getByRole('button', { name: '자료 시점 저장' }).click();
  await expect(drawer(page).getByRole('row', { name: /1차 학습 전/ })).toBeVisible();
  await page.keyboard.press('Escape');
  const good = page.locator('[id^="bin-"]', { has: page.locator('.tag', { hasText: /^양품$/ }) });
  await good.locator('button.thumb').first().click();
  await good
    .locator('button.thumb')
    .nth(1)
    .click({ modifiers: ['Shift'] });
  await page
    .getByRole('region', { name: '선택한 사진' })
    .getByRole('button', { name: /불량/ })
    .first()
    .click();
  await expect(page.getByText(/^이름표 변경 완료/)).toBeVisible();
  await openTool(page, '자료 시점 저장');
  await drawer(page).getByRole('button', { name: '지금과 비교' }).click();
  await expect(drawer(page).locator('.snapshot-counts')).toBeVisible();
  await shot(page, 'organize-snapshot');
});

test('사진 맡기기와 제외한 사진 그림', async ({ page }) => {
  // 팀 서버처럼 맡길 라벨러가 있는 가짜 어댑터
  await page.goto('/?fake=fast&record=team-people');
  await page.getByRole('button', { name: '샘플로 시작' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
  const thumbs = page.locator('[id^="bin-"] button.thumb');
  const selbar = page.getByRole('region', { name: '선택한 사진' });

  // 고른 사진을 라벨러에게 맡기는 창
  await thumbs.nth(0).click();
  await thumbs.nth(3).click({ modifiers: ['Shift'] });
  await selbar.getByRole('button', { name: '선택한 사진 4장을 라벨러에게 맡기기' }).click();
  await page.getByRole('dialog').getByLabel('맡을 사람').selectOption({ label: '라벨러 가' });
  await shot(page, 'organize-assign');
  await page.getByRole('dialog').getByRole('button', { name: '맡기기' }).click();
  await expect(page.locator('.toast')).toContainText('라벨러 가에게 맡겼습니다');

  // 두 장을 제외하고 제외한 사진 서랍을 연다
  await selbar.getByRole('button', { name: '선택 해제' }).click();
  for (let i = 0; i < 2; i++) {
    await thumbs.nth(4).click();
    await selbar.getByRole('button', { name: '선택한 사진 1장 제외' }).click();
    await expect(thumbs).toHaveCount(23 - i);
  }
  await openTool(page, '제외한 사진');
  await expect(drawer(page)).toContainText('제외한 사진 2장');
  await drawer(page).getByRole('checkbox').first().check();
  await shot(page, 'organize-excluded');
});
