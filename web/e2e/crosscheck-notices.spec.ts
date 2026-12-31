import { expect, test, type Page } from '@playwright/test';

// 독립 검토: 전달되지 않는 정정이 있는 프로젝트를 삭제한 결과는 사람이 닫을 때까지 오늘 화면에 남는다.

const LOST =
  '수신처에 전달되지 않는 판정 정정 통보가 2건 있습니다. 판정 번호 inspection-1, inspection-2.';
const UNKNOWN = '수신처에 전달되지 않는 판정 정정 통보가 몇 건인지 확인할 수 없습니다.';

async function remove(page: Page, record: string, width: number, height: number, message: string) {
  await page.setViewportSize({ width, height });
  await page.goto('/?fake=fast&record=' + record);
  await page.getByRole('button', { name: "'포장 부품 종류' 더보기" }).click();
  await page.getByRole('menuitem', { name: '삭제' }).click();
  const ask = page.getByRole('alertdialog');
  await expect(ask).toContainText(message);
  await ask.getByRole('button', { name: '영구 삭제' }).click();
  await expect(ask).toHaveCount(0);
}

for (const [width, height] of [
  [1366, 768],
  [390, 700],
] as const)
  for (const [record, message] of [
    ['undelivered-corrections', LOST],
    ['holds-unavailable', UNKNOWN],
  ] as const)
    test(`삭제 결과의 정정 안내는 닫을 때까지 남는다 ${record} ${width}`, async ({ page }) => {
      await remove(page, record, width, height, message);
      const result = page.getByRole('alert').filter({ hasText: message });
      await expect(result).toBeInViewport({ ratio: 1 });
      // 알림 줄이 사라지는 시간보다 오래 둔다
      await page.waitForTimeout(12_000);
      await expect(result).toBeInViewport({ ratio: 1 });
      await expect(result).toContainText('직접 알려 주십시오.');
      await page.getByRole('dialog').getByRole('button', { name: '닫기' }).click();
      await expect(result).toHaveCount(0);
      await expect(page.getByRole('button', { name: "'포장 부품 종류' 더보기" })).toHaveCount(0);
    });
