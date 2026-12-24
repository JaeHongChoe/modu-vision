import { expect, test, type Locator, type Page } from '@playwright/test';
import { confirmKey } from './confirm';

/**
 * 낮은 창에서의 한 장씩 확인: 사진 칸 전체와 확정에 쓰는 모든 단추·칸·안내가 스크롤하지 않아도 함께 보이고,
 * 확정 단추는 사진이 바뀌거나 안내가 나와도 움직이지 않는다. 화면 크기마다 브라우저의 막대 몫으로 100px을 뺀다.
 */
const SCREENS = [
  [1366, 768],
  [1093, 614],
  [911, 512],
  [1920, 1080],
  [1536, 864],
  [1280, 720],
] as const;

const size = (page: Page, [width, height]: readonly [number, number]) =>
  page.setViewportSize({ width, height: height - 100 });

async function startRun(page: Page, query: string) {
  await page.goto('/p/recent-screw/operate/inspect?fake=fast' + query);
  const helper = page.locator('.assistant-toggle[aria-expanded="true"]');
  if (await helper.count()) await helper.click();
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await page.getByRole('heading', { level: 1, name: /^(검사를 마쳤|자동 검사 후)/ }).waitFor();
}

/** 상자 전체가 창 안에 있고, 네 귀퉁이 안쪽과 가운데가 다른 것에 가려지지 않았다. */
async function wholly(target: Locator) {
  await expect
    .poll(() =>
      target.first().evaluate((node) => {
        const b = node.getBoundingClientRect();
        if (window.scrollY !== 0) return `scrolled ${window.scrollY}`;
        if (b.width < 8 || b.height < 8) return `no size ${b.width}x${b.height}`;
        if (b.left < 0 || b.top < 0 || b.right > innerWidth + 0.5 || b.bottom > innerHeight + 0.5)
          return `outside ${b.top}-${b.bottom} of ${innerHeight}`;
        const xs = [b.left + 5, (b.left + b.right) / 2, b.right - 5];
        const ys = [b.top + 5, (b.top + b.bottom) / 2, b.bottom - 5];
        for (const x of xs)
          for (const y of ys) {
            const top = document.elementFromPoint(x, y);
            if (!top || !(node === top || node.contains(top)))
              return `covered at ${x},${y} by ${top?.className}`;
          }
        return 'whole';
      }),
    )
    .toBe('whole');
}

const place = (target: Locator) =>
  target.first().evaluate((node) => {
    const b = node.getBoundingClientRect();
    return [b.x, b.y, b.width, b.height].map((n) => Math.round(n * 100) / 100);
  });

const parts = (page: Page) => ({
  photo: page.locator('.review-image'),
  heading: page.locator('.review h2 .mono'),
  pass: page.getByRole('button', { name: '합격으로 확정', exact: true }),
  reject: page.getByRole('button', { name: '불합격으로 확정', exact: true }),
  armed: page.locator('.decide-armed'),
  last: page.locator('.review-last'),
});

async function toOrdinaryPhoto(page: Page) {
  const { pass } = parts(page);
  for (let i = 0; i < 20 && !(await pass.isVisible()); i++) await page.keyboard.press(']');
  await page.locator('.review[data-confirm-photo]').waitFor();
}

for (const screen of SCREENS) {
  const name = `${screen[0]}×${screen[1]}`;

  test(`${name} 첫 확인: 사진과 확정 단추가 함께 보이고 움직이지 않는다`, async ({ page }) => {
    await size(page, screen);
    await startRun(page, '&record=auto-pass-open');
    await page.getByRole('button', { name: '확인 시작' }).first().click();
    const p = parts(page);

    // 처리하지 못한 사진: 사유 칸과 마감 단추
    await wholly(page.getByLabel('처리 불가 사유'));
    await wholly(page.getByRole('button', { name: '불합격으로 마감' }));
    await wholly(p.photo);

    await toOrdinaryPhoto(page);
    await wholly(p.photo);
    await wholly(p.pass);
    await wholly(p.reject);
    const [photoAt, passAt, rejectAt] = [
      await place(p.photo),
      await place(p.pass),
      await place(p.reject),
    ];
    const still = async () => {
      expect(await place(p.pass)).toEqual(passAt);
      expect(await place(p.reject)).toEqual(rejectAt);
      expect(await place(p.photo)).toEqual(photoAt);
    };

    // 재검 이유가 한 줄이든 네 줄이든 같은 자리다
    const reason = page.locator('.review-opinion dd').last();
    const words = await reason.innerText();
    const heights: number[] = [];
    for (const lines of [1, 4]) {
      await reason.evaluate((node, n) => {
        node.innerHTML = Array.from({ length: n }, () => '확신도 부족').join('<br>');
      }, lines);
      heights.push((await place(reason))[3]!);
      await still();
    }
    expect(heights[1]).toBeGreaterThan(heights[0]! * 3);
    await reason.evaluate((node, text) => (node.textContent = text), words);

    // 합격의 첫 누름: 안내가 단추를 밀지 않는다
    const first = await p.heading.innerText();
    await expect(p.pass).toBeEnabled();
    await p.pass.click();
    await expect(p.armed).toBeVisible();
    await wholly(p.armed);
    await wholly(p.pass);
    await still();
    await expect(p.pass).toBeEnabled();
    await p.pass.click();

    // 방금 확정 줄이 나와도 같은 자리다
    await expect(p.last).toContainText(`${first} · 합격으로 확정`);
    await expect(p.pass).toBeEnabled();
    await still();
    await wholly(p.last);
    await wholly(page.getByRole('button', { name: /^확정 되돌리기/ }));
    await wholly(p.photo);

    // 줄이 나온 채로 다시 합격을 누른다: 안내와 줄이 함께 나오는 가장 좁은 때
    const second = await p.heading.innerText();
    await p.pass.click();
    await expect(p.armed).toBeVisible();
    await wholly(p.armed);
    await wholly(p.photo);
    await still();
    await expect(p.pass).toBeEnabled();
    await p.pass.click();
    await expect(p.last).toContainText(`${second} · 합격으로 확정`);

    // 마침 안내가 나와도 사진과 단추는 그대로다
    const done = page.locator('.review-done');
    const closure = page.getByLabel('처리 불가 사유');
    for (let i = 0; i < 20 && !(await done.isVisible()); i++) {
      const now = await p.heading.innerText();
      await page.locator('.review[data-confirm-photo]').waitFor();
      if (await closure.isVisible()) {
        await closure.fill('파일 손상');
        await page.getByRole('button', { name: '불합격으로 마감' }).click();
      } else await confirmKey(page, 'f');
      await expect(p.last).toContainText(`${now} · `);
    }
    await expect(done).toBeVisible();
    await wholly(done.getByRole('button'));
    expect(await place(p.photo)).toEqual(photoAt);
    for (let i = 0; i < 20 && !(await p.pass.isVisible()); i++) await page.keyboard.press('[');
    await still();
    await wholly(p.photo);
  });

  test(`${name} 두 사람 확인: 사진과 답 단추, 안내가 함께 보인다`, async ({ page }) => {
    await size(page, screen);
    await startRun(page, '&record=auto-pass-open&review=second-inspection');
    await page.getByRole('button', { name: '확인 시작' }).first().click();
    const p = parts(page);
    await toOrdinaryPhoto(page);
    for (let i = 0; i < 3; i++) {
      const no = await p.heading.innerText();
      await confirmKey(page, 'f');
      await expect(p.last).toContainText(`${no} · `);
    }
    await page.getByRole('link', { name: /^모두비전 오늘로/ }).click();
    await page
      .locator('.queue-row', { hasText: '두 사람 확인' })
      .first()
      .getByRole('button', { name: /맡고 확인 시작/ })
      .click();
    const position = page.getByLabel('두 사람 확인 위치');
    await expect(position).toHaveText('1번째 · 남은 3장');
    const pass = page.locator('.check-dock').getByRole('button', { name: '합격', exact: true });
    const reject = page.locator('.check-dock').getByRole('button', { name: '불합격', exact: true });
    await expect(pass).toBeEnabled();
    await wholly(p.photo);
    await wholly(pass);
    await wholly(reject);
    const [photoAt, passAt, rejectAt] = [
      await place(p.photo),
      await place(pass),
      await place(reject),
    ];
    const still = async () => {
      expect(await place(pass)).toEqual(passAt);
      expect(await place(reject)).toEqual(rejectAt);
      expect(await place(p.photo)).toEqual(photoAt);
    };

    await reject.click();
    await expect(position).toHaveText('2번째 · 남은 2장');
    // 새 사진이 나온 직후의 누름은 받지 않고, 그 안내가 다 보인다
    const early = page.locator('.check-status', { hasText: '사진이 화면에 나온 직후의 누름' });
    await page.evaluate(async () => {
      const until = performance.now() + 3000;
      while (performance.now() < until) {
        if (document.querySelector('.check-status')?.textContent) return;
        if (!document.querySelector('.review[data-confirm-photo]'))
          for (const type of ['keydown', 'keyup'])
            window.dispatchEvent(
              new KeyboardEvent(type, { key: 'p', code: 'KeyP', bubbles: true }),
            );
        await new Promise(requestAnimationFrame);
      }
    });
    await expect(position).toHaveText('2번째 · 남은 2장');
    await wholly(early);
    await wholly(p.last);
    await still();

    // 첫 확인자와 다른 합격: 안내를 보고 한 번 더 누른다
    await expect(pass).toBeEnabled();
    await pass.click();
    await expect(p.armed).toBeVisible();
    await wholly(p.armed);
    await wholly(p.photo);
    await still();
    await expect(pass).toBeEnabled();
    await pass.click();
    await expect(position).toHaveText('3번째 · 남은 1장');
    await expect(pass).toBeEnabled();
    await still();
    await wholly(p.last.getByRole('button'));

    // 모두 마치면 안내와 되돌리기, 돌아가는 단추가 보이고, 답 단추가 있던 자리에는 단추가 없다
    await reject.click();
    await wholly(page.getByRole('button', { name: '오늘 화면 열기' }));
    await wholly(p.last.getByRole('button'));
    for (const [x, y, w, h] of [passAt, rejectAt])
      expect(
        await page.evaluate(
          ([px, py]) => document.elementFromPoint(px!, py!)?.closest('button')?.innerText ?? null,
          [x! + w! / 2, y! + h! / 2],
        ),
      ).toBeNull();
  });

  test(`${name} 영역이 표시된 사진: 영역 확인 단추가 함께 보인다`, async ({ page }) => {
    await size(page, screen);
    // 두 번째 검사에 앞선 검사에서 이어받은 영역이 있다
    await startRun(page, '');
    await page.getByRole('button', { name: '← 검사 목록' }).click();
    await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
    await page.getByRole('button', { name: '검사 시작', exact: true }).click();
    await page.getByRole('heading', { level: 1, name: /^자동 검사 후/ }).waitFor();
    await page.getByRole('radio', { name: /^전체/ }).check({ force: true });
    await page.getByRole('button', { name: /^9번 / }).click();
    await page.locator('.review[data-confirm-photo]').waitFor();
    await page.evaluate(() => window.scrollTo(0, 0));
    const p = parts(page);
    await wholly(p.photo);
    await wholly(p.pass);
    await wholly(p.reject);
    for (const area of [1, 2])
      for (const answer of ['불량 확인', '해제'])
        await wholly(page.getByRole('button', { name: `영역 ${area} ${answer}`, exact: true }));
    // 이 사진의 옆 칸이 가장 붐빈다: 그래도 파일 이름, 자동 판정, 재검 이유는 스크롤하지 않고 읽는다
    const told = page.locator('.review-info > *');
    const lowest = screen[1] - 100 < 500;
    for (let i = 0; i < (lowest ? 2 : 3); i++) await wholly(told.nth(i));
    // 브라우저의 막대가 없는 높이에서도 같다
    await page.setViewportSize({ width: screen[0], height: screen[1] });
    for (let i = 0; i < 3; i++) await wholly(told.nth(i));
    await wholly(p.photo);
    await wholly(p.pass);
    await wholly(page.getByRole('button', { name: '영역 2 해제', exact: true }));
    // 두 번째 누름을 기다리는 안내는 다음 동작까지 남는다: 그동안에도 파일 이름과 자동 판정을 읽는다
    await expect(p.pass).toBeEnabled();
    await p.pass.click();
    await wholly(p.armed);
    for (let i = 0; i < 2; i++) await wholly(told.nth(i));
    // 창을 줄이는 동안 사진이 잠시 창 밖에 걸치면 기다리던 두 번째 누름은 거두어진다: 그러면 다시 누른다
    await size(page, screen);
    await page.waitForTimeout(500);
    await expect(p.pass).toBeEnabled();
    if (!(await p.armed.isVisible())) await p.pass.click();
    await wholly(p.armed);
    for (let i = 0; i < (lowest ? 1 : 2); i++) await wholly(told.nth(i));
    await wholly(p.photo);

    const at = [await place(p.pass), await place(p.reject)];
    // 영역이 없는 사진으로 옮겨도 확정 단추는 같은 자리다
    const no = await p.heading.innerText();
    for (let i = 0; i < 20; i++) {
      await page.keyboard.press(']');
      if ((await p.pass.isVisible()) && (await p.heading.innerText()) !== no) break;
    }
    expect([await place(p.pass), await place(p.reject)]).toEqual(at);
  });

  test(`${name} 이견 정리: 남길 판정과 사유, 두 번째 누름까지 함께 보인다`, async ({ page }) => {
    await size(page, screen);
    await startRun(page, ',decided-elsewhere');
    await page.getByRole('button', { name: '확인 시작' }).click();
    await page.getByLabel('처리 불가 사유').fill('파일을 다시 받습니다.');
    await page.getByRole('button', { name: '불합격으로 마감' }).click();
    await page.keyboard.press('Escape');
    await page
      .locator('table.run-table tbody tr', { hasText: '불합격으로 확정 · 다른 사용자' })
      .getByRole('button')
      .click();
    const record = page.getByRole('button', { name: '다른 의견으로 기록', exact: true });
    await record.click();
    await record.click();
    const settle = page.getByRole('form', { name: '이견 정리' });
    await settle.waitFor();
    await page.evaluate(() => window.scrollTo(0, 0));
    // 결과를 알리는 알림이 사유 칸과 단추를 가리지 않는다 (알림이 떠 있는 동안에도 잰다)
    await wholly(settle.getByLabel('정리 사유'));
    await wholly(settle.getByRole('button', { name: '이견 정리 기록' }));
    await wholly(settle.getByRole('radio', { name: '합격', exact: true }));
    await settle.getByRole('radio', { name: '합격', exact: true }).check();
    await settle.getByLabel('정리 사유').fill('표면 얼룩으로 판단합니다.');
    await wholly(parts(page).photo);
    await expect(settle.getByRole('button', { name: '이견 정리 기록' })).toBeEnabled();
    await settle.getByRole('button', { name: '이견 정리 기록' }).click();
    await wholly(settle.locator('.decide-armed'));
    await wholly(settle.getByRole('button'));
    await wholly(settle.getByLabel('정리 사유'));
  });
}
