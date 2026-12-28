import { expect, test, type Page } from '@playwright/test';
import { confirmKey } from './confirm';

// 되돌리기와 이전 다음에 누르는 키가 사람이 보고 있는 사진에 닿는다 (src/domain/reviewSteps.ts).
// 실제 화면을 걸은 기록(2026-12-24): Z는 앞 사진의 확정을 되돌리면서 화면은 다음 사진에 남아, 이어서 누른 키가 보지 않은
// 사진을 확정했다. '이전'은 확정한 사진이 목록 뒤로 가면 꺼졌고, 목록 위치는 확정할 때마다 2에서 1로 되돌아갔다.
// 가짜 어댑터 위에서 돈다.

const SIZES = [
  { width: 1366, height: 768 },
  { width: 1920, height: 1080 },
];

const number = (page: Page) => page.locator('.review h2 .mono');
const nav = (page: Page) => page.getByRole('group', { name: '사진 넘기기' });
const line = (page: Page) => page.locator('.review-last');
const undoButton = (page: Page) =>
  line(page).getByRole('button', { name: '확정 되돌리기', exact: true });
const READ_ONLY = '방금 판정한 사진입니다. 바꾸려면 확정 되돌리기(Z)를 누르십시오.';

/** 24장을 검사하고, 처리하지 못한 사진을 지나 확정할 수 있는 첫 재검을 연다 (자동 합격 보류라 재검이 여섯 장보다 많다) */
async function openReview(page: Page) {
  await page.goto('/p/recent-screw/operate/inspect?fake=fast');
  const [chooser] = await Promise.all([
    page.waitForEvent('filechooser'),
    page.getByRole('button', { name: '사진 선택', exact: true }).click(),
  ]);
  await chooser.setFiles(
    Array.from({ length: 24 }, (_, i) => ({
      name: `UK_${String(i + 1).padStart(3, '0')}.png`,
      mimeType: 'image/png',
      buffer: Buffer.from('x'.repeat(200)),
    })),
  );
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(
    '검사를 마쳤지만 확인할 사진이 남아 있습니다',
    { timeout: 30_000 },
  );
  await page.getByRole('button', { name: '확인 시작' }).click();
  await expect(number(page)).toBeVisible();
  const reject = page.getByRole('button', { name: '불합격으로 확정', exact: true });
  for (let i = 0; i < 20 && !(await reject.isVisible()); i++) await page.keyboard.press(']');
  await expect(reject).toBeEnabled();
  expect(await remaining(page)).toBeGreaterThanOrEqual(6);
}

const remaining = async (page: Page) =>
  Number(/(\d+)장/.exec(await page.locator('.review-remaining').innerText())?.[1] ?? 0);

/** 열린 사진을 합격으로 확정한다. 한 번 더 물으면 다시 누른다. 확정한 사진 번호를 돌려준다. */
async function pass(page: Page) {
  const no = await number(page).innerText();
  await confirmKey(page, 'p');
  if ((await number(page).innerText()) === no && (await page.locator('.decide-armed').count())) {
    await expect(page.getByRole('button', { name: '합격으로 확정', exact: true })).toBeEnabled();
    await confirmKey(page, 'p');
  }
  await expect(line(page)).toContainText(`${no} · 합격으로 확정`);
  await expect(number(page)).not.toHaveText(no);
  return no;
}

/** 되돌리거나([ ]는 이전·다음) 그 직후 300 ms 동안 확정 키를 눌렀다 떼기를 되풀이한다 (브라우저 왕복 없이 화면 안에서 보낸다) */
async function undoThenHammer(page: Page, undo: 'key' | 'button' | '[' | ']') {
  return page.evaluate(async (how) => {
    const send = (type: 'keydown' | 'keyup', key: string) =>
      (document.activeElement ?? document.body).dispatchEvent(
        new KeyboardEvent(type, {
          key,
          code: `Key${key.toUpperCase()}`,
          bubbles: true,
          cancelable: true,
        }),
      );
    if (how !== 'button') {
      const key = how === 'key' ? 'z' : how;
      send('keydown', key);
      send('keyup', key);
    } else
      [...document.querySelectorAll<HTMLButtonElement>('.review-last button')]
        .find((b) => b.textContent?.includes('되돌리기'))!
        .click();
    const start = performance.now();
    let presses = 0;
    while (performance.now() - start < 300) {
      for (const key of ['p', 'f']) {
        send('keydown', key);
        send('keyup', key);
        presses++;
      }
      await new Promise((r) => setTimeout(r, 15));
    }
    return presses;
  }, undo);
}

/** 목록에서 사람이 확정한 사진 */
async function decidedInList(page: Page) {
  await page.keyboard.press('Escape');
  await page.getByRole('radio', { name: /^전체/ }).check({ force: true });
  const rows = page.locator('table.run-table tbody tr').filter({ hasText: /으로 확정 · / });
  return rows;
}

for (const size of SIZES)
  test.describe(`${size.width}x${size.height}`, () => {
    test.use({ viewport: size });

    for (const how of ['key', 'button'] as const)
      test(`${how === 'key' ? 'Z' : '방금 확정 줄의 단추'}로 되돌리면 그 사진이 열리고, 바로 누른 키는 아무 사진에도 기록되지 않는다`, async ({
        page,
      }) => {
        await openReview(page);
        const left = await remaining(page);
        const a = await pass(page);
        const b = await number(page).innerText();
        expect(b).not.toBe(a);
        await page.locator('.review[data-confirm-photo]').waitFor();
        expect(await undoThenHammer(page, how)).toBeGreaterThan(5);
        // 되돌린 사진이 열려 있고 판정이 없다. 누른 키는 두 사진 어디에도 남지 않았다.
        await expect(number(page)).toHaveText(a);
        await expect(page.getByText(`${a} · 확정을 되돌렸습니다.`, { exact: false })).toBeVisible();
        await expect(line(page)).not.toContainText('확정해 서버에');
        await expect(page.locator('.decide-status')).not.toContainText('확정함');
        await expect(page.locator('.decide-armed')).toHaveCount(0);
        await expect(page.locator('.review-remaining')).toHaveText(`확인 대기 ${left}장`);
        await expect(number(page)).toHaveText(a);
        // 사진을 본 뒤의 합격은 되돌린 사진에 기록된다
        expect(await pass(page)).toBe(a);
        await expect(number(page)).toHaveText(b);
        const rows = await decidedInList(page);
        await expect(rows).toHaveCount(1);
        await expect(rows).toContainText(a);
      });

    test('이전은 방금 판정한 사진을 읽기만 하도록 열고, 다음은 떠나온 사진에서 끝난다', async ({
      page,
    }) => {
      await openReview(page);
      const a = await pass(page);
      const b = await pass(page);
      const c = await number(page).innerText();
      const previous = nav(page).getByRole('button', { name: '이전' });
      const next = nav(page).getByRole('button', { name: '다음' });
      const left = await remaining(page);
      await expect(previous).toBeEnabled();
      await previous.click();
      for (const [open, other] of [
        [b, a],
        [a, b],
      ] as const) {
        await expect(number(page)).toHaveText(open);
        const status = page.locator('.decide-status');
        await expect(status).toContainText('확정함: 합격');
        await expect(status).toContainText(READ_ONLY);
        await expect(status).toBeInViewport({ ratio: 1 });
        await expect(line(page)).toContainText(`${open} · 합격으로 확정`);
        await expect(line(page)).not.toContainText(other);
        await expect(undoButton(page)).toBeInViewport({ ratio: 1 });
        for (const name of ['합격으로 확정', '불합격으로 확정'])
          await expect(page.getByRole('button', { name, exact: true })).toBeDisabled();
        // 충분히 본 뒤에 눌러도 기록하지 않고 사진도 넘기지 않는다
        for (const key of ['p', 'p', 'f']) await confirmKey(page, key);
        await expect(number(page)).toHaveText(open);
        await expect(status).toContainText('확정함: 합격');
        expect(await remaining(page)).toBe(left);
        if (open === b) await page.keyboard.press('[');
      }
      await page.keyboard.press(']');
      await expect(number(page)).toHaveText(b);
      await next.click();
      await expect(number(page)).toHaveText(c);
      await expect(page.locator('.decide-status')).not.toContainText(READ_ONLY);
      // 되짚어 연 사진에서 Z는 마지막 판정이 아니라 보고 있는 사진을 되돌린다
      await page.keyboard.press('[');
      await expect(number(page)).toHaveText(b);
      await page.keyboard.press('[');
      await expect(number(page)).toHaveText(a);
      await undoThenHammer(page, 'key');
      await expect(page.getByText(`${a} · 확정을 되돌렸습니다.`, { exact: false })).toBeVisible();
      await expect(number(page)).toHaveText(a);
      await expect(page.locator('.review-remaining')).toHaveText(`확인 대기 ${left + 1}장`);
      const rows = await decidedInList(page);
      await expect(rows).toHaveCount(1);
      await expect(rows).toContainText(b);
    });

    test('이전이나 다음을 누르자마자 누른 확정 키는 연 사진에도 떠난 사진에도 기록되지 않는다', async ({
      page,
    }) => {
      await openReview(page);
      const a = await pass(page);
      const b = await pass(page);
      const c = await number(page).innerText();
      const left = await remaining(page);
      await page.locator('.review[data-confirm-photo]').waitFor();
      for (const [key, open] of [
        ['[', b],
        ['[', a],
        [']', b],
        [']', c],
      ] as const) {
        await undoThenHammer(page, key);
        await expect(number(page)).toHaveText(open);
        await expect(page.locator('.review-remaining')).toHaveText(`확인 대기 ${left}장`);
      }
      await expect(page.locator('.decide-status')).not.toContainText('확정함');
      await expect(page.locator('.decide-armed')).toHaveCount(0);
      await expect(await decidedInList(page)).toHaveCount(2);
    });

    for (const [how, act] of [
      [
        'Z를 150 ms 간격으로 두 번',
        async (page: Page) => {
          await page.keyboard.press('z');
          await page.waitForTimeout(150);
          await page.keyboard.press('z');
        },
      ],
      [
        '되돌리기 단추를 250 ms 간격으로 두 번 클릭',
        async (page: Page) => {
          // 단추 위의 글이 바뀌어 단추가 옮겨 가므로, 둘째 클릭은 단추가 있는 곳을 다시 짚는다
          for (const clickCount of [1, 2]) {
            await undoButton(page).hover({ force: true });
            await page.mouse.down({ clickCount });
            await page.mouse.up({ clickCount });
            await page.waitForTimeout(250);
          }
        },
      ],
      [
        '되돌리기 단추에서 Enter를 1초 동안',
        async (page: Page) => {
          for (let i = 0; i < 20; i++) {
            await undoButton(page).focus(); // 꺼졌던 단추는 초점을 잃는다: 다시 켜져 초점이 와도 새 누름이 아니다
            await page.keyboard.down('Enter'); // 떼지 않고 다시 부르면 반복 입력이다
            await page.waitForTimeout(50);
          }
          await page.keyboard.up('Enter');
        },
      ],
    ] as const)
      test(`${how} 눌러도 한 장만 되돌리고 그 사진에 머문다`, async ({ page }) => {
        await openReview(page);
        const a = await pass(page);
        const b = await pass(page);
        const c = await pass(page);
        const left = await remaining(page);
        for (const open of [c, b]) {
          await page.keyboard.press('[');
          await expect(number(page)).toHaveText(open);
        }
        await page.locator('.review[data-confirm-photo]').waitFor();
        await act(page);
        await expect(page.getByText(`${b} · 확정을 되돌렸습니다.`, { exact: false })).toBeVisible();
        await expect(page.locator('.review-remaining')).toHaveText(`확인 대기 ${left + 1}장`);
        await page.waitForTimeout(700);
        await expect(number(page)).toHaveText(b);
        await expect(page.locator('.review-remaining')).toHaveText(`확인 대기 ${left + 1}장`);
        // 사진이 보인 뒤에 새로 누르면 그다음 판정을 되돌린다
        await expect(line(page)).toContainText(`${c} · 합격으로 확정`);
        await expect(undoButton(page)).toBeEnabled();
        await page.keyboard.press('z');
        await expect(number(page)).toHaveText(c);
        await expect(page.locator('.review-remaining')).toHaveText(`확인 대기 ${left + 2}장`);
        const rows = await decidedInList(page);
        await expect(rows).toHaveCount(1);
        await expect(rows).toContainText(a);
      });

    test('목록 위치와 이전·다음 단추는 한 번 확정할 때 두 번 바뀌지 않는다', async ({ page }) => {
      await openReview(page);
      await page.evaluate(() => {
        const group = document.querySelector('.review-nav')!;
        const read = () => {
          const [back, on] = [...group.querySelectorAll('button')].map((b) => !b.disabled);
          return `${group.querySelector('[aria-live]')?.textContent}|${back}|${on}`;
        };
        const seen = [read()];
        new MutationObserver(() => {
          const now = read();
          if (now !== seen.at(-1)) seen.push(now);
        }).observe(group, {
          subtree: true,
          childList: true,
          characterData: true,
          attributes: true,
        });
        (window as unknown as { seen: string[] }).seen = seen;
      });
      const seen = () => page.evaluate(() => (window as unknown as { seen: string[] }).seen);
      for (let i = 0; i < 3; i++) {
        const before = (await seen()).length;
        const no = await number(page).innerText();
        await confirmKey(page, 'f');
        await expect(line(page)).toContainText(`${no} · 불합격으로 확정`);
        await expect(number(page)).not.toHaveText(no);
        await page.locator('.review[data-confirm-photo]').waitFor();
        expect((await seen()).length - before, (await seen()).join('  ')).toBeLessThanOrEqual(1);
      }
      const places = (await seen()).map((s) => Number(/^(\d+) \/ \d+/.exec(s)?.[1]));
      expect(places.every((n) => n > 0)).toBe(true);
      expect([...places].sort((x, y) => x - y)).toEqual(places);
      await expect(nav(page)).toContainText('목록 위치');
    });

    test('되돌린 뒤 남은 여덟 장은 되돌린 사진부터 정해진 순서로 열리고 하나씩 기록된다', async ({
      page,
    }) => {
      await page.goto('/p/recent-screw/operate/inspect?fake=fast&record=auto-pass-open');
      await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
      await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
      await page.getByRole('button', { name: '검사 시작', exact: true }).click();
      await expect(page.getByRole('heading', { level: 1 })).toHaveText(
        '검사를 마쳤지만 확인할 사진이 남아 있습니다',
        { timeout: 15_000 },
      );
      await page.getByRole('button', { name: '확인 시작', exact: true }).click();
      await expect(number(page)).toHaveText('No. 13');
      await expect(page.locator('.review-remaining')).toHaveText('확인 대기 8장');
      const reject = page.getByRole('button', { name: '불합격으로 확정', exact: true });
      for (let i = 0; i < 4 && !(await reject.isVisible()); i++) await page.keyboard.press(']');
      expect(await pass(page)).toBe('No. 10');
      await expect(number(page)).toHaveText('No. 20');
      await page.keyboard.press('z');
      const opened: string[] = [];
      for (const [no, word] of [
        ['No. 10', '불합격'],
        ['No. 20', '불합격'],
        ['No. 30', '불합격'],
        ['No. 25', '불합격'],
        ['No. 15', '불합격'],
        ['No. 5', '불합격'],
        ['No. 13', '처리 불가 마감'],
        ['No. 26', '처리 불가 마감'],
      ] as const) {
        await expect(number(page), opened.join(' ')).toHaveText(no);
        opened.push(no);
        if (word === '불합격') {
          await expect(reject).toBeEnabled();
          await confirmKey(page, 'f');
        } else {
          await page.getByLabel('처리 불가 사유').fill('파일이 손상되어 다시 받습니다.');
          await page.getByRole('button', { name: '불합격으로 마감' }).click();
        }
        await expect(line(page)).toContainText(`${no} · ${word}으로 확정해 서버에 기록했습니다.`);
      }
      await expect(page.locator('.review-remaining')).toHaveText('확인 대기 없음');
      await expect(page.locator('.review-done')).toContainText(
        '모델이 불합격으로 본 사진 5장은 사람이 확인하지 않았습니다.',
      );
      await expect(number(page)).toHaveText('No. 26');
    });

    test('두 사람 확인: 되돌린 답의 사진이 열리고, 바로 누른 키는 어느 사진에도 답하지 않는다', async ({
      page,
    }) => {
      await page.goto('/p/recent-screw/operate/inspect?fake=fast&review=second-inspection');
      await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
      await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
      await page.getByRole('button', { name: '검사 시작', exact: true }).click();
      await expect(page.getByRole('heading', { level: 1 })).toHaveText(
        '검사를 마쳤지만 확인할 사진이 남아 있습니다',
        { timeout: 15_000 },
      );
      await page.getByRole('button', { name: '확인 시작' }).first().click();
      const reject = page.getByRole('button', { name: '불합격으로 확정', exact: true });
      for (let i = 0; i < 30 && !(await reject.isVisible()); i++) await page.keyboard.press(']');
      for (let i = 0; i < 3; i++) {
        const no = await number(page).innerText();
        await confirmKey(page, 'f');
        await expect(line(page)).toContainText(`${no} · `);
      }
      await page.getByRole('link', { name: /^모두비전 오늘로/ }).click();
      await page
        .locator('.queue-row', { hasText: '두 사람 확인' })
        .first()
        .getByRole('button', { name: /맡고 확인 시작/ })
        .click();
      const position = page.getByLabel('두 사람 확인 위치');
      const passed = page.getByRole('button', { name: /^합격/ });
      /** 첫 사람의 불합격에 합격으로 답한다: 앞서 불합격이던 사진이라 한 번 더 묻는다 */
      const dispute = async () => {
        const no = await number(page).innerText();
        await confirmKey(page, 'p');
        await expect(page.locator('.decide-armed')).toBeVisible();
        await expect(passed).toBeEnabled();
        await page.keyboard.press('p');
        await expect(line(page)).toContainText(`${no} · 합격으로 기록했습니다`);
        return no;
      };
      await expect(position).toHaveText('1번째 · 남은 3장');
      const a = await dispute();
      await expect(position).toHaveText('2번째 · 남은 2장');
      await expect(number(page)).not.toHaveText(a);
      await page.locator('.review[data-confirm-photo]').waitFor();
      await undoThenHammer(page, 'key');
      await expect(number(page)).toHaveText(a);
      await expect(page.getByText(`${a} · 방금 기록한 판정을 되돌렸습니다.`)).toBeVisible();
      await expect(position).toHaveText('1번째 · 남은 3장');
      await expect(line(page)).toHaveCount(0);
      // 본 뒤에 누른 답은 되돌린 사진에 기록된다
      await confirmKey(page, 'f');
      await expect(line(page)).toContainText(`${a} · 불합격으로 기록했습니다`);
      await confirmKey(page, 'f');
      await expect(position).toHaveText('3번째 · 남은 1장');
      // 남은 확인이 없어 그 사진에 머문 채 되돌려도 처음부터 다시 잰다
      const last = await dispute();
      await expect(page.getByRole('button', { name: '오늘 화면 열기' })).toBeVisible();
      await undoThenHammer(page, 'key');
      await expect(number(page)).toHaveText(last);
      await expect(position).toHaveText('3번째 · 남은 1장');
      await expect(line(page)).toHaveCount(0);
      await expect(page.locator('.decide-armed')).toHaveCount(0);
    });
  });
