import { writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { type Page } from '@playwright/test';
import { OUT, button, main, unfold, type Tour } from '../tour';

/** 모델과 검사의 보고서(화면, 인쇄, PDF)와 표 파일. 시험 자료가 평가를 바꾸기 전에 만든다. */
export default async function reports(t: Tour) {
  const p = await t.as('manager');
  const id = t.id('main');
  const printed = async (page: Page, name: string) => {
    await page.waitForLoadState();
    await page.setViewportSize({ width: 794, height: 1123 });
    await page.emulateMedia({ media: 'print' });
    await page.waitForTimeout(1500);
    await page.screenshot({ path: join(OUT, `${name}-print-full.png`), fullPage: true });
    writeFileSync(
      join(OUT, `${name}.pdf`),
      await page.pdf({ format: 'A4', printBackground: true }),
    );
    t.log('shot', name + '-print', '');
  };
  const save = async (page: Page, name: string) => {
    const buttons = main(page)
      .locator('button, a')
      .filter({ hasText: /CSV|Excel|엑셀|XLSX|내려받기/ });
    for (let i = 0; i < (await buttons.count()); i += 1) {
      if (!(await buttons.nth(i).isEnabled())) continue;
      const text = (await buttons.nth(i).innerText()).trim();
      const wait = page.waitForEvent('download', { timeout: 30_000 }).catch(() => null);
      await buttons.nth(i).click({ timeout: 5_000 });
      const file = await wait;
      t.log('file', name, `${text} → ${file ? file.suggestedFilename() : '받지 못함'}`);
      await file?.saveAs(join(OUT, 'files', `${name}-${i}-${file.suggestedFilename()}`));
    }
  };
  await p.goto(`/p/${id}/result`);
  await p.waitForTimeout(1500);
  await unfold(p);
  await button(p, /모델 결과 보고서/)
    .first()
    .click();
  const card = main(p).getByRole('button', { name: '인쇄·PDF로 저장' }).first();
  await card.waitFor({ timeout: 120_000 });
  await t.stop('manager', 'report-model-card', () => card.scrollIntoViewIfNeeded(), {
    brief: true,
  });
  await p.context().addInitScript(() => (window.print = () => {}));
  await t.step('model report', async () => {
    const popup = p.waitForEvent('popup');
    await card.click();
    await printed(await popup, 'report-model');
  });
  await t.step('model report files', () => save(p, 'report-model'));
  const run = `/p/${id}/operate/inspect/${t.id('run')}`;
  await p.goto(run);
  await p.waitForTimeout(1500);
  await unfold(p);
  await button(p, /현장 검사 보고서/)
    .first()
    .click();
  await card.waitFor({ timeout: 120_000 });
  await t.stop('manager', 'report-run-card', () => card.scrollIntoViewIfNeeded(), { brief: true });
  await t.step('run report', async () => {
    const popup = p.waitForEvent('popup');
    await card.click();
    await printed(await popup, 'report-run');
  });
  // 표 파일: 화면의 내려받기 단추를 모두 눌러 어떤 파일이 오는지 적는다. 두 번째 확인이 남은 동안
  // 담당자에게는 추이와 평가표가 닫히므로 관리자로 받는다
  const admin = await t.as('admin');
  for (const [name, path, page] of [
    ['run', run, p],
    ['trends', `/p/${id}/operate/trends?days=30`, admin],
    ['records', `/p/${id}/operate/records`, p],
    ['sheet', `/p/${id}/operate/model/evaluation`, admin],
  ] as const)
    await t.step('files ' + name, async () => {
      await page.goto(path);
      await page.waitForTimeout(2500);
      await unfold(page);
      await save(page, name);
    });
}
