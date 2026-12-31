import { expect, test, type Page } from '@playwright/test';
import { grayTiff, partImage, png } from './images';
import { blobPhoto, photosOf, waitForMarks, waitForSeen } from './label-photos';
import { api, fixture, upload } from './site-helpers';

async function pick(page: Page) {
  const chooser = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: '사진 선택', exact: true }).click();
  await (
    await chooser
  ).setFiles({
    name: 'part.png',
    mimeType: 'image/png',
    buffer: blobPhoto(7).buffer,
  });
}

for (const repeat of [false, true]) {
  test(
    repeat
      ? 'SV3 취소 직후 같은 사진을 다시 놓기 전에 중복을 알린다'
      : 'SV2 취소한 묶음의 접수 내역이 끊기면 0장이라고 단정하지 않는다',
    async ({ page }) => {
      const { id } = await api<{ id: string }>('/projects', {
        task: 'detection',
        name: '접수 확인',
      });
      await page.goto(`/p/${id}/data`);
      let release!: () => void;
      const held = new Promise<void>((done) => {
        release = done;
      });
      let asked = false;
      await page.route(/\/jobs\/[^/?]+$/, async (route) => {
        if (asked && repeat) return route.continue();
        asked = true;
        await held;
        await route.abort('connectionreset').catch(() => undefined);
      });
      try {
        await pick(page);
        await expect.poll(() => asked).toBe(true);
        await expect.poll(async () => (await photosOf(id)).length).toBe(1);
        await page.getByRole('button', { name: '업로드 취소' }).click();
        const panel = page.locator('.upload.warn');
        await expect(panel).toContainText('확인하고 있습니다');
        if (repeat) {
          await pick(page);
          const state = async () =>
            (await page.getByText(/중복될 수 있습니다/).isVisible())
              ? 'warned'
              : (await photosOf(id)).length;
          await expect.poll(state).not.toBe(1);
          const result = await state();
          expect([2, 'warned']).toContain(result);
          expect(result).toBe('warned');
        } else {
          release();
          await expect(panel).not.toContainText('확인하고 있습니다');
          const message = await panel.innerText();
          expect(message).toMatch(/확인하지 못했습니다|사진 1장/);
        }
      } finally {
        release();
      }
    },
  );
}

test('SV4 이동 성공 직후의 목록 오류는 이동이 저장되었다고 알린다', async ({ page }) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '이동 확인',
    task: 'classification',
    variant: 'goodbad',
    normalLabel: '양품',
  });
  await upload(id, [
    { name: 'a.png', path: '양품/a.png', buffer: partImage(12, false) },
    { name: 'b.png', path: '흠/b.png', buffer: partImage(13, true) },
  ]);
  await page.goto(`/p/${id}/data`);
  await page.locator('[id="bin-l:양품"] button.thumb').click();
  let moved = false;
  await page.route('**/photos/move', async (route) => {
    const response = await route.fetch();
    moved = response.ok();
    await route.fulfill({ response });
  });
  await page.route('**/photos/counts*', (route) =>
    moved ? route.abort('connectionreset') : route.continue(),
  );
  await page.getByRole('button', { name: '→ 흠' }).click();
  const alert = page.getByRole('alert').filter({ hasText: '사진 목록을 다시 읽' });
  await expect(alert).toBeVisible();
  expect(moved).toBe(true);
  const message = await alert.innerText();
  expect(message).toContain('변경은 저장되었으나');
});

async function open(page: Page, task: 'detection' | 'segmentation', large = false) {
  const { id } = await api<{ id: string }>('/projects', { task, name: '사진 확인' });
  await api(`/projects/${id}/labels`, { name: '흠' });
  await upload(id, [
    {
      name: 'sample.png',
      buffer: large ? png(2400, () => [126, 142, 188], 1800) : blobPhoto(11).buffer,
    },
  ]);
  await page.addInitScript((p) => localStorage.setItem(`mv.drafts.auto.${p}`, 'off'), id);
  await page.goto(`/p/${id}/data`);
  await expect(
    page.locator(task === 'detection' ? '.stage' : '[aria-label*="마스크 편집 영역"]'),
  ).toHaveAttribute('aria-busy', 'false');
  await waitForMarks(page);
  return id;
}

for (const task of ['detection', 'segmentation'] as const) {
  test(`SV5 ${task} 답을 잃고 다시 저장한 요청에도 끝이 있다`, async ({ page }) => {
    await open(page, task);
    await waitForSeen(page);
    let writes = 0;
    await page.route(task === 'detection' ? '**/annotation' : '**/mask', (route) => {
      if (route.request().method() !== 'PUT') return route.continue();
      if (++writes === 1) return route.abort('connectionreset');
      return new Promise<void>(() => undefined);
    });
    await page.route('**/photos/counts*', (route) =>
      writes ? route.abort('connectionreset') : route.continue(),
    );
    await page.keyboard.press('Shift+N');
    const line = page.locator('.save-line');
    await line.getByRole('button', { name: '다시 저장' }).click();
    await expect.poll(() => writes).toBe(2);
    await page.waitForTimeout(10000);
    const message = await line.innerText();
    expect(message).toContain('확인하지 못했습니다');
  });

  test(`SV6 ${task} 일부만 본 뒤 0으로 전체 보기를 하면 현재 상태를 물어야 한다`, async ({
    page,
  }) => {
    await page.route('**/photos/*/full.jpg', (route) => route.abort());
    const id = await open(page, task, true);
    await page.keyboard.press('Shift+0');
    await expect(page.getByLabel(/^배율 100%$/)).toBeVisible();
    await page.keyboard.press('Shift+N');
    const question = page.locator('.reduced-photo');
    await expect(question).toContainText('사진의 일부만');
    await page.keyboard.press('0');
    await expect(page.getByLabel(/^배율 \d{1,2}%$/)).toBeVisible();
    await page.waitForTimeout(1100);
    const text = await question.allTextContents();
    await page.keyboard.press('Shift+N');
    await page.waitForTimeout(1200);
    const reviewed = (await photosOf(id))[0]?.reviewed;
    expect(typeof reviewed).toBe('boolean');
    expect(reviewed && text.join('').includes('일부만')).toBe(false);
  });
}

test('SV7 늦은 저장 확인 뒤에도 방금 되돌린 마스크 획을 다시 실행할 수 있다', async ({ page }) => {
  const id = await open(page, 'segmentation');
  const area = page.getByRole('application', { name: /마스크 편집 영역/ });
  const paint = async (x: number) => {
    const box = (await area.boundingBox())!;
    await page.mouse.move(box.x + box.width * x, box.y + box.height * 0.35);
    await page.mouse.down();
    await page.mouse.move(box.x + box.width * x, box.y + box.height * 0.53, { steps: 7 });
    await page.mouse.up();
  };
  let release!: () => void;
  const held = new Promise<void>((done) => {
    release = done;
  });
  let committed = false;
  let returned = false;
  await page.route('**/mask', async (route) => {
    if (route.request().method() !== 'PUT') return route.continue();
    committed = (await route.fetch()).ok();
    await route.abort('connectionreset');
  });
  await page.route('**/mask?*', async (route) => {
    if (!committed || returned) return route.continue();
    const response = await route.fetch();
    await held;
    await route.fulfill({ response });
    returned = true;
  });
  try {
    await paint(0.36);
    await expect(page.getByText('저장 전 1획')).toBeVisible();
    await page.getByRole('button', { name: '저장', exact: true }).click();
    await expect(page.locator('.save-line')).toContainText('다시 저장');
    expect(committed).toBe(true);
    await paint(0.63);
    await expect(page.getByText('저장 전 2획')).toBeVisible();
    await page.getByRole('button', { name: '되돌리기', exact: true }).click();
    const redo = page.getByRole('button', { name: '다시 실행', exact: true });
    await expect(redo).toBeEnabled();
    await expect(page.getByText('저장 전 1획')).toBeVisible();
    release();
    await expect.poll(() => returned).toBe(true);
    await page.waitForTimeout(1000);
    await expect(area).toHaveAttribute('aria-busy', 'false');
    expect((await photosOf(id))[0]?.maskClasses).toEqual(['흠']);
    expect(await redo.isEnabled()).toBe(true);
  } finally {
    release();
  }
});

for (const empty of [true, false]) {
  test(`SV8 ${empty ? '불량 없음' : '박스'} 저장 미확인 중 아래 안내도 저장 실패로 단정하지 않는다`, async ({
    page,
  }) => {
    const id = await open(page, 'detection');
    await waitForSeen(page);
    let arrived = false;
    await page.route('**/annotation', async (route) => {
      arrived = (await route.fetch()).ok();
      await route.abort('connectionreset');
    });
    await page.route('**/photos/counts*', (route) =>
      arrived ? route.abort('connectionreset') : route.continue(),
    );
    if (empty) await page.keyboard.press('Shift+N');
    else {
      await page.getByRole('button', { name: '+ 박스 추가', exact: true }).click();
      await page.keyboard.press('Enter');
    }
    await expect(page.locator('.save-line')).toContainText('확인하지 못했습니다');
    expect(arrived).toBe(true);
    const [saved] = await photosOf(id);
    expect(empty ? saved?.reviewed : saved?.boxes?.length).toBe(empty ? true : 1);
    const footer = page.locator('.footbar .why');
    await expect(footer).toBeVisible();
    const text = await footer.innerText();
    expect(text).not.toContain('저장하지 못한');
  });
}

test('SV9 같은 이름과 길이와 수정 시각의 다른 사진을 저장했다고 말하지 않는다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', { task: 'detection', name: '파일 구별' });
  await page.addInitScript(() =>
    Object.defineProperty(File.prototype, 'lastModified', { get: () => 1_700_000_000_000 }),
  );
  await page.goto(`/p/${id}/data`);
  const first = grayTiff(240, 160);
  const second = Buffer.from(first);
  second.fill(0, second.length - 240 * 80);
  const choose = async (buffer: Buffer) => {
    const chooser = page.waitForEvent('filechooser');
    await page
      .getByRole('button', { name: /^사진 (선택|더 넣기)$/ })
      .first()
      .click();
    await (await chooser).setFiles({ name: 'part.tif', mimeType: 'image/tiff', buffer });
  };
  let release!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  let checks = 0;
  let sent = 0;
  page.on('request', (r) => {
    if (r.method() === 'POST' && r.url().includes('/imports?')) sent++;
  });
  // 첫 사진은 들어갔다. 취소할 때까지는 접수 내역을 읽지 못하고 다시 고른 뒤에만 읽는다.
  await page.route(/\/jobs\/[^/?]+$/, async (route) => {
    if (++checks > 2) return route.continue();
    await held;
    await route.abort('connectionreset');
  });
  try {
    await choose(first);
    await expect.poll(() => checks).toBe(1);
    await expect.poll(async () => (await photosOf(id)).length).toBe(1);
    await page.getByRole('button', { name: '업로드 취소' }).click();
    release();
    await expect(page.getByRole('button', { name: '사진 목록 다시 읽기' })).toBeVisible();
    await choose(second);
    const panel = page.locator('.upload.warn');
    await expect.poll(() => checks > 2 || sent === 2).toBe(true);
    await expect
      .poll(async () => sent === 2 || (await panel.getByRole('button').count()) > 0)
      .toBe(true);
    const claim = sent === 1 && (await panel.innerText()).includes('모두 저장되어');
    test.fail(true, '앞선 파일의 접수 내역으로 내용이 다른 사진까지 저장되었다고 알린다');
    expect(claim).toBe(false);
  } finally {
    release();
  }
});

for (const task of ['detection', 'segmentation'] as const) {
  test(`SV11 ${task} 재전송 거절은 앞서 확인하지 못한 저장을 부정하지 않는다`, async ({ page }) => {
    const id = await open(page, task);
    await waitForSeen(page);
    let arrived = false;
    const sent: string[] = [];
    await page.route(task === 'detection' ? '**/annotation' : '**/mask', async (route) => {
      if (route.request().method() !== 'PUT') return route.continue();
      sent.push(route.request().postData() ?? '');
      if (sent.length === 1) {
        arrived = (await route.fetch()).ok();
        return route.abort('connectionreset');
      }
      return route.fulfill({
        status: 507,
        json: { code: 'disk_nearly_full', message: '공간 부족' },
      });
    });
    await page.route('**/photos/counts*', (route) => (arrived ? route.abort() : route.continue()));
    await page.keyboard.press('Shift+N');
    const line = page.locator('.save-line');
    await expect(line).toContainText('확인하지 못했습니다');
    expect((await photosOf(id))[0]?.reviewed).toBe(true);
    await line.getByRole('button', { name: '다시 저장' }).click();
    await expect.poll(() => sent.length).toBe(2);
    expect(sent[0]).toBe(sent[1]);
    await page.waitForTimeout(450);
    await expect(line).not.toContainText('저장 중');
    await expect(line).toHaveClass(/error/);
    const message = await (task === 'detection' ? page.locator('.footbar .why') : line).innerText();
    test.fail(true, '재전송만 거절되었는데 처음 저장한 내용까지 저장하지 못했다고 한다');
    expect(message).not.toMatch(/저장하지 못|저장할 수 없었|저장에 실패/);
  });
}

async function lostStroke(page: Page, late = false) {
  const id = await open(page, 'segmentation');
  const area = page.getByRole('application', { name: /마스크 편집 영역/ });
  const paint = async (x: number) => {
    const box = (await area.boundingBox())!;
    await page.mouse.move(box.x + box.width * x, box.y + box.height * 0.35);
    await page.mouse.down();
    await page.mouse.move(box.x + box.width * x, box.y + box.height * 0.53, { steps: 7 });
    await page.mouse.up();
  };
  let committed = false;
  await page.route('**/mask', async (route) => {
    if (route.request().method() !== 'PUT' || committed) return route.continue();
    committed = (await route.fetch()).ok();
    await route.abort('connectionreset');
  });
  let release!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  let returned = false;
  if (late) {
    await page.route('**/mask?*', async (r) => {
      if (!committed || returned) return r.continue();
      const response = await r.fetch();
      await held;
      await r.fulfill({ response });
      returned = response.ok();
    });
  } else await page.route('**/photos/counts*', (route) => route.abort(), { times: 1 });
  await paint(0.36);
  await expect(page.getByText('저장 전 1획')).toBeVisible();
  await page.getByRole('button', { name: '저장', exact: true }).click();
  await expect(page.locator('.save-line')).toContainText('확인하지 못했습니다');
  expect(committed).toBe(true);
  expect((await photosOf(id))[0]?.maskClasses).toEqual(['흠']);
  return { id, paint, release, returned: () => returned };
}

test('SV12 답을 잃은 마스크는 획 수 옆에서도 저장 전이라고 단정하지 않는다', async ({ page }) => {
  await lostStroke(page);
  const count = await page.getByText(/^.*1획$/).allInnerTexts();
  test.fail(true, '저장됐는지 확인하지 못한 한 획이 저장 전으로 표시된다');
  expect(count).not.toContain('저장 전 1획');
});

test('SV13 보낸 마지막 획을 되돌려도 다시 저장을 누르면 결과를 확인한다', async ({ page }) => {
  const { release, returned } = await lostStroke(page, true);
  await page.getByRole('button', { name: '되돌리기', exact: true }).click();
  await expect(page.getByRole('button', { name: '다시 실행', exact: true })).toBeEnabled();
  release();
  await expect.poll(returned).toBe(true);
  await page.waitForTimeout(400);
  let requests = 0;
  page.on('request', (r) => {
    if (/\/(mask|photos\/counts|photos)(\?|$)/.test(r.url())) requests++;
  });
  const retry = page.locator('.save-line').getByRole('button', { name: '다시 저장' });
  await expect(retry).toBeEnabled();
  await retry.click();
  await page.waitForTimeout(1200);
  const unchanged = (await retry.isVisible()) && !requests;
  test.fail(true, '저장할 획이 없어 요청도 확인도 하지 않고 같은 단추가 남는다');
  expect(unchanged).toBe(false);
});

async function interruptedUpload(page: Page, refuse: boolean) {
  const { id } = await api<{ id: string }>('/projects', { task: 'detection', name: '이중 전송' });
  await page.addInitScript(() =>
    Object.defineProperty(File.prototype, 'lastModified', { get: () => 1_700_000_000_000 }),
  );
  await page.goto(`/p/${id}/data`);
  const choose = async () => {
    const input = page.waitForEvent('filechooser');
    await page
      .getByRole('button', { name: /^사진 (선택|더 넣기)$/ })
      .first()
      .click();
    await (
      await input
    ).setFiles({ name: 'part.png', mimeType: 'image/png', buffer: blobPhoto(7).buffer });
  };
  let release!: () => void;
  const held = new Promise<void>((done) => {
    release = done;
  });
  const keys: string[] = [];
  let interrupted = '';
  await page.route(/\/imports\?/, async (r) => {
    keys.push(r.request().headers()['idempotency-key']!);
    if (keys.length === 2) {
      interrupted = new URL(r.request().url()).searchParams.get('jobId')!;
      return r.abort('connectionreset');
    }
    return r.continue();
  });
  let asked = false;
  await page.route(/\/jobs\/[^/?]+$/, async (r) => {
    if (keys.length > 2) return r.continue();
    if (
      interrupted &&
      r
        .request()
        .url()
        .endsWith('/' + interrupted)
    ) {
      // 두 번째 전송 중 연결이 끊겼을 때의 접수 내역(receiving.interrupted).
      return r.fulfill({
        json: {
          id: interrupted,
          kind: 'import',
          state: 'failed',
          stage: 'interrupted',
          code: 'upload_interrupted',
          receivedPaths: [],
          resendPaths: ['part.png'],
          import: { added: 0, skipped: [] },
        },
      });
    }
    asked = true;
    await held;
    await r.abort('connectionreset');
  });
  try {
    await choose();
    await expect.poll(() => asked).toBe(true);
    await expect.poll(async () => (await photosOf(id)).length).toBe(1);
    await page.getByRole('button', { name: '업로드 취소' }).click();
    release();
    await expect(page.getByRole('button', { name: '사진 목록 다시 읽기' })).toBeVisible();
    await choose();
    await expect(page.getByText(/중복될 수 있습니다/)).toBeVisible();
    if (refuse)
      await page.route('**/imports/reserve', (r) =>
        r.fulfill({ status: 507, json: { code: 'disk_nearly_full', message: '공간 부족' } }),
      );
    await page.getByRole('button', { name: /이어서 보내기/ }).click();
    return { id, keys, interrupted: () => interrupted };
  } finally {
    release();
  }
}

test('SV14 이어서 보내다 끊겨도 앞선 묶음의 번호를 지켜 같은 사진을 두 번 넣지 않는다', async ({
  page,
}) => {
  const { id, keys, interrupted } = await interruptedUpload(page, false);
  const retry = page.locator('.upload').getByRole('button', { name: /다시 보내기/ });
  await expect(retry).toBeEnabled();
  expect(keys[1]).toBe(keys[0]);
  expect(interrupted()).toBeTruthy();
  await retry.click();
  await expect.poll(() => keys.length).toBe(3);
  await expect(page.getByRole('button', { name: '업로드 취소' })).toHaveCount(0);
  const count = (await photosOf(id)).length;
  test.fail(true, '다시 보낸 것만 끊겼는데 새 번호로 실패한 사진을 보내 두 장이 된다');
  expect(count).toBe(1);
});

test('SV15 되돌리기가 서버에 반영되고 답만 끊겼을 때 저장 실패로 단정하지 않는다', async ({
  page,
}) => {
  const id = await open(page, 'segmentation');
  const area = page.getByRole('application', { name: /마스크 편집 영역/ });
  const box = (await area.boundingBox())!;
  await page.mouse.move(box.x + box.width * 0.36, box.y + box.height * 0.35);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * 0.36, box.y + box.height * 0.53, { steps: 7 });
  await page.mouse.up();
  await expect(page.getByText('저장 전 1획')).toBeVisible();
  await page.getByRole('button', { name: '저장', exact: true }).click();
  await expect(page.locator('.save-line')).toContainText('저장됨');
  const [before] = await photosOf(id);
  expect(before?.maskClasses).toEqual(['흠']);
  let committed = false;
  let read = false;
  await page.route('**/mask', async (r) => {
    if (r.request().method() !== 'PUT') return r.continue();
    committed = (await r.fetch()).ok();
    await r.abort('connectionreset');
  });
  await page.route('**/mask?*', async (r) => {
    if (!committed) return r.continue();
    const response = await r.fetch();
    await r.fulfill({ response });
    read = response.ok();
  });
  await page.getByRole('button', { name: '되돌리기', exact: true }).click();
  await expect.poll(() => read).toBe(true);
  await expect(area).toHaveAttribute('aria-busy', 'false');
  const [after] = await photosOf(id);
  expect(after?.revision).toBe(before!.revision + 1);
  expect(after?.maskClasses ?? []).toEqual([]);
  await expect(page.locator('.save-line')).not.toContainText('저장 중');
  const line = await page.locator('.save-line').innerText();
  test.fail(true, '서버에 반영된 되돌리기를 다른 사람이 바꾼 것으로 판단해 실패라고 한다');
  expect(line).not.toContain('저장하지 못했습니다');
});

test('SV17 이어서 보내는 예약만 거절됐을 때 앞선 사진의 저장을 부정하지 않는다', async ({
  page,
}) => {
  const { id } = await interruptedUpload(page, true);
  await expect(page.getByRole('button', { name: '업로드 취소' })).toHaveCount(0);
  await expect(page.locator('.err, .upload.warn').first()).toBeVisible();
  expect(await photosOf(id)).toHaveLength(1);
  const text = await page.locator('.err, .upload.warn').allInnerTexts();
  test.fail(true, '앞선 사진이 이미 들어갔을 수 있는데 선택한 사진을 모두 가져오지 못했다고 한다');
  expect(text.join(' ')).not.toContain('모두 가져오지 못했습니다');
});

test('SV18 이어 붙인 저장의 답도 잃었을 때 다음 획을 다른 창의 충돌로 보지 않는다', async ({
  page,
}) => {
  const { id, paint } = await lostStroke(page);
  const line = page.locator('.save-line');
  const status: number[] = [];
  await page.route('**/mask', async (route) => {
    if (route.request().method() !== 'PUT') return route.fallback();
    const response = await route.fetch();
    status.push(response.status());
    // 첫 획은 저장되어 있다. 거절 뒤에 이어 붙인 두 번째 획도 서버만 받고 답이 끊긴다.
    if (status.length === 2) return route.abort('connectionreset');
    await route.fulfill({ response });
  });
  await paint(0.55);
  const retry = line.getByRole('button', { name: '다시 저장' });
  await retry.click();
  await expect.poll(() => status).toEqual([409, 200]);
  await expect(line).toContainText('확인하지 못했습니다');
  expect((await photosOf(id))[0]?.revision).toBe(2);
  await paint(0.72);
  await expect(page.getByText('저장 전 3획')).toBeVisible();
  await retry.click();
  await expect.poll(() => status.length).toBeGreaterThan(2);
  await page.waitForTimeout(600);
  await expect(line).not.toContainText('저장 중');
  const text = await line.innerText();
  test.fail(true, '같은 창이 보낸 두 번째 획을 알아보지 못해 다른 곳의 수정이라고 알린다');
  expect(text).not.toContain('다른 곳에서 이 사진의 마스크를 먼저 수정했습니다');
});

test('SV19 폴더 검사 판정의 답과 재조회를 잃으면 저장되지 않았다고 단정하지 않는다', async ({
  page,
}) => {
  const { project, run } = JSON.parse(await fixture('review_walk_fixture')) as {
    project: string;
    run: string;
  };
  await page.goto(`/p/${project}/operate/inspect/${run}`);
  await page.getByRole('button', { name: '확인 시작', exact: true }).first().click();
  await page.locator('.review[data-confirm-photo]').waitFor();
  await expect(page.locator('.review h2 .mono')).toHaveText('No. 1');
  let stored = false;
  let asked = false;
  await page.route('**/decision', async (route) => {
    if (route.request().method() !== 'POST') return route.continue();
    stored = (await route.fetch()).ok();
    await route.abort('connectionreset');
  });
  await page.route('**/inspections/*/photos?*', async (route) => {
    if (!stored) return route.continue();
    asked = true;
    await route.abort('connectionreset');
  });
  await page.keyboard.press('f');
  await expect.poll(() => asked).toBe(true);
  const records = await api<{
    items: { decisionId: string; overrideHistory: { decision: string }[] }[];
  }>(`/projects/${project}/decisions?limit=100`);
  const record = records.items.find((row) => row.decisionId === `${run}-1`);
  expect(record?.overrideHistory.at(-1)?.decision).toBe('NG');
  await expect(page.getByText(/판정 1장 저장 중/)).toHaveCount(0);
  await page.waitForTimeout(500);
  const body = await page.locator('body').innerText();
  test.fail(true, '저장된 불합격 판정의 응답이 끊기면 저장되지 않았다고 알린다');
  expect(body).not.toContain('저장되지 않은 판정이');
});
