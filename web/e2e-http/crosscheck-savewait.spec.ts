import { expect, test, type Page } from '@playwright/test';
import { grayTiff, partImage, png } from './images';
import { blobPhoto, photosOf, waitForMarks, waitForSeen } from './label-photos';
import {
  api,
  call,
  confirmScratchStart,
  fixture,
  pickStrength,
  until,
  upload,
} from './site-helpers';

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
  expect(body).not.toContain('저장되지 않은 판정이');
});

for (const kind of ['불량 없음', '박스', '마스크'] as const) {
  test(`SV21 ${kind} 재전송의 판 충돌 뒤 읽을 수 없을 때 이동 물음이 첫 저장을 부정하지 않는다`, async ({
    page,
  }) => {
    const mask = kind === '마스크';
    const id = await open(page, mask ? 'segmentation' : 'detection');
    await waitForSeen(page);
    const replies: number[] = [];
    await page.route(mask ? '**/mask' : '**/annotation', async (route) => {
      if (route.request().method() !== 'PUT') return route.continue();
      const response = await route.fetch();
      replies.push(response.status());
      if (replies.length === 1) return route.abort('connectionreset');
      return route.fulfill({ response });
    });
    await page.route('**/photos/counts*', (r) =>
      replies.length ? r.abort('connectionreset') : r.continue(),
    );
    if (kind === '불량 없음') await page.keyboard.press('Shift+N');
    else if (mask) {
      const area = page.getByRole('application', { name: /마스크 편집 영역/ });
      const box = (await area.boundingBox())!;
      await page.mouse.move(box.x + box.width * 0.36, box.y + box.height * 0.35);
      await page.mouse.down();
      await page.mouse.move(box.x + box.width * 0.36, box.y + box.height * 0.53, { steps: 7 });
      await page.mouse.up();
      await page.getByRole('button', { name: '저장', exact: true }).click();
    } else {
      await page.getByRole('button', { name: '+ 박스 추가', exact: true }).click();
      await page.keyboard.press('Enter');
    }
    const line = page.locator('.save-line');
    await expect(line).toContainText('확인하지 못했습니다');
    await line.getByRole('button', { name: '다시 저장' }).click();
    await expect(line.getByRole('button', { name: '다시 불러오기' })).toBeVisible();
    expect(replies[1]).toBe(409);
    const [stored] = await photosOf(id);
    if (mask) expect(stored?.maskClasses).toEqual(['흠']);
    else if (kind === '박스') expect(stored?.boxes).toHaveLength(1);
    else expect(stored?.reviewed).toBe(true);
    await page.locator('a[href="/"]').first().click();
    const question = page.getByRole('alertdialog');
    await expect(question).toBeVisible();
    const text = await question.innerText();
    expect(text).not.toMatch(/저장하지 (못한|않은)/);
  });
}

test('SV22 학습 시작 응답을 잃고 재전송만 거절되어도 실행 중인 학습을 시작하지 못했다고 하지 않는다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '다시 누른 시작',
    task: 'classification',
    variant: 'goodbad',
    normalLabel: '양품',
  });
  await upload(
    id,
    Array.from({ length: 16 }, (_, i) => ({
      name: `${i}.png`,
      path: `${i < 8 ? '양품' : '흠'}/${i}.png`,
      buffer: partImage(i + 400, i >= 8),
    })),
  );
  await page.goto(`/p/${id}/train`);
  await pickStrength(page, '빠르게');

  await confirmScratchStart(page);
  let job = '';
  const keys: string[] = [];
  await page.route(/\/training$/, async (route) => {
    if (route.request().method() !== 'POST') return route.continue();
    keys.push(route.request().headers()['idempotency-key']!);
    if (keys.length === 1) {
      const response = await route.fetch();
      expect(response.status()).toBe(202);
      job = (await response.json()).id;
      return route.abort('connectionreset');
    }
    return route.fulfill({ status: 507, json: { code: 'disk_nearly_full', message: '공간 부족' } });
  });
  let text: string;
  try {
    await page.getByRole('button', { name: '학습 시작', exact: true }).click();
    await expect.poll(() => keys.length).toBe(2);
    expect(keys[0]).toBeTruthy();
    expect(keys[1]).toBe(keys[0]);
    const alert = page.getByRole('alert').first();
    await expect(alert).toBeVisible();
    text = await alert.innerText();
    const recorded = await api<{ state: string }>('/projects/' + id + '/jobs/' + job);
    expect(['queued', 'running', 'done']).toContain(recorded.state);
  } finally {
    if (job)
      await call('/projects/' + id + '/jobs/' + job + '/cancel', { method: 'POST', json: {} });
  }
  expect(text).not.toMatch(/학습을 시작하지 못했습니다|학습을 시작하지 않았습니다/);
});

/** 취소 때에는 확인하지 못하고, 다시 고를 때부터 접수 내역을 읽을 수 있다. */
async function selectAfterCancel(page: Page, id: string, choose: () => Promise<void>) {
  let release!: () => void;
  const held = new Promise<void>((done) => {
    release = done;
  });
  let asked = 0;
  await page.route(/\/jobs\/[^/?]+$/, async (route) => {
    if (++asked > 2) return route.continue();
    await held;
    return route.abort('connectionreset');
  });
  try {
    await choose();
    await expect.poll(() => asked).toBe(1);
    await expect.poll(async () => (await photosOf(id)).length).toBe(1);
    await page.getByRole('button', { name: '업로드 취소' }).click();
    release();
    await expect(page.getByRole('button', { name: '사진 목록 다시 읽기' })).toBeVisible();
    await choose();
    await expect.poll(() => asked).toBeGreaterThan(2);
  } finally {
    release();
  }
}

async function pendingComparison(page: Page) {
  const { id } = await api<{ id: string }>('/projects', {
    task: 'detection',
    name: '읽기가 멈춘 사진',
  });
  await page.addInitScript(() => {
    Object.defineProperty(File.prototype, 'lastModified', { get: () => 1700000000000 });
    File.prototype.arrayBuffer = () => new Promise<ArrayBuffer>(() => undefined);
  });
  await page.goto('/p/' + id + '/data');
  const choose = async () => {
    const chooser = page.waitForEvent('filechooser');
    await page
      .getByRole('button', { name: /^사진 (선택|더 넣기)$/ })
      .first()
      .click();
    await (
      await chooser
    ).setFiles({ name: 'part.png', mimeType: 'image/png', buffer: blobPhoto(7).buffer });
  };
  await selectAfterCancel(page, id, choose);
  const panel = page.locator('.upload.warn');
  await expect(panel).toContainText('비교하고 있습니다');
  return { id, choose, panel };
}

test('SV23 전송한 파일 하나의 읽기가 끝나지 않아도 비교에서 빠져나올 수 있다', async ({ page }) => {
  const { panel } = await pendingComparison(page);
  await page.waitForTimeout(9000);
  const blocked =
    (await panel.getByText(/비교하고 있습니다/).isVisible()) &&
    !(await panel.locator('button:enabled').count());
  expect(blocked).toBe(false);
});

test('SV24 같은 경로의 두 파일 중 뒤에 있는 사진만 저장됐을 때 그 한 장을 다시 넣지 않는다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    task: 'detection',
    name: '같은 이름의 두 사진',
  });
  await page.addInitScript(() =>
    Object.defineProperty(File.prototype, 'lastModified', { get: () => 1700000000000 }),
  );
  await page.goto('/p/' + id + '/data');
  // 두 하위 폴더의 같은 이름이 검출에서는 한 경로가 된다. 여기서는 그 순서를 고정한다.
  const choose = async () => {
    const chooser = page.waitForEvent('filechooser');
    await page
      .getByRole('button', { name: /^사진 (선택|더 넣기)$/ })
      .first()
      .click();
    await (
      await chooser
    ).setFiles(
      [Buffer.from('broken'), blobPhoto(7).buffer].map((buffer) => ({
        name: 'part.png',
        mimeType: 'image/png',
        buffer,
      })),
    );
  };
  await selectAfterCancel(page, id, choose);
  const panel = page.locator('.upload.warn');
  await expect(panel.getByRole('button').first()).toBeVisible();
  const next = panel.getByRole('button', { name: /앞선 전송을 그만두고.*1장 보내기/ });
  if ((await next.isVisible()) && !(await panel.getByText(/중복될 수 있습니다/).isVisible())) {
    const answer = page.waitForResponse(
      (r) => r.request().method() === 'POST' && r.url().includes('/imports?'),
    );
    await next.click();
    await answer;
    await expect(page.getByRole('button', { name: '업로드 취소' })).toHaveCount(0);
  }
  const count = (await photosOf(id)).length;
  expect(count).toBe(1);
});

test('SV25 판정의 답을 잃고 행이 잠시 비어 있어도 10초 뒤 다시 묻는다', async ({ page }) => {
  const { project, run } = JSON.parse(await fixture('review_walk_fixture')) as {
    project: string;
    run: string;
  };
  await page.goto(`/p/${project}/operate/inspect/${run}`);
  await page.getByRole('button', { name: '확인 시작', exact: true }).first().click();
  await page.locator('.review[data-confirm-photo]').waitFor();
  let sent = false;
  let reads = 0;
  await page.route('**/decision', async (r) => {
    sent = true;
    return r.fulfill({ status: 504, body: 'gateway timeout' });
  });
  // 사진 한 장의 첫 두 조회만 성공한 빈 쪽이다. 세 번째부터는 실제 서버에 닿는다.
  await page.route('**/inspections/*/photos?*', (r) => {
    if (!sent) return r.continue();
    if (new URL(r.request().url()).searchParams.get('limit') !== '1') return r.continue();
    return ++reads <= 2 ? r.fulfill({ json: { items: [], nextCursor: null } }) : r.continue();
  });
  await page.keyboard.press('f');
  await expect.poll(() => reads).toBe(2);
  const notice = page.locator('.unsaved-decisions:not(:empty)').first();
  await expect(notice).toContainText('저장되었는지 확인하지 못한 판정');
  await page.waitForTimeout(12000);
  expect(reads).toBeGreaterThan(2);
});

test('SV26 이 창이 보낸 첫 획이 저장됐을 때 복구본 안내가 다른 곳의 수정이라고 하지 않는다', async ({
  page,
}) => {
  const { paint } = await lostStroke(page);
  await page.getByRole('button', { name: '되돌리기', exact: true }).click();
  await paint(0.71);
  await page.locator('.save-line').getByRole('button', { name: '다시 저장' }).click();
  const offer = page.locator('.mask-recovery');
  await expect(offer.getByRole('button', { name: '획 복원' })).toBeEnabled();
  await expect(page.locator('.save-line')).toContainText('앞서 보낸 마스크가 저장되어');
  const message = await offer.innerText();
  expect(message).not.toContain('다른 곳에서');
});

test('SV27 접수 내역을 읽고도 비교 중인 사진을 다시 고르면 묻지 않고 두 번째로 저장하지 않는다', async ({
  page,
}) => {
  const { id, choose, panel } = await pendingComparison(page);
  await page.waitForTimeout(1200);
  const pickAgain = page.getByRole('button', { name: /^사진 (선택|더 넣기)$/ }).first();
  if ((await panel.isVisible()) && (await pickAgain.isVisible()) && (await pickAgain.isEnabled())) {
    await choose();
    await page.waitForTimeout(1600);
    await expect(page.getByRole('button', { name: '업로드 취소' })).toHaveCount(0);
  }
  const count = (await photosOf(id)).length;
  expect(count).toBe(1);
});

test('SV24 정상 사진 다음에 같은 이름의 손상 파일을 보내면 그 손상 파일만 새 전송에 남는다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    task: 'detection',
    name: '두 번째 파일 손상',
  });
  await page.addInitScript(() =>
    Object.defineProperty(File.prototype, 'lastModified', { get: () => 1700000000000 }),
  );
  await page.goto('/p/' + id + '/data');
  const broken = Buffer.from('broken-second-photo');
  const choose = async () => {
    const chooser = page.waitForEvent('filechooser');
    await page
      .getByRole('button', { name: /^사진 (선택|더 넣기)$/ })
      .first()
      .click();
    await (
      await chooser
    ).setFiles(
      [blobPhoto(7).buffer, broken].map((buffer) => ({
        name: 'part.png',
        mimeType: 'image/png',
        buffer,
      })),
    );
  };
  await selectAfterCancel(page, id, choose);
  const panel = page.locator('.upload.warn');
  const next = panel.getByRole('button', { name: /앞선 전송을 그만두고.*1장 보내기/ });
  await expect(next).toBeVisible();
  const sending = page.waitForRequest(
    (r) => r.method() === 'POST' && r.url().includes('/imports?'),
  );
  await next.click();
  expect((await sending).postDataBuffer()?.includes(broken)).toBe(true);
  await expect(page.getByRole('button', { name: '업로드 취소' })).toHaveCount(0);
  expect(await photosOf(id)).toHaveLength(1);
});

test('SV22 학습이 끝난 뒤 같은 번호로 다시 보내도 처음 작업을 돌려준다', async () => {
  test.setTimeout(360_000);
  const { id } = await api<{ id: string }>('/projects', {
    name: '끝난 학습의 접수',
    task: 'classification',
    variant: 'goodbad',
    normalLabel: '양품',
  });
  await upload(
    id,
    Array.from({ length: 16 }, (_, i) => ({
      name: i + '.png',
      path: (i < 8 ? '양품' : '흠') + '/' + i + '.png',
      buffer: partImage(i + 800, i >= 8),
    })),
  );
  const root = '/projects/' + id;
  const start = () =>
    call<{ id: string }>(root + '/training', {
      method: 'POST',
      json: { speed: 'fast', confirmations: ['pretrained_required'] },
      headers: { 'Idempotency-Key': 'check-ended-training-22' },
    });
  const first = await start();
  expect(first.status).toBe(202);
  const job = first.body.id;
  const ended = await until(
    '학습 끝',
    () => api<{ state: string }>(root + '/jobs/' + job),
    (row) => ['done', 'failed', 'stopped'].includes(row.state),
    300_000,
  );
  expect(ended.state).toBe('done');
  const later = await start();
  expect(later.status).toBe(202);
  expect(later.body.id).toBe(job);
});
