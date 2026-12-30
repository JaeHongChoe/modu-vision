import { expect, test, type Locator, type Page } from '@playwright/test';

// 작업 화면 배치 (w1b-layout): 사진 화면·편집기·한 장씩 확인이 넓은 화면을 쓰고, 1366×768에서도 사진과
// 이전·다음 단추가 화면 안에 있다. 사진 크기 조절, 모든 작업 화면의 단축키 목록(?), 포인터 아래 픽셀 값.
// 가짜 어댑터 위에서 돈다.

const SIZES = [
  { width: 1920, height: 1080 },
  { width: 1366, height: 768 },
] as const;

const viewport = (scope: Page | Locator) =>
  scope.getByRole('group', { name: /사진 보기\. 휠로 확대·축소/ });

/** 요소가 창 안에 다 들어오는가 (스크롤하지 않고) */
async function inWindow(page: Page, loc: Locator) {
  const b = (await loc.boundingBox())!;
  const vp = page.viewportSize()!;
  return b.y >= 0 && b.x >= 0 && b.y + b.height <= vp.height + 0.5 && b.x + b.width <= vp.width;
}

/** MV_CAPTURE_DIR가 있으면 저장소 밖에 화면을 남긴다 (검토용) */
async function capture(page: Page, name: string) {
  const dir = process.env.MV_CAPTURE_DIR;
  if (dir) await page.screenshot({ path: `${dir}/fake-${name}.png` });
}

/** 본문이 1,180px로 묶이지 않고 쓸 수 있는 폭(도우미 창을 뺀 나머지)을 다 쓴다. 너비를 돌려준다. */
async function mainFills(page: Page) {
  const [main, room] = await page.evaluate(() => {
    const m = document.querySelector('main')!;
    const shell = m.parentElement!;
    const others = [...shell.children]
      .filter((c) => c !== m)
      .reduce((sum, c) => sum + c.getBoundingClientRect().width, 0);
    return [m.getBoundingClientRect().width, shell.getBoundingClientRect().width - others];
  });
  expect(main).toBeGreaterThanOrEqual(room - 1);
  if (page.viewportSize()!.width === 1920) expect(main).toBeGreaterThan(1400);
  return main;
}

async function noSideScroll(page: Page) {
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth),
  ).toBeLessThanOrEqual(0);
}

for (const size of SIZES) {
  test.describe(`${size.width}×${size.height}`, () => {
    test.use({ viewport: size });

    test('박스 편집기: 사진과 이전·다음 단추, 다음 단계 막대가 스크롤 없이 한 화면에 들어온다', async ({
      page,
    }) => {
      // 도우미 창은 고른 적이 없으면 닫힌 채로 시작한다. 이 검사는 창을 연 좁은 본문을 잰다.
      await page.addInitScript(() => localStorage.setItem('mv-assistant-open', '1'));
      await page.goto('/p/recent-bracket/data?fake=fast');
      if (size.width <= 1366) await page.locator('.assistant-toggle').click();
      const v = viewport(page);
      await expect(v).toBeVisible();
      await expect.poll(() => v.getAttribute('data-zoom')).not.toBeNull();
      const nav = page.locator('.det-main > .navrow:not(.det-add)');
      const prev = nav.getByRole('button', { name: /이전/ });
      const next = nav.getByRole('button', { name: /다음/ });
      for (const el of [v, prev, next]) expect(await inWindow(page, el)).toBe(true);
      // 이동 단추 줄은 사진 위에 있다
      expect((await next.boundingBox())!.y).toBeLessThan((await v.boundingBox())!.y);
      await expect(page.locator('.footbar').getByRole('button')).toBeInViewport({ ratio: 1 });
      const vb = (await v.boundingBox())!;
      await capture(page, `boxes-${size.width}`);
      // 오른쪽 도우미 창(약 390px)을 연 채로 시작했다. 본문은 남은 폭을 다 쓰고,
      // 사진 칸은 본문 폭의 절반 넘게, 높이는 1920에서 예전 상한(620px)보다 크다.
      const main = await mainFills(page);
      expect(vb.width).toBeGreaterThan(main * (size.width === 1920 ? 0.55 : 0.4));
      expect(vb.height).toBeGreaterThan(size.width === 1920 ? 620 : 280);
      await noSideScroll(page);
      // 사진을 넘겨도 칸 크기가 그대로다 (흔들리지 않는다)
      if (size.width <= 1366) await page.locator('.assistant-toggle').click();
      const at = Number((await nav.locator('.nav-pos').innerText()).split('/')[0]);
      await page.keyboard.press(']');
      await expect(nav.locator('.nav-pos')).toHaveText(new RegExp(`^${at + 1} /`));
      const after = (await v.boundingBox())!;
      expect(Math.abs(after.height - vb.height)).toBeLessThanOrEqual(1);
    });

    test('한 장씩 확인: 사진, 확정 단추, 이전·다음 단추가 한 화면에 들어온다', async ({ page }) => {
      await page.goto('/p/sample-detection/operate/inspect?fake=fast&record=dense-moderate');
      await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
      await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
      await page.getByRole('button', { name: '검사 시작', exact: true }).click();
      await expect(page).toHaveURL(/\/operate\/inspect\/[^/]+$/);
      await page.getByRole('radio', { name: /^전체/ }).check({ force: true });
      await page.locator('table.run-table tbody tr').first().getByRole('button').first().click();
      const review = page.getByLabel('한 장씩 확인');
      await expect(review).toBeVisible();
      const v = viewport(review);
      await expect.poll(() => v.getAttribute('data-zoom')).not.toBeNull();
      const nav = review.getByRole('group', { name: '사진 넘기기' });
      for (const el of [
        v,
        nav.getByRole('button', { name: '이전' }),
        nav.getByRole('button', { name: '다음' }),
        review.locator('.decide-buttons .decide-btn').first(),
      ])
        expect(await inWindow(page, el)).toBe(true);
      const vb = (await v.boundingBox())!;
      await capture(page, `review-${size.width}`);
      // 오른쪽 칸이 넘쳐도 파일 이름 줄이 접히지 않는다
      const name = (await review.locator('.review-side .name').boundingBox())!;
      expect(name.height).toBeGreaterThan(10);
      expect(vb.width).toBeGreaterThan((await mainFills(page)) * 0.55);
      expect(vb.height).toBeGreaterThan(size.width === 1920 ? 760 : 420);
      await noSideScroll(page);
      // [ ]도 다른 작업 화면처럼 사진을 넘긴다
      const heading = review.getByRole('heading');
      const first = await heading.innerText();
      const panel = review.locator('.review-side');
      // 스크롤되는 것은 확정 단추 위의 설명이다
      const info = panel.locator('.review-info');
      // 설명이 칸보다 길면 스크롤하고, 짧으면 그대로 다 보인다. 어느 쪽이든 끝줄까지 읽을 수 있다.
      const readToTheEnd = async () => {
        await info.hover();
        await page.mouse.wheel(0, 1050);
        await expect
          .poll(() =>
            info.evaluate((el) => {
              const end = el.lastElementChild!.getBoundingClientRect().bottom;
              return end - el.getBoundingClientRect().bottom;
            }),
          )
          .toBeLessThanOrEqual(1);
      };
      if (size.width === 1366) {
        // 이보다 낮은 창에서는 설명이 칸을 넘친다: 그때에는 정말 스크롤한다
        await page.setViewportSize({ width: 1366, height: 620 });
        await expect
          .poll(() => info.evaluate((el) => el.scrollHeight - el.clientHeight))
          .toBeGreaterThan(1);
        await readToTheEnd();
        expect(await info.evaluate((el) => el.scrollTop)).toBeGreaterThan(0);
        await page.setViewportSize(size);
      }
      await readToTheEnd();
      // 안내를 끝까지 읽어도 확정 단추의 판정 이름과 단축키를 함께 볼 수 있다.
      await expect(panel.locator('.decide-buttons')).toBeInViewport({ ratio: 1 });
      await page.keyboard.press(']');
      await expect(heading).not.toHaveText(first);
      await expect(panel.locator('.name')).toBeInViewport({ ratio: 1 });
      await expect.poll(() => info.evaluate((el) => el.scrollTop)).toBe(0);
      await page.keyboard.press('[');
      await expect(heading).toHaveText(first);
    });

    test('사진 화면: 넓은 폭을 쓰고, 사진 크기를 바꾸면 칸이 커지며 다시 열어도 기억한다', async ({
      page,
    }) => {
      await page.goto('/p/recent-screw/data?fake=fast');
      const thumb = page.locator('.bins .thumb').first();
      await expect(thumb).toBeVisible();
      await mainFills(page);
      const sizes = page.getByRole('radiogroup', { name: '사진 크기' });
      await expect(sizes.getByRole('radio', { name: '보통' })).toHaveAttribute(
        'aria-checked',
        'true',
      );
      const first = (await thumb.boundingBox())!;
      const dock = (await page.locator('.footdock').boundingBox())!;
      expect(first.y + first.height).toBeLessThanOrEqual(dock.y);
      const medium = first.width;
      await sizes.getByRole('radio', { name: '크게' }).click();
      await expect
        .poll(async () => (await thumb.boundingBox())!.width)
        .toBeGreaterThan(medium * 1.3);
      await sizes.getByRole('radio', { name: '크게' }).press('ArrowLeft');
      await expect(sizes.getByRole('radio', { name: '보통' })).toHaveAttribute(
        'aria-checked',
        'true',
      );
      await sizes.getByRole('radio', { name: '작게' }).click();
      await expect.poll(async () => (await thumb.boundingBox())!.width).toBeLessThan(medium);
      await page.reload();
      await expect(
        page.getByRole('radiogroup', { name: '사진 크기' }).getByRole('radio', { name: '작게' }),
      ).toHaveAttribute('aria-checked', 'true');
      await noSideScroll(page);
    });
  });
}

test.describe('단축키 목록 (?)', () => {
  test.use({ viewport: { width: 1366, height: 768 } });

  const sheet = (page: Page) => page.getByRole('dialog', { name: '단축키' });

  test('크게 보기에서 단축키를 열고 바로 닫아도 아래 사진과 키보드 초점을 유지한다', async ({
    page,
  }) => {
    await page.goto('/p/recent-screw/data?fake=fast');
    const cell = page.locator('[id^="bin-"] .thumb-cell').first();
    await cell.hover();
    await cell.getByRole('button', { name: /크게 보기$/ }).click();
    const viewer = page.locator('.lightbox');
    const position = viewer.locator('.lb-pos');
    const first = await position.innerText();
    const focused = viewer.locator(':focus');
    await expect(focused).toHaveCount(1);
    // 창이 화면에 나타나기 전부터 다음 입력은 목록이 받는다.
    for (let i = 0; i < 3; i += 1) {
      await page.keyboard.press('?');
      await page.keyboard.press(']');
      await page.keyboard.press('Escape');
      await expect(sheet(page)).toHaveCount(0);
      await expect(position).toHaveText(first);
      await expect(focused).toHaveCount(1);
    }
    await page.keyboard.press('?');
    await expect(sheet(page)).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(sheet(page)).toHaveCount(0);
    await expect(focused).toHaveCount(1);
    await page.keyboard.press(']');
    await expect(position).not.toHaveText(first);
    await expect(viewer).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(viewer).toHaveCount(0);
  });

  test('사진 화면, 크게 보기, 박스 편집기, 한 장씩 확인에서 ?로 그 화면의 키를 보이고 Esc로 닫는다', async ({
    page,
  }) => {
    await page.goto('/p/recent-screw/data?fake=fast');
    await expect(page.locator('.bins .thumb').first()).toBeVisible();
    await page.keyboard.press('?');
    await expect(sheet(page)).toBeVisible();
    await expect(sheet(page).getByRole('region', { name: '이 화면 · 사진 화면' })).toBeVisible();
    await expect(sheet(page).getByRole('region', { name: '모든 작업 화면' })).toContainText(
      '이전·다음 사진',
    );
    await page.keyboard.press('Escape');
    await expect(sheet(page)).toHaveCount(0);

    // 크게 보기 위에서는 크게 보기의 키 (아래 사진 화면이 아니다). 머리글 단추와 같은 목록이다.
    const cell = page.locator('[id^="bin-"] .thumb-cell').first();
    await cell.hover();
    await cell.getByRole('button', { name: /크게 보기$/ }).click();
    const lightbox = page.getByRole('dialog').first();
    await expect(lightbox).toBeVisible();
    await page.keyboard.press('?');
    await expect(sheet(page).getByRole('region', { name: '이 화면 · 크게 보기' })).toBeVisible();
    await expect(sheet(page).getByRole('region', { name: '사진 보기' })).toContainText('Shift+0');
    await expect(sheet(page)).toContainText('1–9');
    // 목록을 연 동안 누른 키는 아래 크게 보기에서 동작하지 않는다
    const pos = await lightbox.locator('.lb-pos').innerText();
    await page.keyboard.press(']');
    await page.keyboard.press('Escape');
    await expect(sheet(page)).toHaveCount(0);
    await expect(lightbox).toBeVisible();
    await expect(lightbox.locator('.lb-pos')).toHaveText(pos);
    await page.keyboard.press('Escape');

    // 박스 편집기: 편집기 키와 스페이스+끌기 이동. 옆 막대의 단추로도 연다.
    await page.goto('/p/recent-bracket/data?fake=fast');
    await expect(viewport(page)).toBeVisible();
    await page.getByRole('button', { name: '키보드 사용법 보기' }).click();
    await expect(sheet(page).getByRole('region', { name: '이 화면 · 박스 편집기' })).toContainText(
      'Shift+N',
    );
    await expect(sheet(page).getByRole('region', { name: '사진 보기' })).toContainText(
      '스페이스+끌기',
    );
    await page.keyboard.press('?');
    await expect(sheet(page)).toHaveCount(0);

    // 머리글의 단추는 작업 화면에서만 보인다
    await expect(page.locator('.top-tools').getByRole('button', { name: /단축키/ })).toBeVisible();
    await page.goto('/?fake=fast');
    await expect(page.locator('.top-tools').getByRole('button', { name: /단축키/ })).toHaveCount(0);
  });

  test('입력 칸에 ?를 쓰면 목록을 열지 않는다', async ({ page }) => {
    await page.goto('/p/recent-bracket/data?fake=fast');
    await expect(viewport(page)).toBeVisible();
    const jump = page.getByRole('textbox').first();
    await jump.focus();
    await page.keyboard.press('?');
    await expect(sheet(page)).toHaveCount(0);
  });
});

test.describe('포인터 아래 픽셀 값', () => {
  test.use({ viewport: { width: 1366, height: 768 } });

  test('박스 편집기와 크게 보기에서 좌표 옆에 원본 값을 보이고, 밝기·대비를 바꿔도 값은 그대로다', async ({
    page,
  }) => {
    await page.goto('/p/recent-bracket/data?fake=fast');
    const v = viewport(page);
    await expect.poll(() => v.getAttribute('data-zoom')).not.toBeNull();
    const value = page.locator('.zs-toolbar .zs-pixel');
    const coord = page.locator('.zs-toolbar .zs-coord');
    // 밝기·대비 막대를 열면 사진 칸 높이가 바뀌므로, 연 뒤에 자리를 잡는다
    await page.getByRole('button', { name: '밝기·대비' }).click();
    const box = (await v.boundingBox())!;
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await expect(value).toHaveText(/^(R \d+ G \d+ B \d+|값 \d+)$/);
    const before = await value.innerText();
    const where = await coord.innerText();
    await page.getByRole('slider', { name: '밝기' }).fill('200');
    await page.mouse.move(box.x + box.width / 2 + 0.2, box.y + box.height / 2);
    await expect(coord).toHaveText(where);
    await expect(value).toHaveText(before);
    await page.getByRole('button', { name: '원래대로' }).first().click();
    // 사진 밖으로 나가면 값을 지운다
    await page.mouse.move(2, 2);
    await expect(value).toHaveAttribute('data-state', 'off');
  });
});

test.describe('한 장씩 확인의 사진 칸은 일하는 동안 크기가 변하지 않는다', () => {
  test.use({ viewport: { width: 1366, height: 768 } });

  test('검사가 끝나 진행 안내가 사라져도, 포인터를 사진에 올려 픽셀 값이 나타나도 사진 칸이 그대로다', async ({
    page,
  }) => {
    test.setTimeout(90_000);
    // 빠른 가짜 검사는 0.022초마다 네 장씩 처리해 0.2초면 끝난다. 그 간격만 늘려, 검사가 도는 동안 확인 화면을 연다.
    await page.addInitScript(() => {
      const real = window.setInterval.bind(window);
      window.setInterval = ((handler: TimerHandler, ms?: number, ...rest: unknown[]) =>
        real(handler, ms === 22 ? 1500 : ms, ...rest)) as typeof window.setInterval;
    });
    await page.goto('/p/sample-detection/operate/inspect?fake=fast&record=dense-moderate');
    await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
    await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
    await page.getByRole('button', { name: '검사 시작', exact: true }).click();
    await expect(page).toHaveURL(/\/operate\/inspect\/[^/]+$/);
    await page.getByRole('radio', { name: /^전체/ }).check({ force: true });
    await page.locator('table.run-table tbody tr').first().getByRole('button').first().click();
    const review = page.getByLabel('한 장씩 확인');
    const v = viewport(review);
    await expect.poll(() => v.getAttribute('data-zoom')).not.toBeNull();
    // 검사 중: 진행 안내가 머리 줄에 있다. 줄을 바꾸지 않고, 넘치면 줄여 쓰며 전체 문장은 title에 있다.
    const progress = review.locator('.review-progress');
    await expect(progress).toHaveAttribute('title', '36장 검사 중 · 재검이 더 생길 수 있습니다.');
    // 남은 사진의 수가 늘어도 오른쪽 묶음의 너비와 머리 줄은 그대로다.
    await expect(review.locator('.review-remaining')).toHaveText(/^남은 사진 \d+장$/, {
      timeout: 30_000,
    });
    const value = review.locator('.zs-toolbar .zs-pixel');
    await page.mouse.move(2, 2);
    await expect(value).toHaveAttribute('data-state', 'off');
    const head = review.locator('.review-head');
    const running = (await v.boundingBox())!;
    const headRunning = (await head.boundingBox())!.height;
    const decide = review.locator('.decide-buttons .decide-btn').first();
    const decideRunning = (await decide.boundingBox())!.y;
    // 포인터를 사진에 올리면 좌표 옆에 픽셀 값이 나타난다. 도구 막대가 한 줄 늘어 사진이 줄어들면 안 된다.
    await page.mouse.move(running.x + running.width / 2, running.y + running.height / 2);
    await expect(value).toHaveText(/^(R \d+ G \d+ B \d+|값 \d+)$/);
    const hovered = (await v.boundingBox())!;
    expect(Math.abs(hovered.height - running.height)).toBeLessThanOrEqual(1);
    expect(Math.abs(hovered.y - running.y)).toBeLessThanOrEqual(1);
    await page.mouse.move(2, 2);
    await expect(value).toHaveAttribute('data-state', 'off');
    // 검사가 끝나면 진행 안내가 사라진다. 사진과 확정 단추가 그 순간 움직이면 안 된다.
    await expect(progress).toHaveCount(0, { timeout: 60_000 });
    const finished = (await v.boundingBox())!;
    expect(Math.abs(finished.height - running.height)).toBeLessThanOrEqual(1);
    expect(Math.abs(finished.y - running.y)).toBeLessThanOrEqual(1);
    expect(Math.abs((await head.boundingBox())!.height - headRunning)).toBeLessThanOrEqual(1);
    expect(Math.abs((await decide.boundingBox())!.y - decideRunning)).toBeLessThanOrEqual(1);
    expect(finished.height).toBeGreaterThan(420);
  });
});
