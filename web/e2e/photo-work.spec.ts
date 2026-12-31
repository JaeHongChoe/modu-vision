import { expect, test, type Page } from '@playwright/test';
import { openFind } from './label-page';

// 사진 화면의 이름표 상태 조건과 일괄 작업(제외·되돌리기·영구 삭제·맡기기).
// 가짜 어댑터(?fake=fast)의 샘플 프로젝트(양품 12장 · 불량 12장) 위에서 돈다.

async function sample(page: Page, query = '') {
  await page.goto(`/?fake=fast${query}`);
  await page.getByRole('button', { name: '샘플로 시작' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
  await openFind(page);
}

const bar = (page: Page) => page.getByRole('region', { name: '자료 정리' });
const status = (page: Page) => bar(page).getByRole('status');
const thumbs = (page: Page) => page.locator('[id^="bin-"] button.thumb');
const selbar = (page: Page) => page.getByRole('region', { name: '선택한 사진' });
const pick = (page: Page, name: string) => bar(page).getByRole('combobox', { name, exact: true });
const toast = (page: Page) => page.locator('.toast');

async function openTool(page: Page, tool: string) {
  await page.locator('#main').getByRole('button', { name: '도구', exact: true }).click();
  await page.getByRole('menuitem', { name: tool }).click();
}

test('이름표 상태로 찾고, 조건 칩으로 지운다', async ({ page }) => {
  await sample(page);
  await pick(page, '이름표 상태').selectOption({ label: '이름표 있음 (24)' });
  await expect(status(page)).toHaveText('조건에 맞는 사진 24장 · 전체 24장');
  await expect(page).toHaveURL(/[?&]state=labeled/);
  await pick(page, '이름표 상태').selectOption('unlabeled');
  await expect(page.getByText('조건에 맞는 사진이 없습니다.', { exact: false })).toBeVisible();
  await bar(page).getByRole('button', { name: '이름표 상태: 이름표 없음 조건 빼기' }).click();
  await expect(thumbs(page)).toHaveCount(24);
});

test('고른 사진을 제외하면 사진 수에서 빠지고, 알림의 되돌리기로 돌아온다', async ({ page }) => {
  await sample(page);
  await thumbs(page).nth(0).click();
  await thumbs(page)
    .nth(1)
    .click({ modifiers: ['Shift'] });
  await selbar(page).getByRole('button', { name: '선택한 사진 2장 제외' }).click();
  await expect(toast(page)).toContainText('사진 2장을 제외했습니다.');
  await expect(thumbs(page)).toHaveCount(22);
  await expect(selbar(page)).toHaveCount(0);
  await toast(page).getByRole('button', { name: '되돌리기' }).click();
  await expect(toast(page)).toContainText('사진 2장을 되돌렸습니다.');
  await expect(thumbs(page)).toHaveCount(24);
});

test('제외한 사진 서랍에서 되돌리고, 영구 삭제는 확인을 거친다', async ({ page }) => {
  await sample(page);
  await openTool(page, '제외한 사진');
  await expect(page.getByRole('dialog')).toContainText('제외한 사진이 없습니다.');
  await page.keyboard.press('Escape');

  for (let i = 0; i < 2; i++) {
    await thumbs(page).first().click();
    await selbar(page).getByRole('button', { name: '선택한 사진 1장 제외' }).click();
    await expect(thumbs(page)).toHaveCount(23 - i);
  }
  await openTool(page, '제외한 사진');
  const drawer = page.getByRole('dialog');
  await expect(drawer).toContainText('제외한 사진 2장');
  await expect(drawer.getByRole('button', { name: '되돌리기' })).toBeDisabled();
  await drawer.getByRole('checkbox').first().check();
  await drawer.getByRole('button', { name: '되돌리기' }).click();
  await expect(toast(page)).toContainText('사진 1장을 되돌렸습니다.');
  await expect(drawer).toContainText('제외한 사진 1장');
  await expect(thumbs(page)).toHaveCount(23);

  await drawer.getByRole('checkbox').first().check();
  await drawer.getByRole('button', { name: '영구 삭제…' }).click();
  const confirm = page.getByRole('alertdialog');
  await expect(confirm).toContainText('제외한 사진 1장을 영구 삭제하시겠습니까?');
  await expect(confirm).toContainText('되돌릴 수 없습니다');
  await confirm.getByRole('button', { name: '영구 삭제' }).click();
  await expect(toast(page)).toContainText('사진 1장을 영구 삭제했습니다.');
  await expect(drawer).toContainText('제외한 사진이 없습니다.');
});

test('조건에 맞는 사진 모두를 확인한 뒤 제외한다', async ({ page }) => {
  await sample(page);
  await pick(page, '카메라').selectOption('시험 카메라 1');
  await expect(status(page)).toHaveText('조건에 맞는 사진 12장 · 전체 24장');
  await bar(page).getByRole('button', { name: '맞는 사진 12장 제외…' }).click();
  const confirm = page.getByRole('alertdialog');
  await expect(confirm).toContainText('학습·평가·사진 수에 들어가지 않습니다');
  await confirm.getByRole('button', { name: '제외', exact: true }).click();
  await expect(toast(page)).toContainText('사진 12장을 제외했습니다.');
  await bar(page).getByRole('button', { name: '조건 지우기' }).click();
  await expect(thumbs(page)).toHaveCount(12);
});

test('단일 사용자 설치에는 맡기기와 맡은 사람 조건이 없다', async ({ page }) => {
  await sample(page);
  await thumbs(page).first().click();
  await expect(selbar(page).getByRole('button', { name: /맡기기/ })).toHaveCount(0);
  await bar(page).getByRole('button', { name: '조건 더 보기' }).click();
  await expect(pick(page, '맡은 사람')).toHaveCount(0);
  await expect(pick(page, '확인한 사람')).toBeVisible();
});

test('팀 서버에서는 고른 사진을 라벨러에게 맡기고, 맡은 사람으로 찾고, 되돌린다', async ({
  page,
}) => {
  await sample(page, '&record=team-people');
  await thumbs(page).nth(0).click();
  await thumbs(page)
    .nth(2)
    .click({ modifiers: ['Shift'] });
  await selbar(page).getByRole('button', { name: '선택한 사진 3장을 라벨러에게 맡기기' }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toContainText('사진 3장 맡기기');
  await expect(dialog.getByRole('button', { name: '맡기기' })).toBeDisabled();
  await dialog.getByLabel('맡을 사람').selectOption({ label: '맡김 풀기' });
  await expect(dialog).toContainText("맡김을 풀면 '맡은 사람 없음' 조건으로 찾을 수 있습니다.");
  await dialog.getByLabel('맡을 사람').selectOption({ label: '라벨러 가' });
  await expect(dialog).toContainText("고른 사람은 사진 화면의 '맡은 사람' 조건으로");
  await dialog.getByRole('button', { name: '맡기기' }).click();
  await expect(toast(page)).toContainText('사진 3장을 라벨러 가에게 맡겼습니다.');

  await bar(page).getByRole('button', { name: '조건 더 보기' }).click();
  await pick(page, '맡은 사람').selectOption({ label: '라벨러 가 (3)' });
  await expect(status(page)).toHaveText('조건에 맞는 사진 3장 · 전체 24장');
  await expect(page).toHaveURL(/[?&]assignee=labeller-a/);
  await expect(
    bar(page).getByRole('button', { name: '맡은 사람 라벨러 가 조건 빼기' }),
  ).toBeVisible();

  await pick(page, '맡은 사람').selectOption({ label: '맡은 사람 없음 (21)' });
  await expect(status(page)).toHaveText('조건에 맞는 사진 21장 · 전체 24장');
  await bar(page).getByRole('button', { name: '맞는 사진 21장 맡기기…' }).click();
  await expect(dialog.getByLabel('맡을 사람')).toHaveValue('');
  await expect(dialog.getByRole('button', { name: '맡기기' })).toBeDisabled();
  await dialog.getByLabel('맡을 사람').selectOption({ label: '라벨러 나' });
  await dialog.getByRole('button', { name: '맡기기' }).click();
  await expect(toast(page)).toContainText('사진 21장을 라벨러 나에게 맡겼습니다.');
  await toast(page).getByRole('button', { name: '되돌리기' }).click();
  await expect(toast(page)).toContainText('맡김을 이전으로 되돌렸습니다.');
  await expect(status(page)).toHaveText('조건에 맞는 사진 21장 · 전체 24장');
});

for (const width of [1366, 1920]) {
  for (const scheme of ['light', 'dark'] as const) {
    test(`일괄 작업 막대와 조건 더 보기가 ${width}px ${scheme === 'dark' ? '어두운' : '밝은'} 화면에서 넘치지 않는다`, async ({
      page,
    }) => {
      await page.setViewportSize({ width, height: 900 });
      await page.emulateMedia({ colorScheme: scheme });
      await sample(page, '&record=team-people');
      await bar(page).getByRole('button', { name: '조건 더 보기' }).click();
      await pick(page, '이름표 상태').selectOption('labeled');
      await thumbs(page).first().click();
      await expect(selbar(page).getByRole('button', { name: '제외' })).toBeVisible();
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      expect(overflow).toBeLessThanOrEqual(0);
      for (const region of [bar(page), selbar(page)]) {
        const box = await region.boundingBox();
        expect(box && box.x + box.width).toBeLessThanOrEqual(width);
      }
    });
  }
}
