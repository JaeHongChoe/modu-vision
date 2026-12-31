import { expect, test, type Page } from '@playwright/test';
import { api, upload } from './site-helpers';
import { blobPhoto, photosOf, waitForMarks, waitForSeen } from './label-photos';

// 편집 기록 (r3-editor, 실제 서버): 저장하지 않은 마스크 획은 이 브라우저에 복구본으로 남아 다시 불러온 뒤 되살릴 수 있고,
// 저장한 마스크도 되돌리기·다시 실행으로 서버에 되돌린다. 박스 편집기도 같은 단추와 키를 쓴다.

const mask = (page: Page) => page.getByRole('application', { name: /마스크 편집 영역/ });
const undo = (page: Page) => page.getByRole('button', { name: '되돌리기', exact: true });
const redo = (page: Page) => page.getByRole('button', { name: '다시 실행', exact: true });
const recovery = (page: Page) => page.getByRole('alert').filter({ hasText: '저장하지 않은 획' });

async function paint(page: Page, from: [number, number], to: [number, number]) {
  const box = (await mask(page).boundingBox())!;
  await page.mouse.move(box.x + box.width * from[0], box.y + box.height * from[1]);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * to[0], box.y + box.height * to[1], { steps: 6 });
  await page.mouse.up();
}

async function segmentation(name: string) {
  const { id } = await api<{ id: string }>('/projects', { task: 'segmentation', name });
  await api(`/projects/${id}/labels`, { name: '긁힘' });
  await upload(
    id,
    [0, 1].map((i) => ({ name: `blob-${i}.png`, buffer: blobPhoto(i + 3).buffer })),
  );
  return id;
}

/** 실제 응답을 기다리는 동안 단축키와 단추를 확인한다. 응답 본문은 바꾸지 않는다. */
async function pauseMask(page: Page) {
  let release!: () => void;
  const ready = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route(
    '**/mask?*',
    async (route) => {
      await ready;
      await route.continue();
    },
    { times: 1 },
  );
  return release;
}

test('저장하지 않은 마스크 획은 다시 불러온 뒤 복원하거나 버릴 수 있다', async ({ page }) => {
  test.setTimeout(120_000);
  const id = await segmentation('획 복구');
  await page.goto(`/p/${id}/data`);
  await expect(mask(page)).toHaveAttribute('aria-busy', 'false', { timeout: 20_000 });
  await expect(undo(page)).toBeDisabled();
  await expect(redo(page)).toBeDisabled();
  await paint(page, [0.2, 0.3], [0.6, 0.5]);
  await paint(page, [0.3, 0.6], [0.7, 0.7]);
  await expect(page.getByText('저장 전 2획')).toBeVisible();
  await expect(undo(page)).toBeEnabled();
  // 복구본은 획을 놓은 직후 기록된다 (사고로 다시 불러오는 경우)
  await page.waitForTimeout(600);
  const release = await pauseMask(page);
  await page.reload({ waitUntil: 'domcontentloaded' });
  try {
    await expect(recovery(page)).toBeVisible();
    await expect(recovery(page).getByRole('button', { name: '획 복원' })).toBeDisabled();
    await page.keyboard.press('Shift+N');
    await expect(recovery(page)).toBeVisible();
  } finally {
    release();
  }
  await expect(mask(page)).toHaveAttribute('aria-busy', 'false', { timeout: 20_000 });
  await expect(recovery(page)).toBeVisible();
  await expect(page.getByRole('button', { name: '불량 없음으로 저장' })).toBeDisabled();
  await expect(recovery(page)).toContainText('획 2개');
  // 복원하면 획이 다시 놓이고, 저장해야 서버에 기록된다
  await recovery(page).getByRole('button', { name: '획 복원' }).click();
  await expect(page.getByText('저장 전 2획')).toBeVisible();
  await expect(recovery(page)).toHaveCount(0);
  const restored = page.getByText(/획 2개를 복원했습니다/);
  await expect(restored).toBeVisible();
  await page.keyboard.press('Control+z');
  await expect(page.getByText('저장 전 1획')).toBeVisible();
  await expect(restored).toHaveCount(0);
  await page.keyboard.press('Control+z');
  await expect(page.getByRole('button', { name: '저장', exact: true })).toBeDisabled();
  await expect(restored).toHaveCount(0);
  await page.keyboard.press('Control+Shift+z');
  await expect(page.getByText('저장 전 1획')).toBeVisible();
  await page.getByRole('button', { name: '저장', exact: true }).click();
  await expect(page.getByText(/저장 전/)).toHaveCount(0);
  const [first] = await photosOf(id);
  expect(first!.maskClasses).toEqual(['긁힘']);
  await page.reload();
  await expect(mask(page)).toHaveAttribute('aria-busy', 'false', { timeout: 20_000 });
  await expect(recovery(page)).toHaveCount(0);

  // 버리기: 다시 불러와도 다시 묻지 않는다
  await paint(page, [0.1, 0.1], [0.3, 0.2]);
  await page.waitForTimeout(600);
  await page.reload();
  await expect(recovery(page)).toBeVisible({ timeout: 20_000 });
  await recovery(page).getByRole('button', { name: '버리기' }).click();
  await expect(page.getByText('남아 있던 획을 버렸습니다.')).toBeVisible();
  await expect(recovery(page)).toHaveCount(0);
  await page.reload();
  await expect(mask(page)).toHaveAttribute('aria-busy', 'false', { timeout: 20_000 });
  await expect(recovery(page)).toHaveCount(0);
  await expect(page.getByText(/저장 전/)).toHaveCount(0);
});

test('마스크가 늦거나 연결이 끊겨도 Shift+N이 저장된 불량 영역을 지우지 않는다', async ({
  page,
}) => {
  const id = await segmentation('마스크 지연');
  const url = `/p/${id}/data`;
  await page.goto(url);
  await expect(mask(page)).toHaveAttribute('aria-busy', 'false');
  await paint(page, [0.2, 0.3], [0.6, 0.5]);
  await page.getByRole('button', { name: '저장', exact: true }).click();
  await expect.poll(async () => (await photosOf(id))[0]!.maskClasses).toEqual(['긁힘']);
  const saved = await photosOf(id);
  const none = page.getByRole('button', { name: '불량 없음으로 저장' });
  const release = await pauseMask(page);
  try {
    await page.getByRole('button', { name: /^blob-1.png/ }).click();
    await expect(mask(page)).toHaveAttribute('aria-busy', 'true');
    await expect(none).toBeDisabled();
    await expect(page.getByText('칠한 영역이 없습니다.')).toHaveCount(0);
    await page.keyboard.press('Shift+N');
    await mask(page).focus();
    await page.keyboard.press('Shift+N');
  } finally {
    release();
  }
  await expect(none).toBeEnabled();
  await page.route('**/mask?*', (route) => route.abort('connectionreset'), { times: 1 });
  await page.getByRole('button', { name: /^blob-0.png/ }).click();
  await expect(page.getByText('마스크를 불러오지 못했습니다.')).toBeVisible();
  await expect(none).toBeDisabled();
  await page.keyboard.press('Shift+N');
  await page.getByRole('button', { name: '마스크 다시 불러오기' }).click();
  await expect(page.getByText(/칠한 종류: 긁힘/)).toBeVisible();
  await expect(none).toBeDisabled();
  const unpause = await pauseMask(page);
  try {
    await page.getByRole('button', { name: /^blob-1.png/ }).click();
    await expect(mask(page)).toHaveAttribute('aria-busy', 'true');
  } finally {
    unpause();
  }
  await expect(none).toBeEnabled();
  const unlock = await pauseMask(page);
  try {
    await page.getByRole('button', { name: /^blob-0.png/ }).click();
    await expect(mask(page)).toHaveAttribute('aria-busy', 'true');
    await expect(none).toBeDisabled();
    await page.keyboard.press('Shift+N');
    await expect(
      page.getByText('사진과 마스크를 불러온 뒤 불량을 확인하십시오.').first(),
    ).toBeVisible();
  } finally {
    unlock();
  }
  await expect(page.getByText(/칠한 종류: 긁힘/)).toBeVisible();
  expect(await photosOf(id)).toEqual(saved);
});

for (const task of ['segmentation', 'detection'] as const) {
  test(`${task}: 휠을 내려도 사진 이름과 사진 추가·이동 단추가 머리글에 가려지지 않는다`, async ({
    page,
  }) => {
    const { id } = await api<{ id: string }>('/projects', { task, name: '편집기 높이' });
    await api(`/projects/${id}/labels`, { name: '긁힘' });
    await upload(id, [{ name: 'part.png', buffer: blobPhoto(6).buffer }]);
    await page.goto(`/p/${id}/data`);
    await expect(page.locator('.det-main .zs-viewport')).toBeVisible();
    for (const [width, height] of [
      [1366, 768],
      [1920, 1080],
    ] as const) {
      await page.setViewportSize({ width, height });
      await expect
        .poll(() => page.evaluate(() => document.documentElement.scrollHeight - innerHeight))
        .toBeLessThanOrEqual(1);
      await page.mouse.move(12, 180);
      await page.mouse.wheel(0, 500);
      await expect(page.locator('.det-add')).toBeInViewport({ ratio: 1 });
      await expect(page.locator('.det-main > .navrow:not(.det-add)')).toBeInViewport({ ratio: 1 });
      await expect(page.locator('.editor-file')).toHaveText('part.png');
      await expect(page.locator('.editor-file')).toBeInViewport({ ratio: 1 });
    }
  });

  test(`${task}: 편집할 사진이 열리지 않으면 확인을 막고 그 사진을 다시 연다`, async ({ page }) => {
    const { id } = await api<{ id: string }>('/projects', { task, name: '사진 다시 열기' });
    await upload(id, [{ name: 'part.png', buffer: blobPhoto(6).buffer }]);
    const saved = await photosOf(id);
    await page.route('**/original', (route) => route.abort('connectionreset'), { times: 1 });
    await page.goto(`/p/${id}/data`);
    const retry = page.getByRole('button', { name: '사진 다시 불러오기' });
    await expect(retry).toBeVisible();
    const none = page.getByRole('button', {
      name: task === 'detection' ? '불량 없음' : '불량 없음으로 저장',
      exact: true,
    });
    await expect(none).toBeDisabled();
    await page.keyboard.press('Shift+N');
    await retry.click();
    await expect(none).toBeEnabled();
    await expect(retry).toHaveCount(0);
    expect(await photosOf(id)).toEqual(saved);
  });
}

test('저장한 마스크도 되돌리기로 서버에서 이전 상태로 돌아가고 다시 실행으로 돌아온다', async ({
  page,
}) => {
  test.setTimeout(120_000);
  const id = await segmentation('저장 되돌리기');
  await page.goto(`/p/${id}/data`);
  await expect(mask(page)).toHaveAttribute('aria-busy', 'false', { timeout: 20_000 });
  const examples = page.locator('.draft-examples');
  await expect(examples).toContainText('지금은 0장입니다.');
  await paint(page, [0.2, 0.3], [0.6, 0.5]);
  await expect(examples).toContainText('지금은 0장입니다.');
  await page.getByRole('button', { name: '저장', exact: true }).click();
  await expect(page.getByText(/저장 전/)).toHaveCount(0);
  await expect.poll(async () => (await photosOf(id))[0]!.maskClasses ?? []).toEqual(['긁힘']);
  // 저장만으로는 확인한 사진이 되지 않는다. 확인하면 다음 사진이 열리므로 돌아온다.
  await expect(examples).toContainText('지금은 0장입니다.');
  await page.waitForTimeout(500); // 사진이 나온 뒤 0.4초가 지나 시작한 누름만 센다
  await page.getByRole('button', { name: '사진 확인 완료', exact: true }).click();
  await expect(page.locator('.nav-pos')).toHaveText('2 / 2');
  await page.keyboard.press('[');
  await expect(page.locator('.nav-pos')).toHaveText('1 / 2');
  await expect(mask(page)).toHaveAttribute('aria-busy', 'false');
  await expect(examples).toContainText('지금은 1장입니다.');
  // 저장한 뒤에도 되돌릴 수 있다 (서버의 마스크를 저장 전 상태로 되돌린다)
  await expect(undo(page)).toBeEnabled();
  await expect(undo(page)).toHaveAttribute('title', /1단계 남음/);
  await undo(page).click();
  await expect.poll(async () => (await photosOf(id))[0]!.maskClasses ?? []).toEqual([]);
  await expect(examples).toContainText('지금은 0장입니다.');
  await expect(redo(page)).toBeEnabled();
  await page.keyboard.press('Control+Shift+z');
  await expect.poll(async () => (await photosOf(id))[0]!.maskClasses ?? []).toEqual(['긁힘']);
  await expect(examples).toContainText('지금은 1장입니다.');
});

test('박스 편집기: 되돌리기 단추가 남은 단계를 알려 주고, 할 것이 없으면 누를 수 없다', async ({
  page,
}) => {
  test.setTimeout(120_000);
  const { id } = await api<{ id: string }>('/projects', { task: 'detection', name: '박스 기록' });
  await api(`/projects/${id}/labels`, { name: '긁힘' });
  await upload(id, [{ name: 'blob.png', buffer: blobPhoto(4).buffer }]);
  await page.goto(`/p/${id}/data`);
  const boxes = page.locator('.stage button.box:not(.proposal)');
  const examples = page.locator('.draft-examples');
  await expect(examples).toContainText('지금은 0장입니다.');
  await expect(undo(page)).toBeDisabled();
  await expect(redo(page)).toBeDisabled();
  for (let i = 0; i < 3; i++) {
    await page.getByRole('button', { name: '+ 박스 추가', exact: true }).click();
    await page.keyboard.press('Enter');
    await expect(boxes).toHaveCount(i + 1);
  }
  await expect(undo(page)).toHaveAttribute('title', /3단계 남음/);
  await expect(page.locator('.save-line')).toContainText('저장됨');
  await expect(examples).toContainText('지금은 0장입니다.');
  await page.keyboard.press('c');
  await expect(examples).toContainText('지금은 1장입니다.');
  await expect(page.getByRole('button', { name: '불량 없음', exact: true })).toBeDisabled();
  await page.keyboard.press('Shift+N');
  await expect(page.getByText(/박스가 있는 사진은 불량 없음으로 확인할 수 없습니다/)).toBeVisible();
  await expect(boxes).toHaveCount(3);
  expect((await photosOf(id))[0]!.boxes).toHaveLength(3);
  await undo(page).click();
  await page.keyboard.press('Control+z');
  await expect(boxes).toHaveCount(1);
  await expect(redo(page)).toHaveAttribute('title', /2단계 남음/);
  await redo(page).click();
  await expect(boxes).toHaveCount(2);
  await undo(page).click();
  await undo(page).click();
  await expect(boxes).toHaveCount(0);
  await expect(undo(page)).toBeDisabled();
  await expect(page.locator('.save-line')).toContainText('저장됨');
  await expect.poll(async () => (await photosOf(id))[0]!.boxes?.length ?? 0).toBe(0);
  await expect(examples).toContainText('지금은 0장입니다.');

  // O로 박스를 숨겨도 사진 칸 크기가 그대로다 (안내는 사진 위에 겹친다)
  const view = page.locator('.det-main .zs-viewport');
  const before = (await view.boundingBox())!;
  await page.locator('h1').click();
  await page.keyboard.press('o');
  await expect(page.locator('.zs-notice')).toContainText('숨겼습니다');
  expect((await view.boundingBox())!.height).toBe(before.height);
  await page.keyboard.press('o');
  await expect(page.locator('.zs-notice')).toHaveCount(0);
  expect((await view.boundingBox())!.height).toBe(before.height);
});

for (const task of ['detection', 'segmentation'] as const) {
  test(`${task} 편집기의 현재 사진은 검수 완료와 다른 표시를 쓴다`, async ({ page }) => {
    const { id } = await api<{ id: string }>('/projects', {
      task,
      name: '현재 사진과 검수 ' + task,
    });
    await upload(
      id,
      [0, 1].map((i) => ({ name: `part-${i}.png`, buffer: blobPhoto(i + 3).buffer })),
    );
    await page.goto(`/p/${id}/data`);
    const first = page.locator('.strip .thumb').first();
    const current = page.locator('.strip .thumb[aria-current="true"]');
    await expect(current).toContainText('현재');
    await expect(current.locator('.tick,.flag')).toHaveCount(0);
    // 옆줄의 작은 사진이 먼저 뜬다. 편집 사진에서 실제로 본 면적이 생길 때까지 기다린다.
    await expect
      .poll(async () => Number(await page.locator('.zs').getAttribute('data-share-seen')))
      .toBeGreaterThan(0);
    await page
      .getByRole('button', {
        name: task === 'segmentation' ? '불량 없음으로 저장' : '불량 없음',
        exact: true,
      })
      .click();
    await expect(first.locator('.flag')).toBeVisible();
    await first.click();
    await expect(first).toHaveAttribute('aria-current', 'true');
    await expect(first).toContainText('현재');
    await expect(first.locator('.tick')).toHaveCount(0);
    await expect(first.locator('.flag svg')).toHaveCount(1);
  });
}

test('마스크를 놓자마자 저장해도 마지막 획까지 저장되고, 확인은 C로 한다', async ({ page }) => {
  const id = await segmentation('즉시 저장');
  await page.goto(`/p/${id}/data`);
  const area = mask(page);
  await expect(area).toHaveAttribute('aria-busy', 'false', { timeout: 20_000 });
  const box = (await area.boundingBox())!;
  await page.mouse.move(box.x + box.width * 0.3, box.y + box.height * 0.5);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * 0.55, box.y + box.height * 0.5, { steps: 12 });
  // 그리는 중에는 기존 마스크를 확인한 것으로 보내지 않는다.
  await expect(page.getByText(/칠한 종류: 긁힘/)).toBeVisible();
  const put = page.waitForRequest((r) => r.method() === 'PUT' && r.url().endsWith('/mask'));
  await page.mouse.up();
  await page.keyboard.press('Control+s');
  expect((await put).postDataJSON().strokes).toHaveLength(1);
  await expect.poll(async () => (await photosOf(id))[0]!.maskClasses).toEqual(['긁힘']);
  await expect(page.locator('.save-line')).toContainText('저장됨');
  expect((await photosOf(id)).some((p) => p.reviewed)).toBe(false);
  await page.waitForTimeout(500); // 사진이 나온 뒤 0.4초가 지나 시작한 누름만 센다
  await page.keyboard.press('c');
  await expect
    .poll(async () => (await photosOf(id)).find((p) => p.reviewed)?.maskClasses)
    .toEqual(['긁힘']);
  await expect(page.getByText('2 / 2', { exact: true }).first()).toBeVisible();
  await expect(page.locator('.save-line')).toContainText('칠한 뒤 사진을 넘기거나');
});

test('마스크를 그리는 중에는 확인하지 않고 저장을 시작하면 다음 획을 받지 않는다', async ({
  page,
}) => {
  const id = await segmentation('진행 중인 획');
  await page.goto(`/p/${id}/data`);
  const area = mask(page);
  await expect(area).toHaveAttribute('aria-busy', 'false', { timeout: 20_000 });
  const box = (await area.boundingBox())!;
  await page.mouse.move(box.x + box.width * 0.3, box.y + box.height * 0.5);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * 0.55, box.y + box.height * 0.5, { steps: 12 });
  await expect(page.getByText(/칠한 종류: 긁힘/)).toBeVisible();
  try {
    await page.keyboard.press('Control+s');
    await expect(
      page.getByText('그리고 있는 획이나 도형을 마친 뒤 다시 시도하십시오.'),
    ).toBeVisible();
    await page.keyboard.press(']');
    await expect(page.getByText('1 / 2', { exact: true }).first()).toBeVisible();
    expect((await photosOf(id)).filter((p) => p.reviewed)).toHaveLength(0);
  } finally {
    await page.mouse.up();
  }
  await expect(page.getByText('저장 전 1획')).toBeVisible();
  let release!: () => void;
  const delayed = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route('**/mask', async (route) => {
    if (route.request().method() === 'GET') await delayed;
    await route.continue();
  });
  await page.keyboard.press('Control+s');
  try {
    await expect(page.locator('.save-line')).toContainText('저장 중');
    await expect(undo(page)).toBeDisabled();
    await paint(page, [0.3, 0.7], [0.6, 0.7]);
    await expect(page.getByText('저장 전 1획')).toBeVisible();
    await expect(page.getByText('저장 전 2획')).toHaveCount(0);
  } finally {
    release();
  }
  await expect.poll(async () => (await photosOf(id))[0]!.maskClasses).toEqual(['긁힘']);
  await expect(page.locator('.save-line')).toContainText('저장됨');
  expect((await photosOf(id)).some((p) => p.reviewed)).toBe(false);
  await page.waitForTimeout(500); // 사진이 나온 뒤 0.4초가 지나 시작한 누름만 센다
  await page.keyboard.press('c');
  await expect
    .poll(async () => (await photosOf(id)).find((p) => p.reviewed)?.maskClasses)
    .toEqual(['긁힘']);
});

async function maskInk(page: Page) {
  return mask(page)
    .locator('canvas.mask-paint')
    .evaluate(async (canvas: HTMLCanvasElement) => {
      await new Promise<void>((resolve) =>
        requestAnimationFrame(() => requestAnimationFrame(() => resolve())),
      );
      const { width, height } = canvas;
      const pixels = canvas.getContext('2d')!.getImageData(0, 0, width, height).data;
      const ids: number[] = [];
      for (let i = 3; i < pixels.length; i += 4) if (pixels[i]) ids.push((i - 3) / 4);
      return ids;
    });
}

for (const shape of ['브러시', '다각형'] as const) {
  test(`${shape === '브러시' ? '브러시로' : '다각형으로'} 칠한 모든 픽셀이 저장하고 다시 열어도 같다`, async ({
    page,
  }) => {
    const id = await segmentation('그린 그대로 ' + shape);
    await page.goto(`/p/${id}/data`);
    const area = mask(page);
    await expect(area).toHaveAttribute('aria-busy', 'false', { timeout: 20_000 });
    if (shape === '브러시') {
      await paint(page, [0.23, 0.34], [0.71, 0.65]);
    } else {
      await area.focus();
      await page.keyboard.press('p');
      const box = (await area.boundingBox())!;
      for (const [x, y] of [
        [0.22, 0.21],
        [0.7, 0.33],
        [0.58, 0.8],
        [0.35, 0.56],
      ] as const)
        await page.mouse.click(box.x + box.width * x, box.y + box.height * y);
      await page.keyboard.press('Enter');
    }
    await expect(page.getByText('저장 전 1획')).toBeVisible();
    const before = await maskInk(page);
    expect(before.length).toBeGreaterThan(100);
    await page.keyboard.press('Control+s');
    await expect(page.locator('.save-line')).toContainText('저장됨');
    const after = await maskInk(page);
    const old = new Set(before);
    const saved = new Set(after);
    expect({
      lost: before.filter((i) => !saved.has(i)).length,
      added: after.filter((i) => !old.has(i)).length,
    }).toEqual({ lost: 0, added: 0 });
    await page.reload();
    await expect(area).toHaveAttribute('aria-busy', 'false');
    await page.keyboard.press('[');
    await expect(page.getByText('1 / 2', { exact: true }).first()).toBeVisible();
    await expect(area).toHaveAttribute('aria-busy', 'false');
    await expect.poll(async () => (await maskInk(page)).length).toBe(before.length);
    expect(await maskInk(page)).toEqual(before);
  });
}

for (const format of ['마스크 PNG', 'LabelMe JSON']) {
  test(`${format}: 화면과 다른 차례의 마스크는 내려받지 않고 다시 연다`, async ({ page }) => {
    const id = await segmentation('마스크 내려받기');
    await api(`/projects/${id}/labels`, { name: '찍힘' });
    await page.goto(`/p/${id}/data`);
    await expect(mask(page)).toHaveAttribute('aria-busy', 'false', { timeout: 20_000 });
    await paint(page, [0.2, 0.3], [0.6, 0.5]);
    await page.waitForTimeout(500); // 사진이 나온 뒤 0.4초가 지나 시작한 누름만 센다
    // 확인한 사진만 내려받는다. C로 확인하면 다음 사진이 열리므로 돌아온다.
    await page.keyboard.press('c');
    await expect(page.locator('.nav-pos')).toHaveText('2 / 2');
    await page.keyboard.press('[');
    await expect(page.locator('.nav-pos')).toHaveText('1 / 2');
    const download = page.getByRole('button', { name: format, exact: true });
    await expect(download).toBeEnabled();
    const photo = (await photosOf(id))[0]!;
    expect(photo.maskClasses).toEqual(['긁힘']);
    await api(
      `/projects/${id}/photos/${photo.id}/mask`,
      {
        revision: photo.revision,
        reviewed: true,
        base: 'current',
        strokes: [{ kind: 'brush', cls: '찍힘', points: [[20, 20]], diameter: 4 }],
      },
      'PUT',
    );
    const names: string[] = [];
    page.on('download', (d) => names.push(d.suggestedFilename()));
    await download.click();
    const reload = page.getByRole('button', { name: '마스크 다시 불러오기' });
    await expect(reload).toBeVisible();
    await expect(download).toBeDisabled();
    expect(names).toEqual([]);
    await reload.click();
    await expect(page.getByText(/칠한 종류: .*찍힘/)).toBeVisible();
    await download.click();
    await expect(page.getByText(/파일 내려받기를 시작했습니다/)).toBeVisible();
    await expect
      .poll(() => names)
      .toEqual([format === '마스크 PNG' ? 'blob-0.mask.png' : 'blob-0.json']);
  });
}

async function openTwoPhotos(page: Page, name: string) {
  const { id } = await api<{ id: string }>('/projects', { task: 'detection', name });
  await api(`/projects/${id}/labels`, { name: '긁힘' });
  await upload(
    id,
    [0, 1].map((i) => ({ name: `part-${i}.png`, buffer: blobPhoto(i + 3).buffer })),
  );
  await page.goto(`/p/${id}/data`);
  await expect(page.getByRole('button', { name: '불량 없음', exact: true })).toBeEnabled();
  await expect(page.locator('.stage')).toHaveAttribute('aria-busy', 'false');
  await waitForMarks(page); // 사진이 나온 뒤 0.4초가 지나 시작한 누름만 센다
  await waitForSeen(page);
  return id;
}

test('박스 저장 실패 시 불량 없음은 현재 사진에 남고 다른 사진에 저장 시각이 붙지 않는다', async ({
  page,
}) => {
  const id = await openTwoPhotos(page, '확인 실패');
  const current = page.locator('.strip [aria-current="true"]');
  const first = await current.getAttribute('aria-label');
  await page.route('**/annotation', (r) => r.abort('connectionreset'), { times: 1 });
  await page.keyboard.press('Shift+N');
  await expect(page.getByRole('button', { name: '다시 저장' })).toBeVisible();
  await expect(current).toHaveAttribute('aria-label', first!);
  await expect(page.locator('.footbar')).toContainText('불량 없음으로 저장하지 못한 사진');
  expect((await photosOf(id)).some((p) => p.reviewed)).toBe(false);
  await page.getByRole('button', { name: '다시 저장' }).click();
  await expect(page.locator('.save-line')).toContainText('저장됨');
  await page.keyboard.press(']');
  await expect(page.locator('.nav-pos')).toHaveText('2 / 2');
  await expect(page.locator('.save-line')).not.toContainText('저장됨');
  expect((await photosOf(id)).filter((p) => p.reviewed).map((p) => p.name)).toEqual([first]);
});

test('다른 사진에서 충돌이 나도 보류된 박스가 다른 사람의 박스를 덮어쓰지 않는다', async ({
  page,
}) => {
  const id = await openTwoPhotos(page, '다른 사진 동시 편집');
  const first = await page.locator('.strip [aria-current="true"]').getAttribute('aria-label');
  const add = page.getByRole('button', { name: '+ 박스 추가', exact: true });
  await page.route('**/annotation', (r) => r.abort('connectionreset'), { times: 1 });
  await add.click();
  await page.keyboard.press('Enter');
  await page.keyboard.press(']');
  await expect(page.locator('.nav-pos')).toHaveText('2 / 2');
  await expect(page.locator('.save-line')).toContainText(first!);
  const photos = await photosOf(id);
  for (const photo of photos) {
    await api(
      `/projects/${id}/photos/${photo.id}/annotation`,
      {
        revision: photo.revision,
        reviewed: true,
        boxes: [{ id: 'another', cls: '긁힘', x: 15, y: 25, w: 30, h: 31 }],
      },
      'PUT',
    );
  }
  await add.click();
  await page.keyboard.press('Enter');
  await expect(page.locator('.save-line')).toContainText('최신 박스를 불러왔습니다');
  await page.keyboard.press('[');
  await expect(page.locator('.nav-pos')).toHaveText('1 / 2');
  await expect(page.locator('.save-line')).toContainText('최신 박스를 불러왔습니다');
  await expect(undo(page)).toBeDisabled();
  await page.keyboard.press(']');
  await expect(page.locator('.nav-pos')).toHaveText('2 / 2');
  await expect(page.locator('.save-line')).not.toContainText('저장 중');
  expect((await photosOf(id)).map((p) => p.boxes?.[0]?.x)).toEqual([15, 15]);
  await page.keyboard.press('[');
  await expect(page.locator('.save-line')).toContainText(first!);
  await expect(page.locator('.save-line')).toContainText('최신 박스를 불러왔습니다');
  await expect(page.locator('.save-line button')).not.toHaveText('다시 저장');
  await expect(undo(page)).toBeDisabled();
});

test('앞선 사진의 박스 저장 오류는 다음 사진을 저장한 뒤에도 재시도할 수 있다', async ({
  page,
}) => {
  const id = await openTwoPhotos(page, '오류 보존');
  const first = await page.locator('.strip [aria-current="true"]').getAttribute('aria-label');
  const add = page.getByRole('button', { name: '+ 박스 추가', exact: true });
  await page.route('**/annotation', (r) => r.abort('connectionreset'), { times: 1 });
  await add.click();
  await page.keyboard.press('Enter');
  await page.keyboard.press(']');
  await expect(page.locator('.nav-pos')).toHaveText('2 / 2');
  await expect(page.locator('.save-line')).toContainText(first!);
  await add.click();
  await page.keyboard.press('Enter');
  const stored = async () => (await photosOf(id)).filter((p) => p.boxes?.length === 1).length;
  await expect.poll(stored).toBe(1);
  await expect(page.locator('.save-line')).toContainText(first!);
  await page.getByRole('button', { name: '다시 저장' }).click();
  await expect.poll(stored).toBe(2);
  await expect(page.locator('.save-line.error')).toHaveCount(0);
  const checked = async () => (await photosOf(id)).filter((p) => p.reviewed).length;
  expect(await checked()).toBe(0);
  await page.keyboard.press('c');
  await expect.poll(checked).toBe(1);
  await page.getByRole('button', { name: new RegExp('^' + first!) }).click();
  await expect(page.locator('.nav-pos')).toHaveText('1 / 2');
  await expect(page.locator('.stage')).toHaveAttribute('aria-busy', 'false');
  await page.waitForTimeout(500); // 사진이 나온 뒤 0.4초가 지나 시작한 누름만 센다
  await page.keyboard.press('c');
  await expect.poll(checked).toBe(2);
});

test('원본을 받기 전에 목록에서 편집할 박스를 고를 수 없다', async ({ page }) => {
  const id = await openTwoPhotos(page, '박스 편집 준비');
  await page.getByRole('button', { name: '+ 박스 추가', exact: true }).click();
  await page.keyboard.press('Enter');
  await expect(page.locator('.save-line')).toContainText('저장됨');
  const saved = await photosOf(id);
  const first = saved.find((p) => p.boxes?.length)!;
  let unlock!: () => void;
  const wait = new Promise<void>((resolve) => {
    unlock = resolve;
  });
  await page.route('**/original', async (r) => {
    await wait;
    await r.continue();
  });
  const stage = page.getByRole('group', { name: /마우스로 드래그/ });
  const item = page.locator('.boxlist button[data-key^="bs-"]').first();
  const box = stage.locator('button.box').first();
  try {
    await page.reload({ waitUntil: 'domcontentloaded' });
    await page.locator('.strip [aria-label^="' + first.name + '"]').click();
    await expect(stage).toHaveAttribute('aria-busy', 'true');
    await expect(item).toBeDisabled();
    await expect(box).toBeDisabled();
  } finally {
    unlock();
  }
  await item.click();
  await expect(box).toBeFocused();
  expect(await photosOf(id)).toEqual(saved);
});

test('마지막 박스를 지우거나 되돌리면 불량 없음 확인 전까지 미확인이다', async ({ page }) => {
  const id = await openTwoPhotos(page, '마지막 박스 확인');
  const saved = page.locator('.save-line');
  const add = page.getByRole('button', { name: '+ 박스 추가', exact: true });
  for (const key of ['Delete', 'Control+z']) {
    await add.click();
    await page.keyboard.press('Enter');
    await expect(saved).toContainText('저장됨');
    // 방금 추가한 박스는 클릭해 고른 뒤에 Delete로 지운다.
    if (key === 'Delete') await page.locator('.stage button.box').click();
    await page.keyboard.press(key);
    await expect(page.locator('.stage button.box')).toHaveCount(0);
    await expect(saved).toContainText('저장됨');
    expect((await photosOf(id)).some((photo) => photo.reviewed)).toBe(false);
    await expect(page.locator('.strip .flag')).toHaveCount(0);
  }
  await page.keyboard.press('Shift+N');
  await expect(page.locator('.nav-pos')).toHaveText('2 / 2');
  expect((await photosOf(id)).filter((photo) => photo.reviewed)).toHaveLength(1);
});

test('마지막 영역을 지운 뒤 다음 사진으로 넘어가도 불량 없음 확인 전까지 미확인이다', async ({
  page,
}) => {
  const id = await segmentation('마지막 영역 확인');
  await page.goto(`/p/${id}/data`);
  await expect(mask(page)).toHaveAttribute('aria-busy', 'false');
  await paint(page, [0.2, 0.3], [0.3, 0.3]);
  await page.keyboard.press('Control+s');
  await expect(page.locator('.save-line')).toContainText('저장됨');
  await page.getByRole('radio', { name: /지우개/ }).check();
  await paint(page, [0.2, 0.3], [0.3, 0.3]);
  await page.keyboard.press(']');
  await expect(page.locator('.nav-pos')).toHaveText('2 / 2');
  expect((await photosOf(id)).some((photo) => photo.reviewed)).toBe(false);
  await expect(page.locator('.strip .flag')).toHaveCount(0);
  await page.keyboard.press('[');
  await expect(mask(page)).toHaveAttribute('aria-busy', 'false');
  await page.waitForTimeout(500); // 사진이 나온 뒤 0.4초가 지나 시작한 누름만 센다
  await page.getByRole('button', { name: '불량 없음으로 저장' }).click();
  await expect(page.locator('.nav-pos')).toHaveText('2 / 2');
  expect((await photosOf(id)).filter((photo) => photo.reviewed)).toHaveLength(1);
});

for (const task of ['detection', 'segmentation'] as const) {
  test(`${task} 미확인만에서 확인하면 현재 사진과 다음 미확인 사진을 구분한다`, async ({
    page,
  }) => {
    if (task === 'detection') await openTwoPhotos(page, '미확인 박스 목록');
    else {
      const id = await segmentation('미확인 마스크 목록');
      await page.goto(`/p/${id}/data`);
      await expect(mask(page)).toHaveAttribute('aria-busy', 'false');
      await page.waitForTimeout(500); // 사진이 나온 뒤 0.4초가 지나 시작한 누름만 센다
    }
    await page.getByRole('button', { name: '미확인만', exact: true }).click();
    const next = page.getByRole('button', { name: '다음 미확인 사진', exact: true });
    await expect(next).toHaveCount(0);
    if (task === 'detection') {
      await page.getByRole('button', { name: '+ 박스 추가', exact: true }).click();
      await page.keyboard.press('Enter');
    } else {
      await paint(page, [0.2, 0.3], [0.3, 0.3]);
      await page.keyboard.press('Control+s');
    }
    await expect(page.locator('.save-line')).toContainText('저장됨');
    await expect(page.locator('.nav-pos')).toHaveText('1 / 2');
    await expect(page.getByText('현재 사진 확인됨', { exact: true })).toHaveCount(0);
    // 저장은 확인이 아니다. C로 확인하면 다음 미확인 사진이 열리고, 확인한 사진은 목록에서 빠진다.
    await page.keyboard.press('c');
    await expect(page.locator('.nav-pos')).toHaveText('2 / 2');
    await expect(page.locator('.strip .flag')).toHaveCount(0);
    await expect(page.locator('.strip [aria-pressed="true"]')).toHaveCount(1);
    await expect(next).toHaveCount(0);
    const shown = task === 'detection' ? page.locator('.stage') : mask(page);
    await expect(shown).toHaveAttribute('aria-busy', 'false');
    await page.waitForTimeout(500); // 사진이 나온 뒤 0.4초가 지나 시작한 누름만 센다
    await page.getByRole('button', { name: /^불량 없음/ }).click();
    await expect(page.getByText('확인하지 않은 사진이 없습니다.')).toBeVisible();
    await expect(next).toHaveCount(0);
  });
}

/** 두 장을 서로 다른 쪽으로 요청한다. 사진, 판, 다음 쪽 주소는 모두 서버가 정한다. */
async function splitEditorPages(page: Page, interrupt = false) {
  await page.route('**/photos?limit=500*', async (route) => {
    const url = new URL(route.request().url());
    if (interrupt && url.searchParams.has('cursor')) return route.abort('connectionreset');
    url.searchParams.set('limit', '1');
    await route.continue({ url: url.href });
  });
  return (failed: boolean) => {
    interrupt = failed;
  };
}

for (const task of ['박스', '마스크']) {
  test(`${task} 저장 충돌 후 해당 사진까지 읽지 못하면 편집을 막고 다시 읽는다`, async ({
    page,
  }) => {
    const blockNext = await splitEditorPages(page);
    const box = task === '박스';
    const id = box
      ? await openTwoPhotos(page, '두 번째 쪽 박스')
      : await segmentation('두 번째 쪽 마스크');
    if (!box) await page.goto(`/p/${id}/data`);
    const next = page.getByRole('button', { name: /다음 사진/ });
    await expect(next).toBeEnabled();
    await next.click();
    await expect(page.locator('.nav-pos')).toHaveText('2 / 2');
    const addBox = page.getByRole('button', { name: '+ 박스 추가', exact: true });
    if (box) await expect(addBox).toBeEnabled();
    else {
      await expect(mask(page)).toHaveAttribute('aria-busy', 'false');
      await paint(page, [0.2, 0.3], [0.6, 0.5]);
      await expect(page.getByText('저장 전 1획')).toBeVisible();
    }
    const photo = (await photosOf(id))[1]!;
    await api(
      `/projects/${id}/photos/${photo.id}/${box ? 'annotation' : 'mask'}`,
      {
        revision: photo.revision,
        reviewed: true,
        ...(box
          ? { boxes: [{ id: 'prior', cls: '긁힘', x: 15, y: 25, w: 30, h: 31 }] }
          : {
              base: 'current',
              strokes: [{ kind: 'brush', cls: '긁힘', points: [[20, 20]], diameter: 4 }],
            }),
      },
      'PUT',
    );
    blockNext(true);
    if (box) {
      await addBox.click();
      await page.keyboard.press('Enter');
    } else await page.keyboard.press('Control+s');
    const alert = page.locator('.save-line[role=alert]');
    await expect(alert).toContainText(
      box ? '최신 박스를 불러오지 못했습니다' : '최신 마스크를 불러오지 못했습니다',
    );
    await expect(
      box ? addBox : page.getByRole('button', { name: '저장', exact: true }),
    ).toBeDisabled();
    if (box) await expect(page.getByText(/이 사진의 박스 0개/)).toHaveCount(0);
    else await expect(alert).toContainText('저장 여부를 확인하려면 다시 불러오십시오');
    blockNext(false);
    await alert.getByRole('button', { name: '다시 불러오기', exact: true }).click();
    await expect(page.locator('.nav-pos')).toHaveText('2 / 2');
    await expect(page.getByText(box ? /이 사진의 박스 1개/ : /칠한 종류: 긁힘/)).toBeVisible();
    await expect(alert).toHaveCount(0);
    expect((await photosOf(id))[1]!.revision).toBe(photo.revision + 1);
  });
}

test('사진 목록 다음 쪽이 끊기면 실제 받은 수와 다시 받기를 표시한다', async ({ page }) => {
  const blockNext = await splitEditorPages(page, true);
  await openTwoPhotos(page, '끊긴 목록');
  const alert = page.locator('.strip-tools [role=alert]');
  await expect(alert).toContainText('1 / 2장', { timeout: 15000 });
  await expect(page.getByText(/사진 목록을 받는 중/)).toHaveCount(0);
  blockNext(false);
  await alert.getByRole('button', { name: '목록 다시 받기' }).click();
  await expect(alert).toHaveCount(0);
  await page.getByRole('button', { name: /다음 사진/ }).click();
  await expect(page.locator('.nav-pos')).toHaveText('2 / 2');
});

test('사진 찾기에서 저장에 실패한 박스를 잃지 않고 다시 저장할 수 있다', async ({ page }) => {
  const id = await openTwoPhotos(page, '검색 전 박스 저장');
  await page.getByRole('button', { name: '사진 찾기' }).click();
  const search = page.getByRole('searchbox', { name: '사진 이름 검색' });
  await search.fill('part');
  await expect(page.locator('.strip-organize')).toContainText('조건에 맞는 사진 2장만 보입니다.');
  // 촬영일 칸은 촬영일이 있는 사진에만 나온다. 늘 있는 가져온 날짜로 날짜 칸을 본다.
  const bar = page.getByRole('region', { name: '자료 정리' });
  await bar.getByRole('button', { name: '조건 더 보기' }).click();
  const added = bar.getByLabel('가져온 날짜 시작', { exact: true });
  await expect(added).toBeEnabled();
  await page.route('**/annotation', (r) => r.abort('connectionreset'), { times: 1 });
  await page.getByRole('button', { name: '+ 박스 추가', exact: true }).click();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('button', { name: '다시 저장' })).toBeVisible();
  await expect(search).toBeDisabled();
  await expect(added).toBeDisabled();
  // 다른 사진으로 옮겨 갈 수 있는 조건은 하나도 쓸 수 없다
  await expect(bar.locator(':is(input, select, button):enabled')).toHaveCount(0);
  await expect(
    page.locator('.strip-organize').getByRole('button', { name: '조건 지우기' }),
  ).toBeDisabled();
  await expect(page.locator('.stage button.box')).toHaveCount(1);
  await page.getByRole('button', { name: '다시 저장' }).click();
  await expect(search).toBeEnabled();
  expect((await photosOf(id)).filter((p) => p.boxes?.length === 1)).toHaveLength(1);
  await search.fill('일치하지 않음');
  await expect(page.getByText('조건에 맞는 사진이 없습니다.', { exact: false })).toBeVisible();
  await search.fill('part');
  await expect(page.locator('.strip-organize')).toContainText('조건에 맞는 사진 2장만 보입니다.');
});
test('사진 찾기는 마지막 마스크 획을 저장하거나 되돌린 뒤에 다시 열린다', async ({ page }) => {
  const id = await segmentation('검색 전 마스크 저장');
  await page.goto(`/p/${id}/data`);
  await page.getByRole('button', { name: '사진 찾기' }).click();
  const search = page.getByRole('searchbox', { name: '사진 이름 검색' });
  await expect(search).toBeEnabled();
  await expect(mask(page)).toHaveAttribute('aria-busy', 'false');
  await paint(page, [0.2, 0.2], [0.4, 0.3]);
  await paint(page, [0.4, 0.5], [0.6, 0.6]);
  await expect(page.getByText('저장 전 2획')).toBeVisible();
  await expect(search).toBeDisabled();
  await undo(page).click();
  await expect(search).toBeDisabled();
  await undo(page).click();
  await expect(search).toBeEnabled();
  await redo(page).click();
  await redo(page).click();
  await expect(page.getByText('저장 전 2획')).toBeVisible();
  await expect(search).toBeDisabled();
  await page.getByRole('button', { name: '저장', exact: true }).click();
  await expect(search).toBeEnabled();
  expect((await photosOf(id)).filter((p) => p.maskClasses?.includes('긁힘'))).toHaveLength(1);
  await search.fill('일치하지 않음');
  await expect(page.getByText('조건에 맞는 사진이 없습니다.', { exact: false })).toBeVisible();
});

test('마스크를 되돌린 직후 이동하면 마지막 획까지 확인한 복구본만 남긴다', async ({ page }) => {
  const id = await segmentation('마스크 복구 전 이동');
  const path = `/p/${id}/data`;
  await page.goto(path);
  await expect(mask(page)).toHaveAttribute('aria-busy', 'false');
  await paint(page, [0.2, 0.3], [0.5, 0.3]);
  await paint(page, [0.2, 0.6], [0.5, 0.6]);
  await expect(page.getByText('저장 전 2획')).toBeVisible();
  const home = page
    .getByRole('navigation', { name: '진행 단계' })
    .getByRole('button', { name: '오늘' });
  await home.click();
  const confirm = page.getByRole('alertdialog');
  await expect(confirm).toContainText('2획');
  await confirm.getByRole('button', { name: '편집 계속' }).click();
  await expect(page.getByText('저장 전 2획')).toBeVisible();
  await undo(page).click();
  await home.click();
  await expect(confirm).toContainText('1획');
  await confirm.getByRole('button', { name: '복구본 남기고 이동' }).click();
  await expect(page).toHaveURL(/\/$/);
  expect((await photosOf(id)).some((p) => p.reviewed)).toBe(false);
  await page.goto(path);
  await expect(recovery(page)).toContainText('획 1개');
  await recovery(page).getByRole('button', { name: '획 복원' }).click();
  await expect(page.getByText('저장 전 1획')).toBeVisible();
  await undo(page).click();
  await home.click();
  await expect(page).toHaveURL(/\/$/);
  await page.goto(path);
  await expect(mask(page)).toHaveAttribute('aria-busy', 'false');
  await expect(recovery(page)).toHaveCount(0);
});

test('다른 사진에 남긴 마스크 복구본을 첫 사진과 두 학습 화면에서 찾아 연다', async ({ page }) => {
  const id = await segmentation('뒤쪽 사진의 복구본');
  const path = `/p/${id}`;
  const open = page.getByRole('button', { name: '복구할 사진 열기' });
  const file = page.locator('.editor-file');
  await page.goto(path + '/data');
  await expect(mask(page)).toHaveAttribute('aria-busy', 'false');
  const first = await file.innerText();
  await page.getByRole('button', { name: '다음 사진', exact: true }).click();
  await expect(file).not.toHaveText(first);
  const second = await file.innerText();
  await expect(mask(page)).toHaveAttribute('aria-busy', 'false');
  await paint(page, [0.3, 0.3], [0.65, 0.65]);
  await expect(page.getByText('저장 전 1획')).toBeVisible();
  await page.waitForTimeout(500);
  await page.reload();
  await expect(file).toHaveText(first);
  for (const suffix of ['/data', '/train', '/train/advanced/settings']) {
    if (suffix !== '/data') await page.goto(path + suffix);
    await expect(open).toBeVisible();
    await expect(open.locator('..')).toContainText('저장하기 전에는 학습에 반영되지 않습니다');
    await open.click();
    await expect(file).toHaveText(second);
    await expect(recovery(page)).toContainText('획 1개');
    await expect(recovery(page)).toContainText(/\d{4}-\d{2}-\d{2} \d{2}:\d{2}/);
    await expect(open).toHaveCount(0);
  }
  await recovery(page).getByRole('button', { name: '버리기' }).click();
  await expect(recovery(page)).toHaveCount(0);
  await page.goto(path + '/data');
  await expect(mask(page)).toHaveAttribute('aria-busy', 'false');
  await expect(open).toHaveCount(0);
  expect((await photosOf(id)).some((p) => p.reviewed)).toBe(false);
});

test('브라우저에 마스크 복구본을 남기지 못하면 편집 화면에서 획을 유지한다', async ({ page }) => {
  await page.addInitScript(() => Object.defineProperty(window, 'indexedDB', { value: undefined }));
  const id = await segmentation('마스크 복구본 저장 실패');
  await page.goto(`/p/${id}/data`);
  await expect(mask(page)).toHaveAttribute('aria-busy', 'false');
  await paint(page, [0.2, 0.3], [0.5, 0.3]);
  await expect(page.getByText('저장 전 1획')).toBeVisible();
  await page
    .getByRole('navigation', { name: '진행 단계' })
    .getByRole('button', { name: '오늘' })
    .click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog).toContainText('1획');
  await page.keyboard.press('Control+z');
  await expect(dialog).toContainText('1획');
  await dialog.getByRole('button', { name: '복구본 남기고 이동' }).click();
  await expect(page.getByText(/복구본을 확인하지 못했습니다/)).toBeVisible();
  await expect(page.getByText('저장 전 1획')).toBeVisible();
  await page.getByRole('button', { name: '저장', exact: true }).click();
  await expect
    .poll(async () => (await photosOf(id)).filter((p) => p.maskClasses?.includes('긁힘')))
    .toHaveLength(1);
  expect((await photosOf(id)).some((p) => p.reviewed)).toBe(false);
  await page.waitForTimeout(500); // 사진이 나온 뒤 0.4초가 지나 시작한 누름만 센다
  await page.keyboard.press('c');
  await expect.poll(async () => (await photosOf(id)).filter((p) => p.reviewed)).toHaveLength(1);
});
