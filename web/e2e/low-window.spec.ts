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
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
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
    await page.getByRole('button', { name: '검사 목록', exact: true }).click();
    await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
    await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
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
    // 마감한 사진의 이견이어서 마감 칸도 함께 있다. 브라우저의 막대가 없는 높이에서도 두 칸이 다 보인다
    await page.setViewportSize({ width: screen[0], height: screen[1] });
    await wholly(settle.getByRole('button', { name: '이견 정리 기록' }));
    await wholly(settle.getByRole('radio', { name: '합격', exact: true }));
    await wholly(page.getByRole('button', { name: '불합격으로 마감' }));
    await wholly(parts(page).photo);
    await size(page, screen);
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

for (const [width, height] of [
  [911, 412],
  [1366, 668],
] as const)
  test(`${width}×${height} 마감과 이견 정리가 함께 있는 사진: 누름을 받지 않았다는 안내가 나와도 정리 단추가 사진과 함께 보인다`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height });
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
    // 두 번째 누름은 이 사진이 0.4초 보인 뒤에 받는다
    await expect(record).toBeEnabled();
    await record.hover();
    const box = (await record.boundingBox())!;
    const [x, y] = [box.x + box.width / 2, box.y + box.height / 2];
    await page.mouse.click(x, y);
    const settle = page.getByRole('form', { name: '이견 정리' });
    await settle.getByLabel('정리 사유').fill('표면 얼룩으로 판단합니다.');
    await settle.getByRole('radio', { name: '불합격', exact: true }).focus();
    await page.keyboard.press('Space');
    await page.evaluate(() => window.scrollTo(0, 0));
    const submit = settle.getByRole('button', { name: '이견 정리 기록' });
    await expect(submit).toBeEnabled();
    const before = (await settle.boundingBox())!.height;
    // 기록한 자리에 정리 단추를 잠시 놓고 눌러 안내를 띄운 뒤, 단추를 제자리로 돌려놓는다
    const moved = await page.addStyleTag({
      content: `.settle-form button[type=submit] { position: fixed; z-index: 99; left: ${x - 40}px; top: ${y - 16}px }`,
    });
    await page.mouse.click(x, y);
    await expect(page.locator('.place-note')).toBeVisible();
    await moved.evaluate((node) => (node as Element).remove());
    await expect(submit).toBeInViewport({ ratio: 0.95 });
    await wholly(settle.getByLabel('정리 사유'));
    await wholly(parts(page).photo);
    expect(await settle.evaluate((node) => node.scrollTop)).toBe(0);
    expect((await settle.boundingBox())!.height).toBeGreaterThan(before - 5);
  });

/**
 * 같은 자리를 다시 눌러 다른 판정이 되지 않는다(S166). 보통 사진에서 '합격으로 확정'이 놓이는 자리에는, 옆 칸이 어떤
 * 상태이든 합격을 주는 단추 말고는 아무 단추도 겹치지 않는다. 기록하거나 되돌리는 단추를 하나하나 적지 않고 옆 칸과
 * 마침 안내의 모든 단추를 모으므로, 나중에 생긴 단추도 함께 본다. 화면은 브라우저의 막대가 있을 때와 없을 때,
 * 그 밖에 흔한 두 크기, 낮은 창의 경계 바로 위, 위아래로 쌓은 배치에서 잰다.
 */
const WINDOWS = [
  ...SCREENS.flatMap(([w, h]) => [[w, h] as const, [w, h - 100] as const]),
  [1440, 900],
  [1600, 900],
  [1366, 801],
  [1000, 900],
  [820, 1180],
] as const;

interface Spot {
  name: string;
  kind: 'pass' | 'choice' | 'other';
  box: [number, number, number, number];
}
type Spots = Record<string, Spot[]>;

/** 창의 크기마다 옆 칸과 마침 안내의 단추가 보이는 자리 (문서 기준: 왼쪽, 위, 오른쪽, 아래) */
async function spots(page: Page): Promise<Spots> {
  const before = page.viewportSize()!;
  const out: Spots = {};
  for (const [width, height] of WINDOWS) {
    await page.setViewportSize({ width, height });
    out[`${width}×${height}`] = await page.evaluate(async () => {
      // 창에 맞춘 높이가 자리 잡을 때까지
      for (let same = 0, last = ''; same < 6;) {
        await new Promise(requestAnimationFrame);
        const now = [
          ...document.querySelectorAll('.review-image, .review-side, .review-side button'),
        ]
          .map((n) => JSON.stringify(n.getBoundingClientRect()))
          .join();
        same = now === last ? same + 1 : 0;
        last = now;
      }
      const found = document.querySelectorAll<HTMLButtonElement>(
        '.review-side button, .review-done button',
      );
      return [...found].flatMap((button) => {
        const b = button.getBoundingClientRect();
        let [left, top, right, bottom] = [b.left, b.top, b.right, b.bottom];
        // 스크롤 칸 밖으로 잘린 부분은 누를 수 없다
        for (let p = button.parentElement; p && p !== document.body; p = p.parentElement) {
          if (getComputedStyle(p).overflowY === 'visible') continue;
          const c = p.getBoundingClientRect();
          left = Math.max(left, c.left);
          top = Math.max(top, c.top);
          right = Math.min(right, c.right);
          bottom = Math.min(bottom, c.bottom);
        }
        if (right - left < 1 || bottom - top < 1) return [];
        const settle = button.closest('.settle-form');
        const pass =
          button.matches('.decide-btn.pass') ||
          (button.type === 'submit' &&
            !!settle?.querySelector<HTMLInputElement>('input[value="OK"]')?.checked);
        return [
          {
            name: (button.getAttribute('aria-label') ?? button.innerText).replace(/\s+/g, ' '),
            kind: pass
              ? ('pass' as const)
              : button.matches('.kind')
                ? ('choice' as const)
                : 'other',
            box: [left, top + scrollY, right, bottom + scrollY].map(
              (n) => Math.round(n * 10) / 10,
            ) as [number, number, number, number],
          },
        ];
      });
    });
  }
  await page.setViewportSize(before);
  return out;
}

/** 목록을 처음까지, 그다음 끝까지 넘기며 찾는다 (확정하면 목록에서의 자리가 바뀔 수 있다) */
async function seek(page: Page, found: () => Promise<boolean>) {
  for (const key of ['[', ']'])
    for (let i = 0; i < 40 && !(await found()); i++) await page.keyboard.press(key);
  expect(await found()).toBe(true);
}

/** state에서 passes의 합격 자리와 겹친 단추. 하나도 없어야 한다. */
function onPass(state: string, now: Spots, passes: Spots): string[] {
  return Object.entries(now).flatMap(([size, list]) => {
    const pass = passes[size]!.find((s) => s.kind === 'pass');
    if (!pass) return [`${size} ${state}: 보통 사진에 합격 단추가 없다`];
    const [l, t, r, b] = pass.box;
    return list
      .filter((s) => s.kind === 'other')
      .filter(
        ({ box }) =>
          Math.min(r, box[2]) - Math.max(l, box[0]) > 1 &&
          Math.min(b, box[3]) - Math.max(t, box[1]) > 1,
      )
      .map((s) => `${size} ${state}: ${s.name} ${s.box.join(',')} / 합격 ${pass.box.join(',')}`);
  });
}

const names = (now: Spots) => Object.values(now).map((list) => list.map((s) => s.name).join('|'));

test('합격의 자리: 마감 칸, 되돌리기, 마침 안내의 단추가 겹치지 않는다', async ({ page }) => {
  test.setTimeout(120_000);
  await page.setViewportSize({ width: 1920, height: 1080 });
  await startRun(page, '&record=auto-pass-open');
  await page.getByRole('button', { name: '확인 시작' }).first().click();
  const p = parts(page);
  const reason = page.getByLabel('처리 불가 사유');
  const undo = page.getByRole('button', { name: /^확정 되돌리기/ });
  await reason.waitFor();
  const failed = await p.heading.innerText();
  const closure = await spots(page);
  for (const list of names(closure)) expect(list).toContain('불합격으로 마감');

  await toOrdinaryPhoto(page);
  const ordinary = await spots(page);
  const found = onPass('마감 칸', closure, ordinary);

  const back = (no: string) => seek(page, async () => (await p.heading.innerText()) === no);
  // 아직 확정하지 않은 보통 사진
  const pending = () =>
    seek(page, async () => (await p.pass.isVisible()) && (await undo.count()) === 0);
  await back(failed);
  await reason.fill('파일 손상');
  await page.getByRole('button', { name: '불합격으로 마감' }).click();
  await expect(p.last).toContainText(`${failed} · `);
  // 마감한 직후의 보통 사진: 방금 확정 줄의 되돌리기가 있다
  await seek(page, () => p.pass.isVisible());
  found.push(...onPass('방금 확정 줄', await spots(page), ordinary));

  // 마감한 사진을 다시 열면 판정 단추가 없다: 방금 확정 줄이 있을 때와 닫은 뒤
  await back(failed);
  await undo.waitFor();
  found.push(...onPass('마감한 사진', await spots(page), ordinary));
  // 이 창에서 마감한 사진에서는 줄이 그 사진을 말하므로 '닫기'가 없다: 목록에서 다시 연다
  await page.keyboard.press('Escape');
  await page.getByRole('radio', { name: /^전체/ }).check({ force: true });
  await page
    .locator(`[data-inspection-row="${failed.replace(/[^0-9]/g, '')}"]`)
    .getByRole('button')
    .first()
    .click();
  await undo.waitFor();
  const closed = await spots(page);
  for (const list of names(closed)) expect(list).toContain('확정 되돌리기');
  found.push(...onPass('마감한 사진, 방금 확정 줄 없음', closed, ordinary));

  // 불합격으로 확정한 사진을 다시 연다
  await pending();
  const rejected = await p.heading.innerText();
  await confirmKey(page, 'f');
  await expect(p.last).toContainText(`${rejected} · `);
  await p.last.getByRole('button', { name: '닫기' }).click();
  await back(rejected);
  await undo.waitFor();
  found.push(...onPass('확정한 사진', await spots(page), ordinary));

  // 마침 안내
  const done = page.locator('.review-done');
  await pending();
  for (let i = 0; i < 40 && !(await done.isVisible()); i++) {
    const now = await p.heading.innerText();
    await page.locator('.review[data-confirm-photo]').waitFor();
    if (await reason.isVisible()) {
      await reason.fill('파일 손상');
      await page.getByRole('button', { name: '불합격으로 마감' }).click();
    } else await confirmKey(page, 'f');
    await expect(p.last).toContainText(`${now} · `);
  }
  await expect(done).toBeVisible();
  found.push(...onPass('마침 안내', await spots(page), ordinary));
  expect(found).toEqual([]);
});

test('합격의 자리: 표시된 영역과 이견 정리의 단추가 겹치지 않는다', async ({ page }) => {
  test.setTimeout(120_000);
  await page.setViewportSize({ width: 1920, height: 1080 });
  await startRun(page, ',decided-elsewhere');
  await page.getByRole('button', { name: '확인 시작' }).first().click();
  await page.getByLabel('처리 불가 사유').fill('파일을 다시 받습니다.');
  await page.getByRole('button', { name: '불합격으로 마감' }).click();
  await toOrdinaryPhoto(page);
  const ordinary = await spots(page);
  await page.keyboard.press('Escape');

  // 다른 사람이 확정한 사진에 다른 의견을 기록하면 정리할 이견이 된다
  await page
    .locator('table.run-table tbody tr', { hasText: '불합격으로 확정 · 다른 사용자' })
    .getByRole('button')
    .click();
  const record = page.getByRole('button', { name: '다른 의견으로 기록', exact: true });
  await record.waitFor();
  const found = onPass('다른 사람이 확정한 사진', await spots(page), ordinary);
  await record.click();
  found.push(...onPass('다른 의견의 두 번째 누름', await spots(page), ordinary));
  await record.click();
  const settle = page.getByRole('form', { name: '이견 정리' });
  await settle.getByLabel('정리 사유').fill('표면 얼룩으로 판단합니다.');
  for (const choice of ['불합격', '합격']) {
    await settle.getByRole('radio', { name: choice, exact: true }).check();
    const now = await spots(page);
    for (const list of names(now)) expect(list).toContain('이견 정리 기록');
    found.push(...onPass(`이견 정리, ${choice}`, now, ordinary));
  }
  await settle.getByRole('radio', { name: '불합격', exact: true }).check();
  await settle.getByRole('button', { name: '이견 정리 기록' }).click();
  await settle.waitFor({ state: 'detached' });
  found.push(...onPass('이견을 정리한 뒤', await spots(page), ordinary));

  // 두 번째 검사의 표시된 영역
  await page.setViewportSize({ width: 1920, height: 1080 });
  await startRun(page, '');
  await page.getByRole('button', { name: '검사 목록', exact: true }).click();
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await page.getByRole('heading', { level: 1, name: /^자동 검사 후/ }).waitFor();
  await page.getByRole('radio', { name: /^전체/ }).check({ force: true });
  await page.getByRole('button', { name: /^9번 / }).click();
  const areas = page.getByRole('button', { name: '영역 2 해제', exact: true });
  await areas.waitFor();
  const marked = await spots(page);
  for (const list of names(marked)) expect(list).toContain('영역 2 해제');
  // 같은 검사의 사진이므로 이 사진의 합격 자리와, 영역이 없는 앞 검사의 합격 자리에 함께 견준다
  found.push(...onPass('표시된 영역', marked, marked), ...onPass('표시된 영역', marked, ordinary));
  expect(found).toEqual([]);
});

test('합격의 자리: 종류를 고르는 검사에서 종류가 넷이든 열둘이든 다른 단추가 겹치지 않는다', async ({
  page,
}) => {
  test.setTimeout(120_000);
  await page.setViewportSize({ width: 1920, height: 1080 });
  await startRun(page, '&record=auto-pass-open');
  await page.getByRole('button', { name: '확인 시작' }).first().click();
  await toOrdinaryPhoto(page);
  const ordinary = await spots(page);

  // 방금 확정 줄의 되돌리기까지 함께 있는, 단추가 가장 많은 때를 잰다
  await confirmKey(page, 'f');
  await page.getByRole('button', { name: /^확정 되돌리기/ }).waitFor();
  await toOrdinaryPhoto(page);
  const found: string[] = [];
  for (const count of [4, 12]) {
    // 종류를 고르는 검사의 단추 묶음과 같은 모양으로 바꾸어 자리만 잰다 (예시 자료에는 그런 검사가 없다)
    await page.locator('.decide-buttons').evaluate((group, n) => {
      const [first] = group.querySelectorAll('button');
      while (group.children.length < n) group.append(first!.cloneNode(true));
      [...group.querySelectorAll('button')].forEach((button, i) => {
        button.className = 'btn decide-btn kind';
        button.setAttribute('aria-label', `종류 확정 · 불량 종류 ${i + 1}`);
        button.querySelector('span')!.textContent = `분류 · 불량 종류 ${i + 1}`;
      });
    }, count);
    const now = await spots(page);
    for (const list of names(now)) expect(list).toContain('불량 종류 4');
    found.push(...onPass(`종류 ${count}`, now, ordinary));
  }
  expect(found).toEqual([]);
});
