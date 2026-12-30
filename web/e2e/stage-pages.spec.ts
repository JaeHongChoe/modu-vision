import { expect, test, type Page } from '@playwright/test';
import { confirmKey } from './confirm';
import { openFaultApp } from './fault-app';

// 한 장씩 확인과 두 사람 확인의 합격은 사진을 어떻게 보았는지 묻는다 (src/domain/passReasons.ts). 가짜 어댑터의 사진은
// 320×240이라 맞춤이 100%보다 크다: 여는 안내는 없고, 확대하면 일부만 본 것이 된다. 원본 조각을 받지 못한 때와
// 서버의 기록은 e2e-http/stage-pages.spec.ts가 큰 사진으로 본다.

const PART = '사진의 일부만 보았습니다. N으로 다음 부분을 보거나 0으로 전체 사진을 보십시오.';

async function openReview(page: Page, photos = 24, holdMap = false) {
  const url = '/p/recent-screw/operate/inspect?fake=fast';
  if (holdMap) {
    await openFaultApp(page, url);
    await page.evaluate(() => {
      window.runFaults.api.explanation = () => new Promise(() => {});
    });
  } else await page.goto(url);
  const [chooser] = await Promise.all([
    page.waitForEvent('filechooser'),
    page.getByRole('button', { name: '사진 선택', exact: true }).click(),
  ]);
  await chooser.setFiles(
    Array.from({ length: photos }, (_, i) => ({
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
      await expect(page.locator('.sight-note')).toHaveCount(0);
      await toModelGood(page);
      const first = await number(page).innerText();
      await enlarge(page);
      await confirmKey(page, 'p');
      await expect(armed(page)).toHaveText(
        `${PART} 그래도 양품이 확실할 때만 Enter 키를 누르거나 ‘합격으로 확정’ 단추를 한 번 더 누르십시오.`,
      );
      await expect(number(page)).toHaveText(first);
      await confirmKey(page, 'Enter');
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
        // 사진 보기가 새 높이를 늦게 읽게 한다: 칸이 이미 커진 뒤에도 사진은 놓아줄 때까지 옛 자리에 있다.
        await page.addInitScript(() => {
          let held: (() => void)[] | null = null;
          Object.assign(window, {
            holdStage: () => (held = []),
            placeStage: () => {
              const runs = held ?? [];
              held = null;
              for (const run of runs) run();
            },
          });
          const Real = window.ResizeObserver;
          window.ResizeObserver = class extends Real {
            constructor(run: ResizeObserverCallback) {
              super((entries, self) => {
                const stage = entries.some((e) => e.target.classList.contains('zs-viewport'));
                if (held && stage) held.push(() => run(entries, self));
                else run(entries, self);
              });
            }
          };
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
        const stage = (what: 'holdStage' | 'placeStage') =>
          page.evaluate((w) => (window as unknown as Record<string, () => void>)[w]!(), what);
        await stage('holdStage');
        await page.setViewportSize(size);
        if (when === '누르기 바로 전에') await ask();
        else await page.waitForTimeout(200);
        expect(await photo.getAttribute('style')).toBe(before);
        await stage('placeStage');
        await expect.poll(() => photo.getAttribute('style')).not.toBe(before);
        await page.waitForTimeout(600);
        await expect(armed(page)).toBeVisible();
        await confirmKey(page, 'Enter');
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
      await confirmKey(page, 'Enter');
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

// 1367은 도우미가 본문 옆에 서는 가장 좁은 폭이다. 1366까지는 본문 위에 겹쳐 사진 칸을 좁히지 않는다.
for (const size of [
  { width: 1367, height: 768 },
  { width: 1920, height: 1080 },
])
  test(`도우미가 사진 칸을 좁힌 바로 뒤에 사진을 움직이면 다시 묻고, 열기만 하면 기다린다 ${size.width}×${size.height}`, async ({
    page,
  }) => {
    await page.setViewportSize(size);
    await openReview(page);
    const stage = page.locator('.review .zs-viewport');
    const panel = page.locator('.assistant-toggle');
    if ((await panel.getAttribute('aria-expanded')) === 'true') await panel.click();
    await expect(panel).toHaveAttribute('aria-expanded', 'false');
    let waits = true;
    /** 합격이 기다리는 동안 도우미를 열고, 정한 때에 사진을 끈 뒤 P를 누른다. 기록했으면 true */
    const carried = async (after: number | null) => {
      await toModelGood(page);
      const no = await number(page).innerText();
      await page.keyboard.press('0');
      await expect(armed(page)).toHaveCount(0);
      await enlarge(page);
      await confirmKey(page, 'p');
      await expect(armed(page)).toBeVisible();
      await page.waitForTimeout(800);
      const wide = (await stage.boundingBox())!;
      await panel.click();
      if (after !== null) {
        await page.waitForTimeout(after);
        await page.mouse.move(wide.x + 120, wide.y + 120);
        await page.mouse.down();
        await page.mouse.move(wide.x + 150, wide.y + 140);
        await page.mouse.up();
      } else {
        await expect.poll(async () => (await stage.boundingBox())!.width).toBeLessThan(wide.width);
        await page.waitForTimeout(700);
        // 1367에서는 사진 칸이 새 폭에 맞는 높이를 한 화면 늦게 받아, 그사이 칸의 아래 끝이 창 밖에 있다. 가려졌는지 살피는
        // 차례가 그 순간에 오면 기다림이 끝난다: 그때 P는 처음 누른 것이다. 1920에서는 늘 기다린다.
        waits = (await armed(page).count()) > 0;
        if (size.width === 1920) expect(waits).toBe(true);
        // 글자를 쓰는 칸에서 나온다. 끌지 않고 누르기만 한 것은 움직인 것이 아니다.
        await page.mouse.click(wide.x + 120, wide.y + 120);
      }
      await page.keyboard.press('Enter');
      await page.waitForTimeout(600);
      const recorded = (await number(page).innerText()) !== no;
      await panel.click();
      await expect.poll(async () => (await stage.boundingBox())!.width).toBe(wide.width);
      return recorded;
    };
    for (const after of [30, 150]) expect(await carried(after), `${after}ms`).toBe(false);
    expect(await carried(null)).toBe(waits);
  });

test('사진의 한쪽이 가려졌다 드러난 바로 뒤의 합격은 받지 않고 너무 이르다고 말한다', async ({
  page,
}) => {
  await openReview(page);
  await toModelGood(page);
  const no = await number(page).innerText();
  await page.locator('.review[data-confirm-photo]').waitFor();
  const said = page.locator('.review .decide-status');
  // 가려진 동안에는 불합격만 받는다. 드러난 것을 화면이 살피기 전과 다시 재는 동안의 P를 한 번에 본다.
  const heard = await page.evaluate(async () => {
    const photo = document.querySelector('.review .zs-viewport')!.getBoundingClientRect();
    const cover = document.createElement('div');
    cover.style.cssText = `position:fixed;z-index:9999;left:${photo.left}px;top:${photo.top}px;width:80px;height:80px;background:#fff`;
    document.body.append(cover);
    await new Promise((done) => setTimeout(done, 900));
    const covered = document.querySelector('.review .decide-status')!.textContent;
    cover.remove();
    for (const type of ['keydown', 'keyup'])
      document.activeElement!.dispatchEvent(
        new KeyboardEvent(type, { key: 'p', code: 'KeyP', bubbles: true, cancelable: true }),
      );
    return covered;
  });
  expect(heard).toContain('사진');
  await expect(said).toHaveText(
    '사진이 화면에 나온 직후의 누름은 받지 않았습니다. 사진을 확인한 뒤 다시 누르십시오.',
  );
  await page.waitForTimeout(500);
  await expect(number(page)).toHaveText(no);
  // 잰 뒤의 같은 키는 받는다
  await confirmKey(page, 'p');
  await expect(page.locator('.review-last')).toContainText(`${no} · 합격으로 확정`);
});

test('크기 안내는 도구 막대 안에 있고 창을 바꾸면 다시 셈한다: 사진과 확정 단추는 움직이지 않는다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 911, height: 412 });
  // 합격할 수 없는 사진에서는 마감 양식이 옆 칸을 쓰므로 판정할 수 있는 사진만 둔다.
  await openReview(page, 12);
  const note = page.locator('.zs-toolbar .sight-note');
  const said = async () =>
    Number(/(\d+)/.exec(await note.locator('[role="status"]').innerText())?.[1]);
  await expect(note).toBeInViewport({ ratio: 0.98 });
  await expect(page.getByRole('button', { name: '안내 닫기' })).toHaveCount(0);
  const small = await said();
  expect(small).toBeLessThan(95);
  // 사진이 95% 이상으로 보이는 창에서는 말하지 않고, 되돌아오면 같은 수를 말한다
  await page.setViewportSize({ width: 1920, height: 1200 });
  await expect(note).toHaveCount(0);
  // 순서와 보류는 사진 위의 한 줄이다
  for (const size of [
    { width: 1920, height: 1200 },
    { width: 1366, height: 768 },
  ]) {
    await page.setViewportSize(size);
    const middles = await page.locator('.review-notes > *').evaluateAll((all) =>
      all.map((one) => {
        const box = one.getBoundingClientRect();
        return Math.round(box.top + box.height / 2);
      }),
    );
    expect(middles).toHaveLength(2);
    expect(Math.abs(middles[0]! - middles[1]!)).toBeLessThanOrEqual(2);
  }
  await page.setViewportSize({ width: 911, height: 412 });
  await expect(note).toHaveCount(1);
  await expect.poll(said).toBe(small);
  const places = () =>
    Promise.all(
      ['.review-image', '.decide-btn.pass', '.decide-btn.fail'].map((part) =>
        page.locator(`.review ${part}`).boundingBox(),
      ),
    );
  const before = await places();
  await confirmKey(page, 'f');
  await expect(page.locator('.review-last')).toContainText('불합격으로 확정');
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
  await expect(armed(page)).toContainText('모델 판단과 다르므로 양품이 확실할 때만');
  expect((await armed(page).innerText()).match(/한 번 더 누르십시오/g)).toHaveLength(1);
  await confirmKey(page, 'Enter');
  await expect(page.locator('.review-last')).toContainText(`${no} · 합격으로 확정`);
});

test('두 사람 확인의 합격도 일부만 보았으면 그 사유를 말하고 두 번에 기록한다', async ({
  page,
}) => {
  await page.goto('/p/recent-screw/operate/inspect?fake=fast&review=second-inspection');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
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
  await page.keyboard.press('Enter');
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

test('모델이 본 곳을 요청한 즉시 합격을 누르면 색을 끄고 한 번 더 묻는다', async ({ page }) => {
  await openReview(page, 24, true);
  await toModelGood(page);
  const toggle = page.getByRole('checkbox', { name: '모델이 본 곳 표시' });
  const pass = page.getByRole('button', { name: '합격으로 확정', exact: true });
  await expect(pass).toBeEnabled();
  const first = await number(page).innerText();
  const place = await pass.boundingBox();
  await expect(toggle).not.toBeChecked();
  await toggle.check();
  await expect(page.getByText('모델이 본 곳을 계산하는 중입니다.')).toBeVisible();
  await expect(page.locator('.explanation-layer')).toHaveCount(0);
  await page.keyboard.press('p');
  await expect(armed(page)).toContainText('색 표시를 껐습니다');
  await expect(toggle).not.toBeChecked();
  await expect(pass).toBeDisabled();
  await expect(pass).toBeEnabled();
  expect(await pass.boundingBox()).toEqual(place);
  await page.keyboard.press('Enter');
  await expect(page.locator('.review-last')).toContainText(`${first} · 합격으로 확정`);
});
