import { expect, test, type Locator, type Page } from '@playwright/test';

// 서버 폴더와 복사할 폴더를 화면이 이름 순서로 고르지 않는다. 다른 라인의 폴더를 검사하거나 다른 라인으로 복사하지 않게.

const REQUIRED = '선택한 폴더가 없습니다. 목록에서 폴더를 선택하십시오.';

/** 가짜 서버의 등록 폴더를 바꾼다. 가짜 서버는 번들 안에 있으므로 번들의 목록 하나를 바꿔 보낸다. */
async function register(page: Page, folders: { input: string[]; output: string[] }) {
  let changed = 0;
  await page.route(/\/assets\/.*\.js(\?|$)/, async (route) => {
    const response = await route.fetch();
    const body = (await response.text()).replace(
      /\{input:\[[^\]]*라인 입고[^\]]*\],output:\[[^\]]*\]\}/g,
      () => {
        changed++;
        return JSON.stringify(folders);
      },
    );
    await route.fulfill({ response, body });
  });
  return () => expect(changed, '번들에서 가짜 서버의 폴더 목록을 찾아 바꾼다').toBe(1);
}

const input = (page: Page) => page.getByLabel('서버에 등록된 입력 폴더');
const target = (page: Page) => page.getByLabel('판정별 복사 폴더', { exact: true });
const copy = (page: Page) => page.getByRole('button', { name: '복사', exact: true });

async function openStart(page: Page) {
  await page.goto('/p/recent-screw/operate/inspect?fake=fast');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
}

/** 폴더를 골라 검사하고, 마친 검사의 결과 저장을 연다. */
async function inspect(page: Page, folder: string) {
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await input(page).selectOption(folder);
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await page.getByRole('heading', { level: 1, name: /검사를 마쳤|다시 판정할/ }).waitFor();
  await page.locator('summary', { hasText: '보관 · 보고서 · 결과 저장' }).click();
}

test('폴더 검사: 폴더 두 개 중 아무것도 고르지 않고 시작을 막으며, 고른 폴더를 검사한다', async ({
  page,
}) => {
  await openStart(page);
  const start = page.getByRole('button', { name: '검사 시작', exact: true });
  await expect(input(page).locator('option')).toHaveText([
    '선택하지 않음',
    '2라인 입고',
    '3라인 입고',
  ]);
  await expect(input(page)).toHaveValue('');
  await expect(page.getByText(REQUIRED)).toBeVisible();
  await expect(start).toBeDisabled();
  // 목록이 늦게 채워져도 저절로 고르지 않는다
  await page.waitForTimeout(1_000);
  await expect(input(page)).toHaveValue('');
  await expect(start).toBeDisabled();

  await input(page).selectOption('3라인 입고');
  await expect(page.getByText(REQUIRED)).toHaveCount(0);
  await expect(start).toBeEnabled();
  await start.click();
  await expect(page).toHaveURL(/\/operate\/inspect\/[^/?]+/);
  await expect(page.locator('#main')).toContainText('3라인 입고');
  await expect(page.locator('#main')).not.toContainText('2라인 입고');
});

test('실시간 검사: 폴더 두 개 중 아무것도 고르지 않고 시작을 막는다', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/inspect/watch?fake=fast');
  const start = page.getByRole('button', { name: '실시간 검사 시작', exact: true });
  await expect(input(page)).toHaveValue('');
  // 복사할 폴더는 비워 두어도 되므로 안내는 입력 폴더에만 있다
  await expect(page.getByText(REQUIRED)).toHaveCount(1);
  await expect(page.getByLabel('판정한 사진을 복사할 폴더')).toHaveValue('');
  await expect(start).toBeDisabled();
  await page.waitForTimeout(1_000);
  await expect(input(page)).toHaveValue('');
  await input(page).selectOption('3라인 입고');
  await expect(page.getByText(REQUIRED)).toHaveCount(0);
  await expect(start).toBeEnabled();
  await start.click();
  await expect(
    page.getByRole('heading', { level: 1, name: '실시간으로 검사하는 중입니다' }),
  ).toBeVisible();
  await expect(page.locator('.watch-panel')).toContainText('3라인 입고');
});

test('등록한 폴더가 하나뿐이어도 두 시작 화면에서 고르지 않는다', async ({ page }) => {
  const replaced = await register(page, { input: ['1라인 입고'], output: ['1라인 입고'] });
  await openStart(page);
  replaced();
  await expect(input(page).locator('option')).toHaveText(['선택하지 않음', '1라인 입고']);
  await expect(input(page)).toHaveValue('');
  const start = page.getByRole('button', { name: '검사 시작', exact: true });
  await expect(start).toBeDisabled();
  await input(page).selectOption('1라인 입고');
  await expect(start).toBeEnabled();

  await page.goto('/p/recent-screw/operate/inspect/watch?fake=fast');
  await expect(input(page).locator('option')).toHaveText(['선택하지 않음', '1라인 입고']);
  await expect(input(page)).toHaveValue('');
  const watch = page.getByRole('button', { name: '실시간 검사 시작', exact: true });
  await expect(watch).toBeDisabled();
  await input(page).selectOption('1라인 입고');
  await expect(watch).toBeEnabled();
});

test('판정별 복사: 대상 두 개 중 이 검사의 입력 폴더에 등록한 것을 고르고, 첫 이름을 고르지 않는다', async ({
  page,
}) => {
  const lines = ['1라인 입고', '2라인 입고'];
  const replaced = await register(page, { input: lines, output: lines });
  await page.goto('/p/recent-screw/operate/inspect?fake=fast');
  replaced();
  await inspect(page, '2라인 입고');
  await expect(target(page).locator('option')).toHaveCount(2);
  await expect(target(page)).toHaveValue('2라인 입고');
  await expect(page.getByText(REQUIRED)).toHaveCount(0);
  await copy(page).click();
  await expect(
    page.getByRole('status').filter({ hasText: '판정별 복사를 마쳤습니다' }),
  ).toContainText('2라인 입고 · 판정별 복사 폴더');
});

test('판정별 복사: 다른 라인의 대상만 있으면 고르지 않고 막으며, 다른 검사로 옮기면 고른 대상을 이어 쓰지 않는다', async ({
  page,
}) => {
  const replaced = await register(page, {
    input: ['1라인 입고', '2라인 입고', '3라인 입고'],
    output: ['1라인 입고', '2라인 입고'],
  });
  await page.goto('/p/recent-screw/operate/inspect?fake=fast');
  replaced();
  await inspect(page, '3라인 입고');
  await expect(target(page).locator('option')).toHaveCount(3);
  await expect(target(page)).toHaveValue('');
  await expect(page.getByText(REQUIRED)).toBeVisible();
  await expect(copy(page)).toBeDisabled();
  await page.waitForTimeout(1_000);
  await expect(target(page)).toHaveValue('');
  const third = new URL(page.url());

  // 두 번째 검사는 자기 입력 폴더의 대상을 고른다. 여기서 1라인으로 바꾼 선택은 이 검사에만 쓴다.
  await page.getByRole('button', { name: '← 검사 목록' }).click();
  await inspect(page, '2라인 입고');
  await expect(target(page)).toHaveValue('2라인 입고');
  await target(page).selectOption('1라인 입고');
  await expect(target(page)).toHaveValue('1라인 입고');
  // 화면을 새로 만들지 않고 주소만 바뀌는 이동
  await page.evaluate((to) => {
    history.pushState(null, '', to);
    dispatchEvent(new PopStateEvent('popstate', { state: null }));
  }, third.pathname + third.search);
  await expect(page.locator('#main')).toContainText("서버 폴더 '3라인 입고'");
  await expect(target(page)).toHaveValue('');
  if (!(await target(page).isVisible()))
    await page.locator('summary', { hasText: '보관 · 보고서 · 결과 저장' }).click();
  await expect(copy(page)).toBeDisabled();

  await target(page).selectOption('2라인 입고');
  await expect(page.getByText(REQUIRED)).toHaveCount(0);
  await copy(page).click();
  await expect(
    page.getByRole('status').filter({ hasText: '판정별 복사를 마쳤습니다' }),
  ).toContainText('2라인 입고 · 판정별 복사 폴더');
});

const STATES = [
  '가져온 학습 사진',
  '대량 입고',
  '느린 드라이브',
  '연결이 끊긴 드라이브',
  '응답 없는 드라이브',
  '1라인 입고',
];
const TOO_MANY =
  '이 폴더에는 사진이 5,000장보다 많아 한 번에 검사할 수 없습니다. 사진을 5,000장 이하의 폴더로 나누어 등록한 뒤 다시 선택하십시오.';
const UNREADABLE = /이 폴더를 열 수 없어 검사를 시작할 수 없습니다/;

/** 고른 폴더 아래의 경로, 그리고 시작 막대에 있는 사진 수나 시작할 수 없는 까닭 */
const path = (page: Page) => page.locator('.folder-path-line');
const answer = (page: Page) => page.locator('.start-bar .folder-answer');

test('폴더 검사: 고른 폴더의 경로와 사진 수를 시작 전에 말하고, 열 수 없는 폴더는 시작을 막는다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const replaced = await register(page, { input: STATES, output: [] });
  await openStart(page);
  replaced();
  const start = page.getByRole('button', { name: '검사 시작', exact: true });
  await expect(answer(page)).toHaveCount(0);
  // 학습 사진을 가져온 폴더는 그렇게 표시하고 맨 뒤에 둔다
  await expect(input(page).locator('option')).toHaveText([
    '선택하지 않음',
    ...STATES.slice(1),
    '가져온 학습 사진 (학습 사진을 가져온 폴더)',
  ]);

  await input(page).selectOption('1라인 입고');
  await expect(path(page)).toContainText('서버 경로 /data/lines/1라인 입고');
  await expect(answer(page)).toContainText('이 폴더에 사진 12장이 있습니다.');
  await expect(start).toBeEnabled();
  await expect(answer(page)).toBeInViewport({ ratio: 1 });

  // 새 폴더를 묻는 동안 앞 폴더의 수가 남지 않는다
  const seen = page.evaluate(
    () =>
      new Promise<string[]>((resolve) => {
        const texts: string[] = [];
        const box = document.querySelector('.folder-answer') as HTMLElement;
        new MutationObserver(() => {
          texts.push(box.innerText);
          if (box.innerText.includes('많아')) resolve(texts);
        }).observe(box, { childList: true, subtree: true, characterData: true });
      }),
  );
  await input(page).selectOption('대량 입고');
  await expect(answer(page)).toContainText(TOO_MANY);
  await expect(start).toBeDisabled();
  await expect(start).toBeInViewport({ ratio: 1 });
  const texts = await seen;
  expect(texts[0]).toContain('폴더의 사진 수를 확인하고 있습니다.');
  expect(texts.filter((text) => text.includes('12장'))).toEqual([]);

  await input(page).selectOption('느린 드라이브');
  await expect(answer(page)).toContainText('이 폴더의 사진 수를 확인하지 못했습니다.');
  await expect(answer(page)).not.toContainText(/\d장/);
  await expect(start).toBeEnabled();
  await expect(start).toBeInViewport({ ratio: 1 });

  await input(page).selectOption('연결이 끊긴 드라이브');
  await expect(answer(page)).toContainText(UNREADABLE);
  await expect(answer(page)).not.toContainText(/\d장/);
  await expect(start).toBeDisabled();
  await expect(start).toBeInViewport({ ratio: 1 });
  await page.getByRole('button', { name: '폴더 다시 확인' }).click();
  await expect(answer(page)).toContainText(UNREADABLE);
  await expect(start).toBeDisabled();

  await input(page).selectOption('응답 없는 드라이브');
  await expect(answer(page)).toContainText('이 폴더가 응답하지 않아 검사를 시작할 수 없습니다.');
  await expect(start).toBeDisabled();
  await expect(start).toBeInViewport({ ratio: 1 });

  // 학습 사진의 폴더도 고를 수 있다
  await input(page).selectOption('가져온 학습 사진');
  await expect(answer(page)).toContainText('사진 240장');
  await expect(start).toBeEnabled();
  await expect(start).toBeInViewport({ ratio: 1 });
  // 긴 경로는 한 줄에 줄여 보이지만, 누르면 전체 경로를 선택한다
  const shownPath = path(page).locator('bdi');
  const whole = (await shownPath.getAttribute('title'))!;
  expect(whole.length).toBeGreaterThanOrEqual(100);
  const shown = (await shownPath.boundingBox())!;
  const field = (await input(page).boundingBox())!;
  expect(shown.height).toBeLessThan(26);
  expect(shown.x + shown.width).toBeLessThanOrEqual(field.x + field.width + 1);
  expect(
    await shownPath.locator('span').evaluate((head) => head.scrollWidth > head.clientWidth),
    '가운데를 줄인다',
  ).toBe(true);
  await shownPath.click();
  expect(await page.evaluate(() => getSelection()!.toString())).toBe(whole);
  await start.click();
  await expect(page.locator('#main')).toContainText("서버 폴더 '가져온 학습 사진'");
});

test('실시간 검사: 이미 있는 사진도 검사한다고 시작 전에 말하고, 열 수 없는 폴더는 시작을 막는다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const replaced = await register(page, { input: [...STATES, '빈 폴더'], output: [] });
  await page.goto('/p/recent-screw/operate/inspect/watch?fake=fast');
  replaced();
  const start = page.getByRole('button', { name: '실시간 검사 시작', exact: true });
  await input(page).selectOption('1라인 입고');
  await expect(answer(page)).toContainText(
    '이 폴더에 이미 사진 12장이 있습니다. 시작하면 이 사진들도 검사합니다.',
  );
  await expect(answer(page)).toBeInViewport({ ratio: 1 });
  await expect(start).toBeEnabled();
  await input(page).selectOption('대량 입고');
  // 실시간 검사는 장수를 제한하지 않는다
  await expect(answer(page)).toContainText(
    '이미 사진 5,000장 이상이 있습니다. 시작하면 이 사진들도 검사합니다.',
  );
  await expect(start).toBeEnabled();
  await input(page).selectOption('빈 폴더');
  await expect(answer(page)).toContainText('이 폴더에 아직 사진이 없습니다.');
  await input(page).selectOption('연결이 끊긴 드라이브');
  await expect(answer(page)).toContainText(UNREADABLE);
  await expect(start).toBeDisabled();
  await input(page).selectOption('1라인 입고');
  await expect(start).toBeEnabled();
  // 완료 표시 방식은 완료 표시가 있는 사진만 검사한다
  await page.locator('input[name="arrival"][value="marker"]').check({ force: true });
  await expect(answer(page)).toContainText('이 가운데 완료 표시가 있는 사진도 검사합니다.');
});

/** 요소의 네 모서리와 가운데에 보이는 것이 그 요소다: 창 안에 있고 다른 것에 가리지 않는다. */
const uncovered = (el: Locator) =>
  el.evaluate((node) => {
    const r = node.getBoundingClientRect();
    const [x, y] = [r.left + r.width / 2, r.top + r.height / 2];
    return [
      [r.left + 6, r.top + 4],
      [r.right - 6, r.top + 4],
      [r.left + 6, r.bottom - 4],
      [r.right - 6, r.bottom - 4],
      [x, y],
    ].every(([px, py]) => {
      const top = document.elementFromPoint(px!, py!);
      return top !== null && (node.contains(top) || top.contains(node));
    });
  });

const LONG = '2공장 3층 외관 검사 라인 오후 교대 카메라 7 입고';

for (const { width, height, panel } of [
  { width: 1366, height: 768, panel: true },
  { width: 1366, height: 650, panel: true },
  { width: 1366, height: 650, panel: false },
  { width: 1280, height: 720, panel: false },
])
  test(`시작 막대: ${width}x${height}, 도우미 ${panel ? '열림' : '닫힘'}에서 시작 단추와 시작할 수 없는 까닭이 가리지 않는다`, async ({
    page,
  }) => {
    expect(LONG).toHaveLength(30);
    await page.setViewportSize({ width, height });
    const replaced = await register(page, {
      input: ['1라인 입고', '대량 입고', LONG, '연결이 끊긴 드라이브', '응답 없는 드라이브'],
      output: [],
    });
    for (const live of [false, true]) {
      if (live) await page.goto('/p/recent-screw/operate/inspect/watch?fake=fast');
      else await openStart(page);
      const fold = page.getByRole('banner').getByRole('button', { name: '도우미 접기' });
      await expect(input(page)).toBeVisible();
      if (panel) await expect(fold).toBeVisible();
      else if (await fold.isVisible()) await fold.click();
      if (!live) replaced();
      await page.evaluate(() => scrollTo(0, 0));
      const start = page.getByRole('button', {
        name: live ? '실시간 검사 시작' : '검사 시작',
        exact: true,
      });
      await expect(start).toBeInViewport({ ratio: 1 });
      for (const [name, says, refused] of [
        ['1라인 입고', '사진 12장이 있습니다.', false],
        ['대량 입고', live ? '사진 5,000장 이상이 있습니다.' : TOO_MANY, !live],
        [LONG, live ? '사진 5,000장 이상이 있습니다.' : TOO_MANY, !live],
        ['연결이 끊긴 드라이브', UNREADABLE, true],
        ['응답 없는 드라이브', '이 폴더가 응답하지 않아 검사를 시작할 수 없습니다.', true],
      ] as const) {
        await input(page).selectOption(name);
        await expect(answer(page)).toContainText(says);
        await page.evaluate(() => scrollTo(0, 0));
        await expect(start).toBeEnabled({ enabled: !refused });
        // 긴 경로가 카드를 도우미 아래까지 넓히지 않는다
        const [line, field] = [await path(page).boundingBox(), await input(page).boundingBox()];
        expect(line!.x + line!.width).toBeLessThanOrEqual(field!.x + field!.width + 1);
        const recheck = page.getByRole('button', { name: '폴더 다시 확인' });
        const must = [start, input(page), answer(page).locator('p')];
        if (refused) must.push(recheck);
        else await expect(recheck).toHaveCount(0);
        for (const el of must) {
          await expect(el, `${live ? '실시간' : '폴더'} 검사, ${name}`).toBeInViewport({
            ratio: 1,
          });
          expect(await uncovered(el), `${live ? '실시간' : '폴더'} 검사, ${name}: 가림`).toBe(true);
        }
      }
    }
  });

test('경로는 관리자에게만 보인다', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/inspect?fake=fast&role=manager');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await input(page).selectOption('2라인 입고');
  await expect(answer(page)).toContainText('사진 12장이 있습니다.');
  await expect(path(page)).toHaveCount(0);
});
