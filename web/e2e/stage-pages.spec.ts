import { expect, test, type Page } from '@playwright/test';
import { confirmKey } from './confirm';

// 한 장씩 확인과 두 사람 확인의 합격은 사진을 어떻게 보았는지 묻는다 (src/domain/passReasons.ts). 가짜 어댑터의 사진은
// 320×240이라 맞춤이 100%보다 크다: 여는 안내는 없고, 확대하면 일부만 본 것이 된다. 원본 조각을 받지 못한 때와
// 서버의 기록은 e2e-http/stage-pages.spec.ts가 큰 사진으로 본다.

const PART = '사진의 일부만 보았습니다. N으로 다음 부분을 보거나 0으로 전체 사진을 보십시오.';

async function openReview(page: Page) {
  await page.goto('/p/recent-screw/operate/inspect?fake=fast');
  const [chooser] = await Promise.all([
    page.waitForEvent('filechooser'),
    page.getByRole('button', { name: '사진 선택', exact: true }).click(),
  ]);
  await chooser.setFiles(
    Array.from({ length: 24 }, (_, i) => ({
      name: `SP_${String(i + 1).padStart(3, '0')}.png`,
      mimeType: 'image/png',
      buffer: Buffer.from('x'.repeat(200)),
    })),
  );
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await page.getByRole('button', { name: '확인 시작' }).click({ timeout: 30_000 });
  await expect(page.getByLabel('한 장씩 확인')).toBeVisible();
}

/** 모델이 양품으로 본 재검 사진(다른 사유로는 묻지 않는 사진)까지 넘긴다 */
async function toModelGood(page: Page) {
  const review = page.getByLabel('한 장씩 확인');
  const opinion = review.locator('.review-opinion dd').first();
  for (let i = 0; i < 40; i++) {
    await page.locator('.review[data-confirm-photo]').waitFor();
    if ((await opinion.count()) > 0 && (await opinion.innerText()).startsWith('양품')) return;
    await page.keyboard.press(']');
  }
  throw new Error('모델이 양품으로 본 재검 사진을 찾지 못했습니다');
}

const number = (page: Page) => page.locator('.review h2 .mono');
const armed = (page: Page) => page.locator('.review .decide-armed');
const enlarge = async (page: Page) => {
  for (let i = 0; i < 3; i++) await page.keyboard.press('+');
};

for (const size of [
  { width: 1366, height: 768 },
  { width: 1920, height: 1080 },
])
  test.describe(`사진을 본 만큼 묻는다 ${size.width}×${size.height}`, () => {
    test.use({ viewport: size });

    test('확대한 채 일부만 본 합격은 한 번 더 묻고, 맞춤에서는 묻지 않는다', async ({ page }) => {
      await openReview(page);
      await expect(page.locator('.sight-note, .sight-mark')).toHaveCount(0);
      await toModelGood(page);
      const first = await number(page).innerText();
      await enlarge(page);
      await confirmKey(page, 'p');
      await expect(armed(page)).toHaveText(
        `${PART} 그래도 양품이 확실할 때만 ‘합격으로 확정’(P)을 한 번 더 누르십시오.`,
      );
      await expect(number(page)).toHaveText(first);
      await confirmKey(page, 'p');
      await expect(page.locator('.review-last')).toContainText(`${first} · 합격으로 확정`);

      await toModelGood(page);
      const second = await number(page).innerText();
      await confirmKey(page, 'p');
      await expect(page.locator('.review-last')).toContainText(`${second} · 합격으로 확정`);
    });

    test('사진을 움직이면 처음부터 다시 묻고, 모든 부분을 보면 한 번에 기록한다', async ({
      page,
    }) => {
      await openReview(page);
      await toModelGood(page);
      const first = await number(page).innerText();
      await enlarge(page);
      await confirmKey(page, 'p');
      await expect(armed(page)).toBeVisible();
      await page.keyboard.press('n');
      await expect(armed(page)).toHaveCount(0);
      // 움직인 직후의 누름도 처음 누른 것이다
      await confirmKey(page, 'p');
      await expect(armed(page)).toBeVisible();
      await page.keyboard.press('n');
      await page.keyboard.press('p');
      await page.waitForTimeout(500);
      await expect(number(page)).toHaveText(first);

      const stage = page.locator('.review .zs');
      for (let i = 0; i < 40; i++) {
        await page.waitForTimeout(700);
        if ((await stage.getAttribute('data-part-never-seen')) === 'false') break;
        await page.keyboard.press('n');
      }
      await expect(stage).toHaveAttribute('data-part-never-seen', 'false');
      await expect(armed(page)).toHaveCount(0);
      await confirmKey(page, 'p');
      await expect(page.locator('.review-last')).toContainText(`${first} · 합격으로 확정`);
    });

    for (const when of ['누르기 바로 전에', '누른 뒤에'])
      test(`${when} 사진 칸의 높이가 달라져 사진이 늦게 다시 놓여도 기다리던 합격은 남는다`, async ({
        page,
      }) => {
        // 사진 보기가 새 높이를 늦게 읽게 한다: 합격을 받는 쪽이 새 칸의 옛 자리를 한 번 본 바로 뒤에 읽는다.
        await page.addInitScript(() => {
          const held: (() => void)[] = [];
          let holds = false;
          Object.assign(window, { holdStage: () => (holds = true) });
          const Real = window.ResizeObserver;
          window.ResizeObserver = class extends Real {
            constructor(run: ResizeObserverCallback) {
              super((entries, self) => {
                const stage = entries.some((e) => e.target.classList.contains('zs-viewport'));
                if (holds && stage) held.push(() => run(entries, self));
                else run(entries, self);
              });
            }
          };
          const find = Element.prototype.querySelector;
          Element.prototype.querySelector = function (this: Element, what: string) {
            if (what === '.zs-content' && held.length)
              for (const run of held.splice(0)) window.setTimeout(run);
            return find.call(this, what);
          } as typeof find;
        });
        // 창을 키운다: 줄이는 동안에는 사진이 잠시 창 밖에 걸쳐 기다리던 합격이 거두어진다
        await page.setViewportSize({ width: size.width, height: size.height - 40 });
        await openReview(page);
        await toModelGood(page);
        const first = await number(page).innerText();
        await enlarge(page);
        const ask = async () => {
          await confirmKey(page, 'p');
          await expect(armed(page)).toBeVisible();
        };
        if (when === '누른 뒤에') await ask();
        const photo = page.locator('.review .zs-content');
        const before = await photo.getAttribute('style');
        await page.evaluate(() => (window as unknown as { holdStage: () => void }).holdStage());
        await page.setViewportSize(size);
        if (when === '누르기 바로 전에') await ask();
        await expect.poll(() => photo.getAttribute('style')).not.toBe(before);
        await page.waitForTimeout(600);
        await expect(armed(page)).toBeVisible();
        await confirmKey(page, 'p');
        await expect(page.locator('.review-last')).toContainText(`${first} · 합격으로 확정`);
      });

    test('누른 뒤 도구 막대의 줄 수가 잠깐 바뀌어 사진이 조금 밀려도 기다리던 합격은 남는다', async ({
      page,
    }) => {
      await openReview(page);
      await toModelGood(page);
      const first = await number(page).innerText();
      await enlarge(page);
      // 다음 부분은 사진의 위쪽 끝이다: 칸이 커졌다 돌아오면 사진이 그 절반만큼 밀린다
      await page.keyboard.press('n');
      await confirmKey(page, 'p');
      await expect(armed(page)).toBeVisible();
      const photo = page.locator('.review .zs-content');
      const before = await photo.getAttribute('style');
      await page.locator('.review .zs-toolbar').evaluate(async (bar: HTMLElement) => {
        const frames = async () => {
          for (let i = 0; i < 2; i++) await new Promise(requestAnimationFrame);
        };
        bar.style.display = 'none';
        await frames();
        bar.style.display = '';
        await frames();
      });
      await expect.poll(() => photo.getAttribute('style')).not.toBe(before);
      await page.waitForTimeout(600);
      await expect(armed(page)).toBeVisible();
      await confirmKey(page, 'p');
      await expect(page.locator('.review-last')).toContainText(`${first} · 합격으로 확정`);
    });

    test('불합격은 확대한 채로도, 합격을 기다리는 동안에도 한 번에 기록한다', async ({ page }) => {
      await openReview(page);
      for (const ask of [false, true]) {
        await toModelGood(page);
        const no = await number(page).innerText();
        await enlarge(page);
        if (ask) {
          await confirmKey(page, 'p');
          await expect(armed(page)).toBeVisible();
        }
        await confirmKey(page, 'f');
        await expect(page.locator('.review-last')).toContainText(`${no} · 불합격으로 확정`);
      }
    });
  });

test('911×412: 여는 안내는 옆 칸에서 다 보이고, 닫아도 사진과 확정 단추가 움직이지 않는다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 911, height: 412 });
  await openReview(page);
  const note = page.locator('.review-side .sight-note');
  for (let i = 0; i < 10 && !(await note.isVisible()); i++) {
    await page.locator('.review').getByText('사진을 불러오는 중').waitFor({ state: 'detached' });
    await page.waitForTimeout(300);
    if (!(await note.isVisible())) await page.keyboard.press(']');
  }
  await expect(note).toBeInViewport({ ratio: 0.98 });
  await expect(page.locator('.sight-note')).toHaveCount(1);
  const places = () =>
    Promise.all(
      ['.review-image', '.decide-btn.pass', '.decide-btn.fail'].map((part) =>
        page.locator(`.review ${part}`).boundingBox(),
      ),
    );
  const before = await places();
  await note.getByRole('button', { name: '안내 닫기' }).click();
  await expect(note).toHaveCount(0);
  expect(await places()).toEqual(before);
});

test('모델과 다른 합격을 일부만 보고 누르면 두 사유를 한 안내로 말하고 두 번에 기록한다', async ({
  page,
}) => {
  await openReview(page);
  const opinion = page.locator('.review .review-opinion dd').first();
  for (let i = 0; i < 40; i++) {
    await page.locator('.review[data-confirm-photo]').waitFor();
    if ((await opinion.innerText()).startsWith('불량')) break;
    await page.keyboard.press(']');
  }
  const no = await number(page).innerText();
  await enlarge(page);
  await confirmKey(page, 'p');
  await expect(armed(page)).toHaveCount(1);
  await expect(armed(page)).toContainText(PART);
  await expect(armed(page)).toContainText('모델 판단과 다르게 합격으로 확정합니다.');
  expect((await armed(page).innerText()).match(/한 번 더 누르십시오/g)).toHaveLength(1);
  await confirmKey(page, 'p');
  await expect(page.locator('.review-last')).toContainText(`${no} · 합격으로 확정`);
});

test('두 사람 확인의 합격도 일부만 보았으면 그 사유를 말하고 두 번에 기록한다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/operate/inspect?fake=fast&review=second-inspection');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await page.getByRole('button', { name: '확인 시작' }).first().click({ timeout: 15_000 });
  const reject = page.getByRole('button', { name: '불합격으로 확정' });
  for (let i = 0; i < 30 && !(await reject.isVisible()); i++) await page.keyboard.press(']');
  await confirmKey(page, 'f');
  await expect(page.locator('.review-last')).toContainText('불합격으로 확정');
  await page.getByRole('link', { name: /^모두비전 오늘로/ }).click();
  await page
    .locator('.queue-row', { hasText: '두 사람 확인' })
    .first()
    .getByRole('button', { name: /맡고 확인 시작/ })
    .click();
  await expect(page.getByRole('heading', { name: '두 사람 확인', level: 1 })).toBeVisible();
  await page.locator('.review[data-confirm-photo]').waitFor();
  await enlarge(page);
  await page.keyboard.press('p');
  await expect(armed(page)).toHaveCount(1);
  await expect(armed(page)).toContainText(PART);
  await page.waitForTimeout(500);
  await page.keyboard.press('p');
  await expect(page.locator('.review-last')).toContainText('합격으로 기록했습니다');
  await expect(page.getByLabel('한 장씩 확인')).toContainText('두 사람 확인을 모두 마쳤습니다.');
});

test('프로젝트 설정에서 찾아야 하는 가장 작은 불량 크기를 정한다', async ({ page }) => {
  await page.goto('/p/recent-screw/settings?fake=fast');
  const card = page.locator('#smallest-defect');
  await expect(card).toContainText('이름표에서 잰 크기가 없습니다.');
  // 재지 않는 것은 불량을 영역으로 칠하는 프로젝트에서만 말한다.
  await expect(card).not.toContainText('재지 않습니다');
  await expect(card).toContainText('필요한 배율은 브라우저 배율 100%를 기준으로 계산합니다.');
  const field = card.getByLabel('크기(원본 사진의 픽셀)');
  await field.fill('0.5');
  await card.getByRole('button', { name: '저장' }).click();
  await expect(card.getByRole('alert')).toHaveText('1에서 10,000 사이의 정수를 입력하십시오.');
  await field.fill('4');
  await card.getByRole('button', { name: '저장' }).click();
  await expect(card.getByRole('status')).toHaveText('저장했습니다.');
  await expect(field).toHaveValue('4');
});
