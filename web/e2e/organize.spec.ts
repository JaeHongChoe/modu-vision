import { expect, test, type Page } from '@playwright/test';
import { openFind } from './label-page';
import { contrast, type Rgb } from '../src/domain/colorVision';

// 자료 정리: 사진 이름 검색, 태그·촬영 정보 지정과 조건, CSV로 촬영 정보 불러오기, 저장한 시점 비교.
// 가짜 어댑터(?fake=fast)의 샘플 프로젝트(양품 12장 · 불량 12장, IMG_001~IMG_024) 위에서 돈다.

async function sample(page: Page) {
  await page.goto('/?fake=fast');
  await page.getByRole('button', { name: '샘플로 시작' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
  await openFind(page);
}

const bar = (page: Page) => page.getByRole('region', { name: '자료 정리' });
const status = (page: Page) => bar(page).getByRole('status');
const thumbs = (page: Page) => page.locator('[id^="bin-"] button.thumb');
const drawer = (page: Page) => page.getByRole('dialog');
const pick = (page: Page, name: string) => bar(page).getByRole('combobox', { name, exact: true });

async function openTool(page: Page, tool: string) {
  await page.locator('#main').getByRole('button', { name: '도구', exact: true }).click();
  await page.getByRole('menuitem', { name: tool }).click();
}

test('사진 이름으로 찾으면 맞는 사진만 보이고, 주소에 남으며, 조건을 지우면 모두 돌아온다', async ({
  page,
}) => {
  await sample(page);
  await expect(thumbs(page)).toHaveCount(24);
  const bins = await page.locator('[id^="bin-"]').count();

  await bar(page).getByLabel('사진 이름 검색').fill('img_01');
  await expect(status(page)).toHaveText('조건에 맞는 사진 10장 · 전체 24장');
  await expect(thumbs(page)).toHaveCount(10);
  await expect(page.locator('.board-summary')).toContainText('검색 결과 10장');
  await expect(page.locator('.board-summary')).not.toContainText('전체 10장');
  const left = (await bar(page).getByLabel('사진 이름 검색').boundingBox())!.x;
  await expect(page).toHaveURL(/[?&]q=img_01/);
  await expect(
    page.getByText(
      '조건에 맞는 사진만 보입니다. 검색 조건은 학습·검증·시험에 사용할 사진을 바꾸지 않습니다.',
    ),
  ).toBeVisible();
  // 이름표 칸은 그대로 있고, 칸마다 맞는 사진만 센다
  await expect(page.locator('[id^="bin-"]')).toHaveCount(bins);

  // 아무것도 맞지 않으면 그렇다고 말한다
  await bar(page).getByLabel('사진 이름 검색').fill('없는이름');
  await expect(
    page.getByText('조건에 맞는 사진이 없습니다. 조건을 줄이거나 지우십시오.'),
  ).toBeVisible();

  expect((await bar(page).getByLabel('사진 이름 검색').boundingBox())!.x).toBe(left);
  await bar(page).getByRole('button', { name: '조건 지우기' }).click();
  await expect(thumbs(page)).toHaveCount(24);
  await expect(page).not.toHaveURL(/[?&]q=/);
});

test('조건에 맞는 사진 전체와 고른 사진에 태그·촬영 정보를 지정하고, 그 조건으로 찾는다', async ({
  page,
}) => {
  await sample(page);
  // 카메라는 촬영 장비가 남긴 정보로 이미 있다
  await pick(page, '카메라').selectOption('시험 카메라 1');
  await expect(status(page)).toHaveText('조건에 맞는 사진 12장 · 전체 24장');

  await bar(page).getByRole('button', { name: '맞는 사진 12장에 태그·정보 지정…' }).click();
  await expect(drawer(page)).toContainText('조건에 맞는 사진 12장');
  await expect(drawer(page)).toContainText('학습과 판정에는 쓰이지 않습니다');
  // 바꿀 내용 없이 적용하면 막는다
  await drawer(page).getByRole('button', { name: '적용' }).click();
  await expect(drawer(page)).toContainText('바꿀 내용을 하나 이상 고르십시오.');

  // 잘못된 태그는 받지 않는다
  await drawer(page).getByLabel('붙일 태그').fill('긁힘;찍힘');
  await drawer(page).getByRole('button', { name: '추가', exact: true }).click();
  await expect(drawer(page)).toContainText('태그는 1~40자로 입력하고');
  await drawer(page).getByLabel('붙일 태그').fill('긁힘 의심');
  await drawer(page).getByRole('button', { name: '추가', exact: true }).click();
  await drawer(page).getByRole('radiogroup', { name: 'LOT' }).getByLabel('지정').check();
  await drawer(page).getByLabel('LOT 값').fill('시험-A');
  await drawer(page).getByRole('button', { name: '적용' }).click();
  await expect(page.getByText('사진 12장의 태그와 촬영 정보를 바꿨습니다.')).toBeVisible();
  await expect(drawer(page)).toHaveCount(0);

  await bar(page).getByRole('button', { name: '조건 지우기' }).click();
  await pick(page, '태그').selectOption('긁힘 의심');
  await expect(status(page)).toHaveText('조건에 맞는 사진 12장 · 전체 24장');
  await pick(page, '태그').selectOption({ label: '태그 없음 (12)' });
  await expect(status(page)).toHaveText('조건에 맞는 사진 12장 · 전체 24장');
  await bar(page).getByRole('button', { name: '조건 지우기' }).click();
  await pick(page, 'LOT').selectOption('시험-A');
  await expect(status(page)).toHaveText('조건에 맞는 사진 12장 · 전체 24장');
  await bar(page).getByRole('button', { name: 'LOT 시험-A 조건 빼기' }).click();
  await expect(bar(page).getByRole('status')).toHaveCount(0);

  // 고른 사진 2장에만 태그를 붙인다
  await thumbs(page).nth(0).click();
  await thumbs(page)
    .nth(1)
    .click({ modifiers: ['Shift'] });
  const selbar = page.getByRole('region', { name: '선택한 사진' });
  await selbar.getByRole('button', { name: '선택한 사진 2장의 태그와 촬영 정보 지정' }).click();
  await expect(drawer(page)).toContainText('선택한 사진 2장');
  await drawer(page).getByLabel('붙일 태그').fill('재검토');
  await drawer(page).getByRole('button', { name: '추가', exact: true }).click();
  await drawer(page).getByRole('button', { name: '적용' }).click();
  await expect(page.getByText('사진 2장의 태그와 촬영 정보를 바꿨습니다.')).toBeVisible();
  await pick(page, '태그').selectOption('재검토');
  await expect(status(page)).toHaveText('조건에 맞는 사진 2장 · 전체 24장');

  // 촬영일 범위와 빠진 정보 조건
  await bar(page).getByRole('button', { name: '조건 지우기' }).click();
  await bar(page).getByLabel('촬영일 시작').fill('2026-11-01');
  await bar(page).getByLabel('촬영일 끝').fill('2026-11-02');
  await expect(status(page)).toHaveText('조건에 맞는 사진 8장 · 전체 24장');
  await bar(page).getByRole('button', { name: '조건 지우기' }).click();
  await bar(page).getByRole('button', { name: '조건 더 보기' }).click();
  await pick(page, '촬영 정보 없음').selectOption('lot');
  await expect(status(page)).toHaveText('조건에 맞는 사진 12장 · 전체 24장');
});

test('CSV로 촬영 정보를 미리 보고, 맞지 않는 줄은 이유와 함께 빼고 적용한다', async ({ page }) => {
  await sample(page);
  await openTool(page, '촬영 정보 불러오기(CSV)');
  await expect(drawer(page)).toContainText('먼저 미리 보고, 확인한 뒤 적용합니다.');
  const csv = [
    '파일,LOT,카메라,촬영일,태그',
    'IMG_001.jpg,시험-B,,2026-12-01 09:30,야간;재검토',
    'C:\\photos\\IMG_002.jpg,시험-B,,,',
    'IMG_999.jpg,시험-B,,,',
    'IMG_003.jpg,,,2026-13-45,',
  ].join('\n');
  await drawer(page)
    .locator('input[type="file"]')
    .setInputFiles({ name: 'info.csv', mimeType: 'text/csv', buffer: Buffer.from(csv, 'utf8') });
  await expect(drawer(page)).toContainText('고른 파일: info.csv');
  await drawer(page).getByRole('button', { name: '미리 보기' }).click();
  await expect(drawer(page)).toContainText('4줄 중 2줄이 사진과 맞습니다.');
  await expect(drawer(page)).toContainText('적용하지 않을 줄 2개');
  await expect(drawer(page)).toContainText('이 이름의 사진이 없습니다');
  await expect(drawer(page)).toContainText('값의 형식이 맞지 않습니다');
  // 미리 보기만으로는 바뀌지 않는다
  await page.keyboard.press('Escape');
  await expect(pick(page, 'LOT').locator('option')).toHaveCount(1);

  await openTool(page, '촬영 정보 불러오기(CSV)');
  await drawer(page)
    .locator('input[type="file"]')
    .setInputFiles({ name: 'info.csv', mimeType: 'text/csv', buffer: Buffer.from(csv, 'utf8') });
  await drawer(page).getByRole('button', { name: '미리 보기' }).click();
  await drawer(page).getByRole('button', { name: '2장에 적용' }).click();
  await expect(page.getByText('사진 2장에 촬영 정보를 적용했습니다.')).toBeVisible();
  await page.keyboard.press('Escape');
  await pick(page, 'LOT').selectOption('시험-B');
  await expect(status(page)).toHaveText('조건에 맞는 사진 2장 · 전체 24장');
  await bar(page).getByRole('button', { name: '조건 지우기' }).click();
  await pick(page, '태그').selectOption('야간');
  await expect(thumbs(page)).toHaveCount(1);
  await expect(thumbs(page).first()).toHaveAttribute('aria-label', /IMG_001/);
});

test('자료 시점을 저장하고 이름표를 옮긴 뒤 지금과 비교해 바뀐 사진만 본다', async ({ page }) => {
  await sample(page);
  await openTool(page, '자료 시점 저장');
  await expect(drawer(page)).toContainText('아직 저장한 시점이 없습니다.');
  await drawer(page).getByLabel('시점 이름').fill('1차 학습 전');
  await drawer(page).getByRole('button', { name: '자료 시점 저장' }).click();
  await expect(page.getByText('자료 시점 ‘1차 학습 전’을 저장했습니다.')).toBeVisible();
  await expect(drawer(page).getByRole('row', { name: /1차 학습 전/ })).toContainText('24장');
  // 같은 이름은 다시 만들지 않는다
  await drawer(page).getByLabel('시점 이름').fill('1차 학습 전');
  await drawer(page).getByRole('button', { name: '자료 시점 저장' }).click();
  await expect(drawer(page).getByRole('row', { name: /1차 학습 전/ })).toHaveCount(1);
  await page.keyboard.press('Escape');

  // 양품 사진 하나를 불량으로 옮긴다
  const good = page.locator('[id^="bin-"]', { has: page.locator('.tag', { hasText: /^양품$/ }) });
  await good.locator('button.thumb').first().click();
  await page
    .getByRole('region', { name: '선택한 사진' })
    .getByRole('button', { name: /불량/ })
    .first()
    .click();
  await expect(page.getByText(/^이름표 변경 완료 · .+ · 사진 1장$/)).toBeVisible();

  await openTool(page, '자료 시점 저장');
  await drawer(page).getByRole('button', { name: '지금과 비교' }).click();
  await expect(drawer(page)).toContainText('‘1차 학습 전’과 지금 비교');
  const counts = drawer(page).locator('.snapshot-counts');
  await expect(counts.locator('div', { hasText: '이름표를 수정한 사진' })).toContainText('1장');
  await expect(counts.locator('div', { hasText: '같은 사진' })).toContainText('23장');
  await expect(drawer(page).getByRole('button', { name: '추가된 사진 보기' })).toBeDisabled();
  await expect(
    drawer(page).getByRole('button', { name: '태그·촬영 정보 변경 보기' }),
  ).toBeDisabled();
  await drawer(page).getByRole('button', { name: '이름표 수정 보기' }).click();
  await expect(drawer(page)).toHaveCount(0);
  await expect(status(page)).toHaveText('조건에 맞는 사진 1장 · 전체 24장');
  await expect(thumbs(page)).toHaveCount(1);
  await expect(page).toHaveURL(/[?&]scope=changed/);

  // 목록 내려받기
  await bar(page).getByRole('button', { name: '조건 지우기' }).click();
  await openTool(page, '자료 시점 저장');
  const download = page.waitForEvent('download');
  await drawer(page).getByRole('button', { name: '1차 학습 전 사진 목록 CSV 내려받기' }).click();
  const file = await download;
  expect(file.suggestedFilename()).toMatch(/\.csv$/);

  // 지우기는 확인을 거친다
  await drawer(page).getByRole('button', { name: '1차 학습 전 저장한 시점 지우기' }).click();
  await expect(page.getByText('저장한 시점 ‘1차 학습 전’을 지울까요?')).toBeVisible();
  await page.getByRole('button', { name: '지우기', exact: true }).last().click();
  await expect(page.getByText('저장한 시점을 지웠습니다.')).toBeVisible();
  await expect(drawer(page)).toContainText('아직 저장한 시점이 없습니다.');
});

for (const width of [1366, 1920]) {
  for (const scheme of ['light', 'dark'] as const) {
    test(`자료 정리 막대가 ${width}px ${scheme === 'dark' ? '어두운' : '밝은'} 화면에서 넘치지 않는다`, async ({
      page,
    }) => {
      await page.setViewportSize({ width, height: 900 });
      await page.emulateMedia({ colorScheme: scheme });
      await sample(page);
      const hints = await bar(page)
        .locator('input[placeholder]')
        .evaluateAll((fields) =>
          fields.map((field) => {
            const rgb = (color: string) => color.match(/\d+/g)!.map(Number) as unknown as Rgb;
            const input = getComputedStyle(field);
            const hint = getComputedStyle(field, '::placeholder');
            return {
              ink: rgb(input.color),
              example: rgb(hint.color),
              paper: rgb(input.backgroundColor),
              opacity: hint.opacity,
            };
          }),
        );
      expect(hints).toHaveLength(3);
      for (const hint of hints) {
        expect(hint.opacity).toBe('1');
        expect(contrast(hint.example, hint.paper)).toBeGreaterThanOrEqual(4.5);
        expect(hint.ink).toEqual(hints[0]!.ink);
        expect(hint.ink).not.toEqual(hint.example);
      }
      await bar(page).getByLabel('사진 이름 검색').fill('IMG_00');
      await pick(page, '카메라').selectOption('시험 카메라 2');
      await bar(page).getByRole('button', { name: '조건 더 보기' }).click();
      await expect(status(page)).toHaveText('조건에 맞는 사진 4장 · 전체 24장');
      const overflow = await page.evaluate(
        () => document.documentElement.scrollWidth - document.documentElement.clientWidth,
      );
      expect(overflow).toBeLessThanOrEqual(0);
      const box = await bar(page).boundingBox();
      expect(box && box.x + box.width).toBeLessThanOrEqual(width);
    });
  }
}
