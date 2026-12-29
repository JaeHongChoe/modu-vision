import { expect, test, type BrowserContext, type Page } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import { join } from 'node:path';

/**
 * 사용 설명서 「보고서와 서명」의 그림(보고서 첫 쪽)을 가짜 어댑터의 견본 보고서로 다시 찍는다.
 * 견본은 backend/api/v2/report_sample.py가 합성 값으로 만든 것이다. 찍을 때만 돈다:
 *   npm run build && MV_SHOTS=1 MV_E2E_FAKE_PORT=<빈 포트> npx playwright test manual-capture-report
 * 그림은 MV_MANUAL_OUT(기본 ../docs/manual/images)에 쓴다.
 */
test.skip(!process.env.MV_SHOTS, '캡처는 MV_SHOTS=1일 때만 찍는다');
test.setTimeout(90_000);
test.use({ viewport: { width: 1280, height: 900 }, colorScheme: 'light' });

const OUT = process.env.MV_MANUAL_OUT ?? '../docs/manual/images';
mkdirSync(OUT, { recursive: true });

async function openCover(context: BrowserContext, card: ReturnType<Page['locator']>) {
  await expect(card.getByText('보고서를 만들었습니다.')).toBeVisible({ timeout: 15_000 });
  const opened = context.waitForEvent('page');
  await card.getByRole('button', { name: '인쇄·PDF로 저장' }).click();
  const popup = await opened;
  await popup.waitForURL(/^blob:/);
  // 인쇄할 때와 같은 폭(A4에서 여백을 뺀 186 mm)과 글자 크기로 찍는다
  await popup.setViewportSize({ width: 703, height: 1024 });
  await popup.emulateMedia({ media: 'print', colorScheme: 'light' });
  return popup.locator('section.cover');
}

test.beforeEach(async ({ context }) => {
  await context.addInitScript(() => {
    window.print = () => undefined;
  });
});

test('보고서 첫 쪽: 모델 결과', async ({ page, context }) => {
  await page.goto('/p/recent-screw/result?fake=fast');
  await page.getByText('운영 모델과 평가 기록 보기', { exact: true }).click();
  await page.locator('details.other-actions > summary').click();
  await page.getByRole('button', { name: /모델 결과 보고서/ }).click();
  const cover = await openCover(context, page.locator('.report-box').first());
  await cover.screenshot({ path: join(OUT, 'report-cover.png') });
});

test('보고서 첫 쪽: 현장 검사', async ({ page, context }) => {
  await page.goto('/p/recent-screw/operate/inspect?fake=fast');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await page.getByRole('heading', { level: 1, name: /^검사를 마쳤/ }).waitFor({ timeout: 30_000 });
  await page.locator('details.run-fold > summary').last().click();
  const card = page.getByRole('heading', { name: '검사 보관' }).locator('..');
  await card.getByRole('button', { name: '현장 검사 보고서' }).click();
  const cover = await openCover(context, card);
  await cover.screenshot({ path: join(OUT, 'report-cover-inspection.png') });
});
