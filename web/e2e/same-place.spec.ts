import { expect, test, type Page } from '@playwright/test';
import { lowWindow as LW } from '../src/messages.lowwindow';

/**
 * 포인터로 기록한 바로 그 자리에서 포인터를 옮기지 않은 채 다른 단추를 누르면 받지 않는다 (confirmGate.ts의 LastAct).
 * 단추가 어디에 놓이든 지켜야 하는 규칙이므로, 시험이 스타일을 더해 다른 단추를 그 자리에 놓고 본다.
 */
const SCREENS = [
  [1366, 668],
  [1920, 980],
] as const;

/** 마감 단추가 합격 단추의 자리에 있던 앞 배치 */
const CLOSURE_OVER_PASS =
  '.review .review-decide > form:not(.settle-form) { display: flex; flex-direction: column; align-items: start }';
/** 두 판정 단추의 자리를 서로 바꾼다 */
const SWAPPED = '.review .decide-buttons { direction: rtl }';

async function startRun(page: Page, query: string) {
  await page.goto('/p/recent-screw/operate/inspect?fake=fast' + query);
  const helper = page.locator('.assistant-toggle[aria-expanded="true"]');
  if (await helper.count()) await helper.click();
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await page.getByRole('heading', { level: 1, name: /^(검사를 마쳤|자동 검사 후)/ }).waitFor();
  await page.getByRole('button', { name: '확인 시작' }).first().click();
}

const parts = (page: Page) => ({
  heading: page.locator('.review h2 .mono'),
  pass: page.getByRole('button', { name: '합격으로 확정', exact: true }),
  reject: page.getByRole('button', { name: '불합격으로 확정', exact: true }),
  close: page.getByRole('button', { name: '불합격으로 마감' }),
  last: page.locator('.review-last'),
  status: page.locator('.decide-status'),
});

const middle = (page: Page, name: RegExp | string) =>
  page
    .getByRole('button', { name })
    .first()
    .evaluate((node) => {
      const b = node.getBoundingClientRect();
      return [b.x + b.width / 2, b.y + b.height / 2] as const;
    });

/** 그 자리에 놓인 단추의 이름 */
const under = (page: Page, [x, y]: readonly [number, number]) =>
  page.evaluate(
    ([left, top]) => {
      const button = document.elementFromPoint(left, top)?.closest('button');
      return button?.getAttribute('aria-label') ?? button?.textContent ?? null;
    },
    [x, y] as const,
  );

const ready = (page: Page) => page.locator('.review[data-confirm-photo]').waitFor();

/** 화면의 단추가 놓인 자리 (안내가 나와도 그대로여야 한다) */
const places = (page: Page) =>
  page.locator('.review-side button').evaluateAll((all) =>
    all.map((node) => {
      const b = node.getBoundingClientRect();
      return `${node.textContent} ${[b.x, b.y, b.width, b.height].map((n) => Math.round(n)).join(',')}`;
    }),
  );

/** 처리하지 못한 사진을 같은 자리에서 이어서 마감한다. 다음에 열린 사진은 판정 단추가 있는 보통 사진이다. */
async function closeAll(page: Page) {
  const p = parts(page);
  let closed = '';
  let spot: readonly [number, number] = [0, 0];
  await expect(p.close).toBeVisible();
  for (let i = 0; i < 5 && (await p.close.isVisible()); i++) {
    await page.getByLabel('처리 불가 사유').fill('파일 손상');
    await expect(p.close).toBeEnabled();
    closed = await p.heading.innerText();
    spot = await middle(page, '불합격으로 마감');
    await page.mouse.click(...spot);
    await expect(p.last).toContainText(`${closed} · `);
    await expect(p.heading).not.toHaveText(closed);
  }
  await expect(p.close).toHaveCount(0);
  return { closed, spot };
}

for (const [width, height] of SCREENS)
  test(`${width}×${height}: 마감한 자리에 합격이 놓여도 포인터를 옮기기 전에는 합격이 기록되지 않는다`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height });
    await startRun(page, '&record=auto-pass-open');
    await page.addStyleTag({ content: CLOSURE_OVER_PASS });
    const p = parts(page);
    const { closed, spot } = await closeAll(page);
    await ready(page);
    const next = await p.heading.innerText();
    expect(next).not.toBe(closed);
    expect(await under(page, spot)).toBe('합격으로 확정');
    const before = await places(page);
    const said: string[] = [];
    for (let i = 0; i < 4; i++) {
      await page.waitForTimeout(1000);
      await page.mouse.click(...spot);
      await page.waitForTimeout(100);
      said.push(await p.status.innerText());
    }
    // 네 번을 다 누른 뒤에 본다: 규칙이 없으면 여기서 다음 사진의 합격이 기록되어 있다
    await expect(p.last).toContainText(`${closed} · `);
    await expect(p.heading).toHaveText(next);
    expect(said).toEqual(Array(4).fill(LW.samePlace));
    expect(await places(page)).toEqual(before);
    // 8픽셀까지는 같은 자리다
    await page.mouse.move(spot[0] + 8, spot[1]);
    await page.mouse.click(...spot);
    await expect(p.heading).toHaveText(next);
    await page.mouse.move(spot[0] + 30, spot[1]);
    await page.mouse.click(...spot);
    // 모델이 불량으로 본 사진의 합격은 한 번 더 누른다. 그 첫 누름은 기록이 아니고, 두 번째는 같은 단추다.
    if ((await p.heading.innerText()) === next && (await page.locator('.decide-armed').count())) {
      await expect(p.pass).toBeEnabled();
      await page.mouse.click(...spot);
    }
    await expect(p.last).toContainText(`${next} · 합격`);
  });

test('같은 판정은 포인터를 옮기지 않고 이어서 누른다: 석 장이 모두 기록된다', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 668 });
  await startRun(page, '&record=auto-pass-open');
  const p = parts(page);
  for (let i = 0; i < 20 && !(await p.reject.isVisible()); i++) await page.keyboard.press(']');
  await ready(page);
  const spot = await middle(page, '불합격으로 확정');
  const seen = new Set<string>();
  for (let i = 0; i < 3; i++) {
    const now = await p.heading.innerText();
    seen.add(now);
    await expect(p.reject).toBeEnabled();
    await page.mouse.click(...spot);
    await expect(p.last).toContainText(`${now} · 불합격`);
    await expect(p.heading).not.toHaveText(now);
  }
  expect(seen.size).toBe(3);
  await expect(page.locator('.place-note')).toHaveCount(0);
});

test('되돌리기도 기록이다: 그 자리의 판정은 받지 않고, 키는 받는다', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 668 });
  await startRun(page, '&record=auto-pass-open');
  const p = parts(page);
  for (let i = 0; i < 20 && !(await p.reject.isVisible()); i++) await page.keyboard.press(']');
  const undone = await p.heading.innerText();
  await p.reject.click();
  await expect(p.last).toContainText(`${undone} · 불합격`);
  await ready(page);
  const spot = await middle(page, /^확정 되돌리기/);
  await page.mouse.click(...spot);
  await expect(page.getByRole('button', { name: /^확정 되돌리기/ })).toHaveCount(0);
  await page.addStyleTag({
    content: `.decide-btn.fail { position: fixed; z-index: 99; left: ${spot[0] - 60}px; top: ${spot[1] - 20}px; width: 120px }`,
  });
  await ready(page);
  const now = await p.heading.innerText();
  expect(await under(page, spot)).toBe('불합격으로 확정');
  await page.mouse.click(...spot);
  await expect(p.status).toHaveText(LW.samePlace);
  await expect(p.heading).toHaveText(now);
  await page.keyboard.press('f');
  await expect(p.last).toContainText(`${now} · 불합격`);
});

for (const [width, height] of SCREENS)
  test(`${width}×${height}: 두 사람 확인에서도 답한 자리의 다른 답은 받지 않는다`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height });
    await startRun(page, '&review=second-inspection');
    const p = parts(page);
    for (let i = 0; i < 20 && !(await p.reject.isVisible()); i++) await page.keyboard.press(']');
    for (let i = 0; i < 3; i++) {
      const no = await p.heading.innerText();
      await p.reject.click();
      await expect(p.last).toContainText(`${no} · `);
    }
    await page.getByRole('link', { name: /^모두비전 오늘로/ }).click();
    await page
      .getByRole('button', { name: /두 사람 확인.*(맡고 확인 시작|계속 확인|확인 시작)/ })
      .first()
      .click();
    const answers = page.locator('.check-dock .decide-buttons button');
    await expect(answers.first()).toBeEnabled();
    await expect(answers.nth(1)).toBeEnabled();
    const first = await p.heading.innerText();
    const spot = await answers.nth(1).evaluate((node) => {
      const b = node.getBoundingClientRect();
      return [b.x + b.width / 2, b.y + b.height / 2] as const;
    });
    await page.mouse.click(...spot);
    await expect(p.heading).not.toHaveText(first);
    await page.addStyleTag({ content: SWAPPED });
    await expect(answers.first()).toBeEnabled();
    const next = await p.heading.innerText();
    expect(await under(page, spot)).toContain('합격');
    const before = await places(page);
    await page.mouse.click(...spot);
    await expect(page.locator('.check-status')).toHaveText(LW.samePlace);
    await expect(page.locator('.decide-armed')).toHaveCount(0);
    expect(await places(page)).toEqual(before);
    await expect(p.heading).toHaveText(next);
    await page.mouse.move(spot[0] + 30, spot[1]);
    await page.mouse.click(...spot);
    await expect(page.locator('.place-note')).toHaveCount(0);
    await expect(
      page.locator('.decide-armed').or(page.locator('.check-last', { hasText: next })),
    ).toBeVisible();
  });

test('이견 정리: 다른 의견을 기록한 자리에 정리 단추가 놓여도 받지 않는다', async ({ page }) => {
  await page.setViewportSize({ width: 1920, height: 980 });
  await startRun(page, ',decided-elsewhere');
  const p = parts(page);
  // 이 장면에서는 처음 마감하는 사진을 다른 사람이 먼저 확정한다
  await page.getByLabel('처리 불가 사유').fill('파일 손상');
  await p.close.click();
  for (let i = 0; i < 20 && !(await p.pass.isVisible()); i++) await page.keyboard.press(']');
  await ready(page);
  await page.keyboard.press('Escape');
  await page
    .locator('table.run-table tbody tr', { hasText: '불합격으로 확정 · 다른 사용자' })
    .getByRole('button')
    .click();
  const record = page.getByRole('button', { name: '다른 의견으로 기록', exact: true });
  await record.click();
  await record.hover();
  const box = (await record.boundingBox())!;
  const spot = [box.x + box.width / 2, box.y + box.height / 2] as const;
  await page.mouse.click(...spot);
  const settle = page.getByRole('form', { name: '이견 정리' });
  await settle.getByLabel('정리 사유').fill('표면 얼룩으로 판단합니다.');
  await page.addStyleTag({
    content: `.settle-form button[type=submit] { position: fixed; z-index: 99; left: ${spot[0] - 40}px; top: ${spot[1] - 16}px }`,
  });
  const submit = settle.getByRole('button', { name: '이견 정리 기록' });
  // 라디오는 키로 고른다: 포인터는 그 자리에 있다
  for (const choice of ['합격', '불합격']) {
    await settle.getByRole('radio', { name: choice, exact: true }).focus();
    await page.keyboard.press('Space');
    await expect(submit).toBeEnabled();
    await page.mouse.click(...spot);
    await expect(p.status).toContainText(LW.samePlace);
    await expect(settle.locator('.decide-armed')).toHaveCount(0);
  }
  await page.mouse.move(spot[0] + 20, spot[1]);
  await page.mouse.click(...spot);
  await expect(settle).toHaveCount(0);
});

test('종류를 고르는 검사: 마감한 자리에 종류가 놓여도 기록되지 않는다', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 668 });
  await startRun(page, '&review=kinds-4');
  const p = parts(page);
  for (let i = 0; i < 40 && !(await p.close.isVisible()); i++) await page.keyboard.press(']');
  const { closed, spot } = await closeAll(page);
  await ready(page);
  const next = await p.heading.innerText();
  expect(await under(page, spot)).toMatch(/불량 종류 \d$/);
  for (let i = 0; i < 4; i++) {
    await page.mouse.click(...spot);
    await expect(p.status).toHaveText(LW.samePlace);
    await page.waitForTimeout(1000);
    await expect(p.heading).toHaveText(next);
  }
  await expect(p.last).toContainText(`${closed} · `);
  await page.mouse.move(spot[0] - 30, spot[1]);
  await page.mouse.click(...spot);
  await expect(p.last).toContainText(`${next} · 종류 확정 · 불량 종류`);
});

test('종류가 열둘인 낮은 창: 스크롤한 자리가 다음 사진에도 그대로라 같은 자리는 같은 종류다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 911, height: 412 });
  await startRun(page, '&review=kinds-12');
  const p = parts(page);
  const group = page.locator('.decide-buttons');
  for (let i = 0; i < 40 && !(await group.isVisible()); i++) await page.keyboard.press(']');
  await ready(page);
  await group.evaluate((node) => node.scrollTo(0, node.scrollHeight));
  const top = await group.evaluate((node) => node.scrollTop);
  expect(top).toBeGreaterThan(0);
  const spot = await middle(page, '종류 확정 · 불량 종류 11');
  for (let i = 0; i < 3; i++) {
    const now = await p.heading.innerText();
    await ready(page);
    expect(await under(page, spot)).toMatch(/불량 종류 11$/);
    await page.mouse.click(...spot);
    await expect(p.last).toContainText(`${now} · 종류 확정 · 불량 종류 11`);
    await expect(p.heading).not.toHaveText(now);
    expect(await group.evaluate((node) => node.scrollTop)).toBe(top);
  }
  // 종류 단추가 없는 사진(처리하지 못한 사진)을 지나 돌아와도 그대로다
  for (let i = 0; i < 40 && !(await p.close.isVisible()); i++) await page.keyboard.press(']');
  await expect(p.close).toBeVisible();
  for (let i = 0; i < 40 && !(await group.isVisible()); i++) await page.keyboard.press('[');
  await ready(page);
  expect(await group.evaluate((node) => node.scrollTop)).toBe(top);
});

test.describe('터치', () => {
  test.use({ hasTouch: true });
  test('같은 자리는 안내가 읽는 시간만큼 보인 뒤에 받고, 다른 자리는 바로 받는다', async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1366, height: 668 });
    await startRun(page, '&record=auto-pass-open');
    const p = parts(page);
    for (let i = 0; i < 20 && !(await p.reject.isVisible()); i++) await page.keyboard.press(']');
    await ready(page);
    const pass = await middle(page, '합격으로 확정');
    const spot = await middle(page, '불합격으로 확정');
    const first = await p.heading.innerText();
    await page.touchscreen.tap(...spot);
    await expect(p.last).toContainText(`${first} · 불합격`);
    await page.addStyleTag({ content: SWAPPED });
    await ready(page);
    // 기다린 시간이 아니라 문장이 보인 시간이다
    await page.waitForTimeout(1200);
    const next = await p.heading.innerText();
    expect(await under(page, spot)).toBe('합격으로 확정');
    await page.touchscreen.tap(...spot);
    await expect(p.status).toHaveText(LW.samePlaceTouch);
    await page.touchscreen.tap(...spot);
    await expect(p.heading).toHaveText(next);
    await expect(page.locator('.decide-armed')).toHaveCount(0);
    await page.waitForTimeout(1100);
    await page.touchscreen.tap(...spot);
    const armed = page.locator('.decide-armed');
    await expect(armed.or(p.last.getByText(`${next} · 합격`))).toBeVisible();
    if (await armed.count()) {
      await expect(p.pass).toBeEnabled();
      await page.touchscreen.tap(...spot);
    }
    await expect(p.last).toContainText(`${next} · 합격`);
    // 바뀐 배치에서 합격이 있던 자리에는 불합격이 있다. 떨어진 자리의 누름은 기다리지 않는다.
    await ready(page);
    const third = await p.heading.innerText();
    expect(await under(page, pass)).toBe('불합격으로 확정');
    await page.touchscreen.tap(...pass);
    await expect(p.last).toContainText(`${third} · 불합격`);
  });
});

test('도우미의 승인 카드: 방금 승인한 자리의 거절은 받지 않는다', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto('/p/recent-screw/result?fake=fast&assistant=approval');
  const toggle = page.locator('.assistant-toggle');
  if ((await toggle.getAttribute('aria-expanded')) !== 'true') await toggle.click();
  const dock = page.locator('[data-assistant-panel]');
  const request = dock.getByLabel('도우미에게 요청');
  const card = dock.locator('.tl-card.approval');
  await request.fill('작업을 진행해 주십시오.');
  await request.press('Enter');
  const approve = card.locator('.tl-acts button').nth(1);
  await expect(approve).toBeEnabled();
  await approve.hover();
  const box = (await approve.boundingBox())!;
  const spot = [box.x + box.width / 2, box.y + box.height / 2] as const;
  await page.mouse.click(...spot);
  await expect(card).toHaveCount(0);
  await request.focus();
  await page.keyboard.type('한 번 더 진행해 주십시오.');
  await page.keyboard.press('Enter');
  await expect(card).toHaveCount(1);
  await page.addStyleTag({
    content: `.tl-card.approval .tl-acts button:first-child { position: fixed; z-index: 99; left: ${spot[0] - 40}px; top: ${spot[1] - 16}px }`,
  });
  await page.mouse.click(...spot);
  await expect(card).toContainText(LW.approvalSamePlace);
  await expect(card.locator('.place-note')).toBeInViewport({ ratio: 1 });
  await page.mouse.move(spot[0] + 30, spot[1]);
  await page.mouse.click(...spot);
  await expect(card).toHaveCount(0);
});
