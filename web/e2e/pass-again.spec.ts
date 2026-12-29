import { expect, test, type Page } from '@playwright/test';
import { confirmKey } from './confirm';

/**
 * 한 번 더 확인하는 합격은 합격 키가 아닌 Enter로 확정한다. 같은 키를 박자에 맞춰 두 번 누른 것은 다시 본 것이 아니다.
 * 누르고 있는 Enter는 어디에서도 한 번이다.
 */

const armed = (page: Page) => page.locator('.review .decide-armed');
const number = (page: Page) => page.locator('.review h2 .mono');
const last = (page: Page) => page.locator('.review-last:not(.review-key-help)');

async function openReview(page: Page, more = '') {
  await page.goto(`/p/recent-screw/operate/inspect?fake=fast${more}`);
  const [chooser] = await Promise.all([
    page.waitForEvent('filechooser'),
    page.getByRole('button', { name: '사진 선택', exact: true }).click(),
  ]);
  await chooser.setFiles(
    Array.from({ length: 24 }, (_, i) => ({
      name: `DW_${String(i + 1).padStart(3, '0')}.png`,
      mimeType: 'image/png',
      buffer: Buffer.from('x'.repeat(200)),
    })),
  );
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await page.getByRole('button', { name: '확인 시작' }).click({ timeout: 30_000 });
}

/** 모델이 불량으로 본 사진, 또는 다른 사유 없이 양품으로 본 사진까지 넘긴다. */
async function to(page: Page, lean: '불량' | '양품') {
  const opinion = page.locator('.review .review-opinion dd').first();
  for (let i = 0; i < 40; i++) {
    await page.locator('.review[data-confirm-photo]').waitFor();
    if (
      (await opinion.count()) &&
      (await opinion.innerText()).startsWith(lean) &&
      (lean === '불량' || !(await page.locator('.review .warn-text').count()))
    )
      return number(page).innerText();
    await page.keyboard.press(']');
  }
  throw new Error('no photo of this kind');
}

test('다시 물은 합격은 P를 거듭 눌러도 기록하지 않고 Enter로 한 번에 기록한다', async ({
  page,
}) => {
  await openReview(page);
  const no = await to(page, '불량');
  await confirmKey(page, 'p');
  await expect(armed(page)).toContainText(
    'Enter 키를 누르거나 ‘합격으로 확정’ 단추를 한 번 더 누르십시오.',
  );
  for (let i = 0; i < 3; i++) {
    await confirmKey(page, 'p');
    await page.waitForTimeout(500);
    await expect(number(page)).toHaveText(no);
    await expect(armed(page)).toBeVisible();
  }
  await expect(last(page)).toHaveCount(0);
  await confirmKey(page, 'Enter');
  await expect(last(page)).toContainText(`${no} · 합격으로 확정`);
});

test('안내가 0.4초 보이기 전의 Enter와 누르고 있는 Enter는 기록하지 않는다', async ({ page }) => {
  await openReview(page);
  const no = await to(page, '불량');
  const at = await page.evaluate(() => {
    const send = (key: string, code: string) => {
      for (const type of ['keydown', 'keyup'])
        document.activeElement!.dispatchEvent(
          new KeyboardEvent(type, { key, code, bubbles: true, cancelable: true }),
        );
    };
    send('p', 'KeyP');
    return new Promise<boolean>((done) =>
      setTimeout(() => {
        send('Enter', 'Enter');
        done(!!document.querySelector('.review .decide-armed'));
      }, 150),
    );
  });
  expect(at).toBe(true);
  await page.waitForTimeout(600);
  await expect(number(page)).toHaveText(no);
  await expect(armed(page)).toBeVisible();
  // 누르고 있는 Enter는 이 사진 하나만 기록하고, 다음 사진은 건드리지 않는다
  await page.locator('.review[data-confirm-photo]').waitFor();
  await page.keyboard.down('Enter');
  await expect(last(page)).toContainText(`${no} · 합격으로 확정`);
  const next = await number(page).innerText();
  for (let i = 0; i < 25; i++) {
    await page.keyboard.down('Enter');
    await page.waitForTimeout(40);
  }
  await expect(number(page)).toHaveText(next);
  await page.keyboard.up('Enter');
});

test('1초 안에 확정한 합격이 셋 이어지면 네 번째는 사유를 말하고 Enter로 확인한다', async ({
  page,
}) => {
  await openReview(page);
  for (let i = 0; i < 3; i++) {
    const no = await to(page, '양품');
    // 넘기며 본 시간이 아니라 이 사진을 본 시간을 잰다: 받을 수 있게 되자마자 누른다
    await confirmKey(page, 'p');
    await expect(last(page)).toContainText(`${no} · 합격으로 확정`);
  }
  const fourth = await to(page, '양품');
  await confirmKey(page, 'p');
  await expect(armed(page)).toHaveText(
    '바로 앞의 합격 3장을 모두 1초 안에 확정했습니다. 사진을 다시 보십시오. ' +
      '그래도 양품이 확실할 때만 Enter 키를 누르거나 ‘합격으로 확정’ 단추를 한 번 더 누르십시오.',
  );
  await expect(number(page)).toHaveText(fourth);
  await confirmKey(page, 'Enter');
  await expect(last(page)).toContainText(`${fourth} · 합격으로 확정`);
  // 확인하고 나면 처음부터 센다
  const fifth = await to(page, '양품');
  await confirmKey(page, 'p');
  await expect(last(page)).toContainText(`${fifth} · 합격으로 확정`);
});

test('프로젝트 메뉴의 삭제에서 Enter를 누르고 있어도 이름 변경으로 이어지지 않는다', async ({
  page,
}) => {
  await page.goto('/?fake=fast');
  const menu = page.getByRole('button', { name: "'포장 부품 종류' 더보기" });
  await menu.focus();
  await page.keyboard.press('Enter');
  const remove = page.getByRole('menuitem', { name: '삭제' });
  await remove.focus();
  await page.keyboard.down('Enter');
  for (let i = 0; i < 30; i++) {
    await page.keyboard.down('Enter');
    await page.waitForTimeout(40);
  }
  await expect(page.getByRole('alertdialog')).toBeVisible();
  await expect(page.getByRole('menu')).toHaveCount(0);
  await page.keyboard.up('Enter');
  await expect(page.getByRole('alertdialog')).toBeVisible();
  await expect(page.getByRole('textbox', { name: /이름/ })).toHaveCount(0);
});

test('도우미 안에서 누른 Enter는 물은 합격을 확정하지 않는다', async ({ page }) => {
  await page.addInitScript(() => localStorage.setItem('mv-assistant-open', '1'));
  await page.setViewportSize({ width: 1600, height: 900 });
  await openReview(page, '&assistant=idle');
  const no = await to(page, '불량');
  await confirmKey(page, 'p');
  await expect(armed(page)).toBeVisible();
  await page.waitForTimeout(500);
  await page.locator('#assistant-panel').evaluate((panel: HTMLElement) => {
    panel.tabIndex = -1;
    panel.focus();
  });
  await page.keyboard.press('Enter');
  await page.waitForTimeout(500);
  await expect(number(page)).toHaveText(no);
  await expect(last(page)).toHaveCount(0);
});
