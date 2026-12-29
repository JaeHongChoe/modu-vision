import { expect, test } from '@playwright/test';
import { build } from 'vite';

/** 승인 카드 하나만 있는 화면의 코드 (guard-approval.tsx) */
async function approvalScreen() {
  const bundle = await build({
    configFile: false,
    logLevel: 'error',
    define: { 'process.env.NODE_ENV': '"production"' },
    build: {
      write: false,
      lib: { entry: 'e2e/guard-approval.tsx', name: 'Approval', formats: ['iife'] },
    },
  });
  const result = Array.isArray(bundle) ? bundle[0] : bundle;
  if (!result || !('output' in result)) throw Error('승인 화면을 준비하지 못했습니다.');
  const script = result.output.find((chunk) => chunk.type === 'chunk');
  if (!script) throw Error('승인 화면 코드가 없습니다.');
  return script.code;
}

test('도우미가 합격을 불합격으로 바꿀 때에도 사진을 400 ms 확인한다', async ({ page }) => {
  const code = await approvalScreen();
  await page.route('**/guard-test', (route) =>
    route.fulfill({ contentType: 'text/html', body: '<div id="root"></div>' }),
  );
  await page.route('**/photos/2/image?*', (route) =>
    route.fulfill({
      contentType: 'image/svg+xml',
      body: '<svg xmlns="http://www.w3.org/2000/svg" width="80" height="80"><circle r="30"/></svg>',
    }),
  );
  await page.goto('/guard-test');
  await page.addScriptTag({ content: code });
  await expect(page.getByText(/합격 → 불합격/)).toBeVisible();
  await expect(page.locator('.tl-decision-picture img')).toBeVisible();
  await page.getByRole('checkbox').check();
  await page.getByRole('button', { name: '승인하고 실행' }).click();
  const elapsed = await page.evaluate(() => {
    const img = document.querySelector<HTMLImageElement>('.tl-decision-picture img')!;
    const start = performance.getEntriesByName(img.src)[0]!.startTime;
    return Number(document.body.dataset.approved) - start;
  });
  // 요청 시작부터 재므로 실제 표시 시간의 상한입니다.
  expect(Number.isFinite(elapsed)).toBe(true);
  test.info().annotations.push({ type: 'elapsed', description: String(elapsed) });
  expect(elapsed).toBeGreaterThanOrEqual(400);
  expect(await page.evaluate(() => Number(document.body.dataset.visible))).toBeGreaterThanOrEqual(
    400,
  );
});

test('사진이 없는 승인 카드도 나온 뒤 400 ms 동안의 누름은 받지 않고 그 까닭을 말한다', async ({
  page,
}) => {
  const code = await approvalScreen();
  await page.route('**/guard-test', (route) =>
    route.fulfill({ contentType: 'text/html', body: '<div id="root"></div>' }),
  );
  await page.goto('/guard-test#plain');
  // 승인 단추가 생긴 바로 그 순간에 누른다.
  await page.evaluate(() => {
    const watch = new MutationObserver(() => {
      const button = [...document.querySelectorAll('button')].find(
        (item) => item.textContent === '승인하고 실행',
      );
      if (!button) return;
      watch.disconnect();
      document.body.dataset.shown = String(performance.now());
      button.click();
    });
    watch.observe(document.getElementById('root')!, { childList: true, subtree: true });
  });
  await page.addScriptTag({ content: code });
  await expect(
    page.getByText('승인 요청이 화면에 나온 직후의 누름은 받지 않았습니다.'),
  ).toBeVisible();
  expect(await page.evaluate(() => document.body.dataset.approved)).toBeUndefined();
  const approve = page.getByRole('button', { name: '승인하고 실행' });
  await expect(approve).not.toHaveAttribute('aria-disabled');
  await approve.click();
  await expect
    .poll(() =>
      page.evaluate(
        () => Number(document.body.dataset.approved) - Number(document.body.dataset.shown),
      ),
    )
    .toBeGreaterThanOrEqual(400);
});

test('사진을 화면 밖에 둔 채 다음 장으로 넘긴 경우 합격 키를 받지 않는다', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/inspect?fake=fast');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await page.getByRole('button', { name: '확인 시작' }).first().click();
  await page.locator('.review[data-confirm-photo]').waitFor();
  // 사진과 단추가 위아래로 놓이는 좁은 창이어야 사진만 화면 밖으로 나간다.
  await page.setViewportSize({ width: 580, height: 300 });
  const heading = page.locator('.review h2 .mono');
  const picture = page.locator('.review-image');
  const pass = page.getByRole('button', { name: '합격으로 확정', exact: true });
  for (let i = 0; i < 15; i++) {
    await page.evaluate(() => window.scrollTo(0, document.body.scrollHeight));
    await expect(picture).not.toBeInViewport();
    const before = await heading.innerText();
    await page.keyboard.press(']');
    await expect(heading).not.toHaveText(before);
    await page.waitForTimeout(700);
    if (await pass.isVisible()) break;
  }
  await expect(pass).toBeVisible();
  await expect(picture).not.toBeInViewport();
  const next = await heading.innerText();
  await expect(pass).toBeDisabled();
  await page.keyboard.press('p');
  if (await page.locator('.decide-armed').count()) {
    await expect(picture).not.toBeInViewport();
    await page.keyboard.press('Enter');
  }
  await page.waitForTimeout(500);
  const saved = await page.locator('.review-last').allTextContents();
  expect(saved.join('')).not.toContain(next + ' · 합격으로 확정');
});

test('Enter를 누른 채 사진이 바뀌고 다른 탭을 열어도 반복 입력은 버린다', async ({ page }) => {
  await page.goto('/p/recent-screw/operate/inspect?fake=fast');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await page.getByRole('button', { name: '확인 시작' }).first().click();
  const reject = page.getByRole('button', { name: '불합격으로 확정' });
  const heading = page.locator('.review h2 .mono');
  for (let i = 0; i < 15 && !(await reject.isVisible()); i++) await page.keyboard.press(']');
  await expect(reject).toBeEnabled();
  const first = await heading.innerText();
  await reject.focus();
  await page.keyboard.down('Enter');
  await expect(heading).not.toHaveText(first);
  const next = await heading.innerText();
  const other = await page.context().newPage();
  await other.bringToFront();
  await page.bringToFront();
  await expect(reject).toBeEnabled();
  await reject.focus();
  await page.keyboard.down('Enter');
  await page.keyboard.up('Enter');
  await other.close();
  await expect(heading).toHaveText(next);
  await expect(page.locator('.review-last')).toContainText(first + ' · 불합격으로 확정');
});
