import { expect, test, type Page } from '@playwright/test';
import { openDecidedElsewhere } from './confirm';
import { lowWindow as LW } from '../src/messages.lowwindow';
import { openFaultApp } from './fault-app';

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

async function startRun(page: Page, query: string, mixed = false) {
  const path = '/p/recent-screw/operate/inspect?fake=fast' + query;
  if (mixed) {
    await openFaultApp(page, path);
    await page.evaluate(() => {
      const access = window.runFaults.api.projectAccess!;
      const queue = access.queue.bind(access);
      access.queue = (id, options) => queue(id, { ...options, rejects: undefined });
    });
  } else await page.goto(path);
  const helper = page.locator('.assistant-toggle[aria-expanded="true"]');
  if (await helper.count()) await helper.click();
  const folder = page.getByRole('radio', { name: '서버 폴더' });
  // 좁은 창에서는 아래에 붙은 시작 막대가 이 선택을 가린다: 사람처럼 스크롤해 보이게 한 뒤 고른다
  await folder.evaluate((el) => el.scrollIntoView({ block: 'center', behavior: 'instant' }));
  await folder.check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('2라인 입고');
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

/** 위아래로 쌓은 배치의 창: 확정 단추 아래에 안내와 되돌리기가 있다 */
const STACKED = [
  [1000, 900],
  [820, 1180],
  [420, 800],
] as const;

for (const [width, height] of STACKED)
  test(`${width}×${height}: 위아래로 쌓은 배치에서도 안내가 나올 때 단추가 움직이지 않는다`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height });
    await startRun(page, '&record=auto-pass-open');
    const p = parts(page);
    for (let i = 0; i < 20 && !(await p.reject.isVisible()); i++) await page.keyboard.press(']');
    await ready(page);
    await p.reject.scrollIntoViewIfNeeded();
    const spot = await middle(page, '불합격으로 확정');
    const first = await p.heading.innerText();
    await page.mouse.click(...spot);
    await expect(p.last).toContainText(`${first} · 불합격`);
    await page.addStyleTag({ content: SWAPPED });
    await ready(page);
    expect(await under(page, spot)).toBe('합격으로 확정');
    const next = await p.heading.innerText();
    const before = await places(page);
    expect(before.join()).toContain('확정 되돌리기');
    await page.mouse.click(...spot);
    await expect(p.status).toHaveText(LW.samePlace);
    expect(await places(page)).toEqual(before);
    await expect(p.heading).toHaveText(next);
    // 옮긴 뒤에 받아 안내가 사라질 때도 그대로다 (합격은 한 번 더 누른다)
    await page.mouse.move(spot[0] + 30, spot[1]);
    await page.mouse.click(...spot);
    await expect(page.locator('.place-note')).toHaveCount(0);
  });

/** 첫 확인에서 키로 차례대로 확정하고, 오늘에서 두 사람 확인을 맡아 연다. */
async function openCheck(
  page: Page,
  scene: string,
  firsts: readonly ('f' | 'p')[],
  /** 합격과 불합격의 확인을 나누지 않는 서버 */
  mixed = false,
) {
  await startRun(page, `&review=${scene}`, mixed);
  const p = parts(page);
  for (let i = 0; i < 20 && !(await p.reject.isVisible()); i++) await page.keyboard.press(']');
  for (const key of firsts) {
    await ready(page);
    const no = await p.heading.innerText();
    await page.keyboard.press(key);
    const armed = page.locator('.decide-armed');
    await expect(armed.or(p.last.getByText(`${no} · `))).toBeVisible();
    if (await armed.count()) {
      await ready(page);
      await page.keyboard.press('Enter');
    }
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
  return { ...p, answers, note: page.locator('.check-status'), given: page.locator('.check-last') };
}

/** 지금 자리의 단추를 눌러 답을 기록한다. 한 번 더 눌러야 하는 합격은 같은 자리를 한 번 더 누른다. */
async function answer(page: Page, spot: readonly [number, number]) {
  const no = await page.locator('.review h2 .mono').innerText();
  await page.mouse.click(...spot);
  const armed = page.locator('.decide-armed');
  const given = page.locator('.check-last').getByText(`${no} · `);
  await expect(armed.or(given)).toBeVisible();
  if (await armed.count()) {
    await expect(page.locator('.check-dock .decide-buttons button:disabled')).toHaveCount(0);
    await page.mouse.click(...spot);
  }
  await expect(given).toBeVisible();
}

for (const [width, height] of [...SCREENS, STACKED[0]])
  test(`${width}×${height}: 두 사람 확인에서도 답한 자리의 다른 답은 받지 않는다`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height });
    const p = await openCheck(page, 'second-inspection', ['f', 'f', 'f']);
    const spot = await middle(page, /^F 불합격|^불합격/);
    await answer(page, spot);
    const swapped = await page.addStyleTag({ content: SWAPPED });
    for (const now of ['합격', '불합격']) {
      await ready(page);
      await expect(p.answers.first()).toBeEnabled();
      const next = await p.heading.innerText();
      expect((await under(page, spot))!.replace(/[PF\s]/g, '')).toBe(now);
      const before = await places(page);
      expect(before.join()).toContain('되돌리기');
      await page.mouse.click(...spot);
      await expect(p.note).toHaveText(LW.samePlace);
      await expect(page.locator('.decide-armed')).toHaveCount(0);
      expect(await places(page)).toEqual(before);
      await expect(p.heading).toHaveText(next);
      if (now === '합격') {
        await page.mouse.move(spot[0] + 30, spot[1]);
        await answer(page, spot);
        await swapped.evaluate((node) => (node as Element).remove());
      } else {
        // 포인터가 그 자리에 있어도 키는 받는다
        await page.keyboard.press('f');
        await expect(p.given).toContainText(`${next} · `);
      }
    }
  });

for (const [scene, name] of [
  ['second-inspection', /불합격/],
  ['second-inspection-shown', /동의/],
] as const)
  test(`두 사람 확인(${scene}): 같은 판정을 기록하는 답은 옮기지 않고 석 장을 이어서 누른다`, async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1366, height: 668 });
    const p = await openCheck(page, scene, ['f', 'f', 'f']);
    const spot = await middle(page, name);
    for (let i = 0; i < 3; i++) {
      await expect(p.answers.first()).toBeEnabled();
      await expect(p.answers.nth(1)).toBeEnabled();
      await answer(page, spot);
    }
    await expect(page.getByText('이번에 3장을 확인했습니다.')).toBeVisible();
    await expect(page.locator('.place-note')).toHaveCount(0);
  });

test('동의는 기록하는 판정의 일이다: 합격에 대한 동의와 불합격에 대한 동의가 바뀌면 받지 않는다', async ({
  page,
}) => {
  test.setTimeout(60_000);
  await page.setViewportSize({ width: 1366, height: 668 });
  // 합격과 불합격의 확인은 서로 다른 목록이지만, 목록을 나누지 않는 서버에서도 이 규칙은 지켜야 한다.
  const p = await openCheck(page, 'second-inspection-shown', ['f', 'p', 'f', 'p', 'f'], true);
  const spot = await middle(page, /동의/);
  const review = page.locator('.review');
  const refused: string[] = [];
  let last: { verdict: string; key: boolean } | null = null;
  for (let i = 0; i < 5; i++) {
    await ready(page);
    await expect(p.answers.first()).toBeEnabled();
    const no = await p.heading.innerText();
    const verdict = /먼저 확정한 판정: (불?합격)/.exec(await review.innerText())![1]!;
    if (last && !last.key && last.verdict !== verdict) {
      await page.mouse.click(...spot);
      await expect(p.note).toHaveText(LW.samePlace);
      await expect(p.heading).toHaveText(no);
      await expect(page.locator('.decide-armed')).toHaveCount(0);
      refused.push(`${last.verdict} → ${verdict}`);
    }
    // 받지 않은 세 번째에는 포인터를 두고 키로 답한다: 그 뒤의 포인터는 앞 누름의 자리를 이어받지 않는다
    const key = refused.length === 3;
    if (key) {
      await page.keyboard.press('a');
      const armed = page.locator('.decide-armed');
      await expect(armed.or(p.given.getByText(`${no} · `))).toBeVisible();
      if (await armed.count()) {
        await expect(page.locator('.check-dock .decide-buttons button:disabled')).toHaveCount(0);
        await page.keyboard.press('Enter');
      }
      await expect(p.given).toContainText(`${no} · `);
    } else {
      if (last && !last.key && last.verdict !== verdict)
        await page.mouse.move(spot[0] + 30, spot[1]);
      await answer(page, spot);
    }
    last = { verdict, key };
  }
  expect(new Set(refused)).toEqual(new Set(['불합격 → 합격', '합격 → 불합격']));
  await expect(page.getByText('이번에 5장을 확인했습니다.')).toBeVisible();
});

/** 다른 사람이 확정한 사진에 다른 의견을 기록해 이견 정리를 연다. 다른 의견을 기록한 자리를 돌려준다. */
async function openSettlement(page: Page) {
  await startRun(page, ',decided-elsewhere');
  const p = parts(page);
  // 이 장면에서는 처음 마감하는 사진을 다른 사람이 먼저 확정한다
  await page.getByLabel('처리 불가 사유').fill('파일 손상');
  await p.close.click();
  for (let i = 0; i < 20 && !(await p.pass.isVisible()); i++) await page.keyboard.press(']');
  // 좁은 창에서는 마감 단추를 누르느라 내려간 만큼 사진이 창 밖에 걸쳐 있을 수 있다
  await page
    .locator('.review-image')
    .evaluate((photo) => photo.scrollIntoView({ block: 'center', behavior: 'instant' }));
  await ready(page);
  await page.keyboard.press('Escape');
  await openDecidedElsewhere(page);
  const record = page.getByRole('button', { name: '다른 의견으로 기록', exact: true });
  await record.click();
  // 두 번째 누름은 이 사진이 0.4초 보인 뒤에 받는다
  await expect(record).toBeEnabled();
  await record.hover();
  const box = (await record.boundingBox())!;
  const spot = [box.x + box.width / 2, box.y + box.height / 2] as const;
  await page.mouse.click(...spot);
  const settle = page.getByRole('form', { name: '이견 정리' });
  await settle.getByLabel('정리 사유').fill('표면 얼룩으로 판단합니다.');
  const submit = settle.getByRole('button', { name: '이견 정리 기록' });
  return { p, settle, submit, spot };
}

test('이견 정리: 다른 의견을 기록한 자리에 정리 단추가 놓여도 받지 않는다', async ({ page }) => {
  await page.setViewportSize({ width: 1920, height: 980 });
  const { p, settle, submit, spot } = await openSettlement(page);
  await page.addStyleTag({
    content: `.settle-form button[type=submit] { position: fixed; z-index: 99; left: ${spot[0] - 40}px; top: ${spot[1] - 16}px }`,
  });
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

/** 사진 전체와 정리 단추가 겨우 함께 들어오는 좁은 창 */
for (const [width, height] of [
  [390, 844],
  [420, 800],
] as const)
  test(`${width}×${height}: 이견을 합격으로 정리하는 단추가 사진 전체와 함께 보여 누를 수 있다`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height });
    const { settle, submit } = await openSettlement(page);
    await settle.getByRole('radio', { name: '합격', exact: true }).check();
    // 사진 전체가 머리글 바로 아래에 보이도록 옮긴다
    await page.locator('.review-image').evaluate((photo) => {
      photo.scrollIntoView({ block: 'start', behavior: 'instant' });
      // 휴대전화 너비에서는 묶음 줄이 없어 머리글이 마지막 줄이다
      const bar = Math.max(
        ...['header.top', '.op-tabs'].map(
          (name) => document.querySelector(name)!.getBoundingClientRect().bottom,
        ),
      );
      window.scrollBy({ top: photo.getBoundingClientRect().top - bar, behavior: 'instant' });
    });
    await expect(submit).toBeEnabled();
    await expect(submit).toBeInViewport({ ratio: 0.9 });
    const spot = await middle(page, '이견 정리 기록');
    // 알림이 단추를 가리고 있으면 비켜날 때까지 기다린다
    await expect.poll(() => under(page, spot)).toBe('이견 정리 기록');
    await page.mouse.click(...spot);
    const again = settle.getByRole('button', { name: '한 번 더 누르면 합격으로 정리' });
    await expect(again).toBeEnabled();
    await page.mouse.click(...spot);
    await expect(settle).toHaveCount(0);
    await expect(page.getByRole('heading', { name: '마지막 이견 정리' })).toBeVisible();
  });

test('420×800: 안내가 나와 이견 정리 양식이 움직여도 같은 자리를 다시 누르면 기록하지 않는다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 420, height: 800 });
  const { p, settle, submit, spot } = await openSettlement(page);
  await settle.getByRole('radio', { name: '불합격', exact: true }).focus();
  await page.keyboard.press('Space');
  // 정리 단추가 다른 의견을 기록한 자리에 오게 한다. 양식은 그대로 두어 안내가 나오면 함께 움직인다
  const at = await middle(page, '이견 정리 기록');
  await page.addStyleTag({
    content: `.settle-form button[type=submit] { position: relative; z-index: 1; left: ${spot[0] - at[0]}px }`,
  });
  await page.evaluate((by) => window.scrollBy({ top: by, behavior: 'instant' }), at[1] - spot[1]);
  // 양식이 사진 바로 아래에 있어 화면을 옮기는 것만으로 닿지 않으면 나머지는 단추를 내린다
  const rest = spot[1] - (await middle(page, '이견 정리 기록'))[1];
  await page.addStyleTag({ content: `.settle-form button[type=submit] { top: ${rest}px }` });
  await expect(submit).toBeEnabled();
  expect(await under(page, spot)).toBe('이견 정리 기록');
  for (let i = 0; i < 3; i++) {
    await page.mouse.click(...spot);
    await expect(p.status).toContainText(LW.samePlace);
    await page.waitForTimeout(300);
  }
  await expect(settle).toBeVisible();
  await expect(submit).toBeEnabled();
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

  test('알림이 안내를 덮은 동안은 읽은 시간으로 세지 않는다', async ({ page }) => {
    await page.setViewportSize({ width: 1366, height: 668 });
    await startRun(page, '&record=auto-pass-open');
    const p = parts(page);
    for (let i = 0; i < 20 && !(await p.reject.isVisible()); i++) await page.keyboard.press(']');
    await ready(page);
    const spot = await middle(page, '불합격으로 확정');
    await page.touchscreen.tap(...spot);
    await expect(p.last).toContainText('불합격');
    await page.addStyleTag({ content: SWAPPED });
    await ready(page);
    await page.touchscreen.tap(...spot);
    await expect(p.status).toHaveText(LW.samePlaceTouch);
    // 알림과 같은 표시를 단 상자를 안내 위에 놓는다
    await page.locator('.place-note').evaluate((note) => {
      const b = note.getBoundingClientRect();
      const over = document.createElement('div');
      over.id = 'over';
      over.setAttribute('data-over-photo', '');
      over.style.cssText = `position:fixed;z-index:99;pointer-events:none;left:${b.x}px;top:${b.y}px;width:${b.width}px;height:10px`;
      document.body.append(over);
    });
    await page.waitForTimeout(1500);
    await page.touchscreen.tap(...spot);
    await expect(p.status).toHaveText(LW.samePlaceTouch);
    await expect(page.locator('.decide-armed')).toHaveCount(0);
    await page.locator('#over').evaluate((node) => node.remove());
    await page.waitForTimeout(1300);
    await page.touchscreen.tap(...spot);
    await expect(page.locator('.place-note')).toHaveCount(0);
  });

  test('안내를 읽고 누른 합격의 첫 누름은 다른 사진으로 이어지지 않는다', async ({ page }) => {
    await page.setViewportSize({ width: 1366, height: 668 });
    await startRun(page, '&record=auto-pass-open');
    const p = parts(page);
    for (let i = 0; i < 20 && !(await p.reject.isVisible()); i++) await page.keyboard.press(']');
    await ready(page);
    const spot = await middle(page, '불합격으로 확정');
    const first = await p.heading.innerText();
    await page.touchscreen.tap(...spot);
    await expect(p.last).toContainText(`${first} · 불합격`);
    await page.addStyleTag({ content: SWAPPED });
    await ready(page);
    await page.touchscreen.tap(...spot);
    await expect(p.status).toHaveText(LW.samePlaceTouch);
    await page.waitForTimeout(1100);
    await page.touchscreen.tap(...spot);
    await expect(page.locator('.decide-armed')).toBeVisible();
    const armed = await p.heading.innerText();
    await page.keyboard.press(']');
    await expect(p.heading).not.toHaveText(armed);
    await ready(page);
    await expect(p.pass).toBeEnabled();
    expect(await under(page, spot)).toBe('합격으로 확정');
    await page.touchscreen.tap(...spot);
    await expect(p.status).toHaveText(LW.samePlaceTouch);
    await expect(page.locator('.decide-armed')).toHaveCount(0);
    await expect(p.last).toContainText(`${first} · 불합격`);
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

for (const [width, height] of [
  [1366, 768],
  [1920, 1080],
] as const)
  test(`${width}×${height} 도우미의 승인 카드: 판정이 없는 두 요청도 작업이 다르면 다른 일이다`, async ({
    page,
  }) => {
    await page.setViewportSize({ width, height });
    await page.goto('/p/recent-screw/result?fake=fast&assistant=approvals');
    const toggle = page.locator('.assistant-toggle');
    if ((await toggle.getAttribute('aria-expanded')) !== 'true') await toggle.click();
    const dock = page.locator('[data-assistant-panel]');
    const request = dock.getByLabel('도우미에게 요청');
    const card = dock.locator('.tl-card.approval');
    // 도우미 칸이 가득 차면 새 카드는 늘 같은 아래 끝에 놓인다
    await request.fill(Array(16).fill('작업을 진행해 주십시오.').join('\n'));
    await request.press('Enter');
    await expect(card).toContainText('사진 제외');
    const approve = card.getByRole('button', { name: '승인하고 실행' });
    await expect(approve).toBeEnabled();
    await approve.hover();
    const spot = await middle(page, '승인하고 실행');
    await page.mouse.click(...spot);
    await expect(card).toContainText('자료 시점 저장');
    // 다음 요청의 승인 단추가 저절로 같은 자리에 온다
    await expect.poll(() => under(page, spot)).toBe('승인하고 실행');
    await page.mouse.click(...spot);
    await expect(card).toContainText(LW.approvalSamePlace);
    await expect(card.locator('.place-note')).toBeInViewport({ ratio: 1 });
    await expect(card).toContainText('자료 시점 저장');
    await page.mouse.move(spot[0] + 60, spot[1] - 60);
    await approve.click();
    await expect(card).toHaveCount(0);
    await expect(dock).toContainText('두 작업을 마쳤습니다.');
  });

test('저장하지 못한 판정이 있는 목록을 열자마자 누른 ‘확인’도 그 사진을 연다', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await startRun(page, ',stale-policy');
  const p = parts(page);
  await page.getByLabel('처리 불가 사유').fill('파일 손상');
  await p.close.click();
  await expect(page.locator('.unsaved-decisions')).toContainText('저장되지 않은 판정이 1장');
  // 목록이 그려진 바로 그때 누른다: 목록과 함께 놓인 안내 줄은 아무것도 움직이지 않았다
  await page.evaluate(() => {
    const press = () => {
      const row = document.querySelector('table.run-table [data-inspection-row="10"] .row-open');
      if (!row) return void requestAnimationFrame(press);
      const at = { bubbles: true, cancelable: true, detail: 1 };
      row.dispatchEvent(new PointerEvent('pointerdown', at));
      row.dispatchEvent(new MouseEvent('click', at));
    };
    press();
  });
  await page.keyboard.press('Escape');
  await expect(p.heading).toHaveText('No. 10');
});
