import { readFileSync } from 'node:fs';
import { expect, type Locator } from '@playwright/test';

/** 운영 모델로 검사했는지에 따라 보고서 단추와 문서 제목이 달라진다. */
export async function downloadInspectionReport(card: Locator, trial: boolean) {
  const page = card.page();
  const fieldTitle = '현장 검사 보고서';
  const trialTitle = '비운영 검사 보고서 · 현장 판정 아님';
  const title = trial ? trialTitle : fieldTitle;
  const button = card.getByRole('button', { name: title, exact: true });
  await expect(button).toBeVisible();
  await expect(card.getByRole('button', { name: trial ? fieldTitle : trialTitle })).toHaveCount(0);
  await button.click();
  await expect(card.getByText('보고서를 만들었습니다.')).toBeVisible({ timeout: 120_000 });
  const html = page.waitForEvent('download');
  await card.getByRole('button', { name: 'HTML로 내려받기' }).click();
  const document = await html;
  const contents = readFileSync((await document.path())!, 'utf8');
  const number = contents.match(/RPT-[0-9A-F]{10}/)?.[0];
  expect(number).toBeTruthy();
  expect(document.suggestedFilename()).toContain(number);
  await expect(card).toContainText(number!);
  expect(contents).toContain('<html');
  expect(contents).toContain(title);
  if (trial) expect(contents).toContain('자동 합격 근거로 사용하지 마십시오.');
  const xlsx = page.waitForEvent('download');
  await card.getByRole('button', { name: 'XLSX로 내려받기' }).click();
  expect((await xlsx).suggestedFilename()).toContain(number);
  expect(
    readFileSync((await (await xlsx).path())!)
      .subarray(0, 2)
      .toString(),
  ).toBe('PK');
  return contents;
}
