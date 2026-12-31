import { expect, test, type Page } from '@playwright/test';
import { partImage, png } from './images';
import { blobPhoto, photosOf, waitForMarks, waitForSeen } from './label-photos';
import { api, upload } from './site-helpers';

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
          test.fail(true, '같은 프로젝트에 같은 파일이 두 번 들어갔다');
          expect(result).toBe('warned');
        } else {
          release();
          await expect(panel).not.toContainText('확인하고 있습니다');
          const message = await panel.innerText();
          test.fail(true, '목록에 이미 한 장 있다');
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
  test.fail(true, '저장된 이동을 미확인으로 표시');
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
    test.fail(true, '재전송도 첫 저장처럼 기다린다');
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
    test.fail(true, '줄인 전체 사진을 일부만 본다고 말하고 확인했다');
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
    test.fail(true, '늦은 저장이 새 다시 실행 이력을 지운다');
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
    test.fail(true, '이미 저장된 사진이나 박스를 저장하지 못했다고 안내한다');
    expect(text).not.toContain('저장하지 못한');
  });
}
