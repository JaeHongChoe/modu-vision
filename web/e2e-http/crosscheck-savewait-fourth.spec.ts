import { expect, test, type Page } from '@playwright/test';
import { blobPhoto, photosOf, waitForSeen } from './label-photos';
import { api, upload } from './site-helpers';

type Shot = { name: string; mimeType: string; buffer: Buffer };
const shot = (name: string, seed: number): Shot => ({
  name,
  mimeType: 'image/png',
  buffer: blobPhoto(seed).buffer,
});

/** 첫 묶음은 저장되고 답을 잃는다. 취소한 뒤 같은 파일을 다시 고른 데까지 간다. */
async function chosenAgain(page: Page, files: Shot[], stored: number) {
  const { id } = await api<{ id: string }>('/projects', { task: 'detection', name: '다시 고름' });
  await page.addInitScript(() =>
    Object.defineProperty(File.prototype, 'lastModified', { get: () => 1_700_000_000_000 }),
  );
  await page.goto(`/p/${id}/data`);
  const choose = async () => {
    const chooser = page.waitForEvent('filechooser');
    await page
      .getByRole('button', { name: /^사진 (선택|더 넣기)$/ })
      .first()
      .click();
    await (await chooser).setFiles(files);
  };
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
    await expect.poll(async () => (await photosOf(id)).length).toBe(stored);
    await page.getByRole('button', { name: '업로드 취소' }).click();
    release();
    await expect(page.getByRole('button', { name: '사진 목록 다시 읽기' })).toBeVisible();
    await choose();
  } finally {
    release();
  }
  return id;
}

test('SV29 많은 사진의 비교가 8초 안에 끝나지 않아도 중복 없이 이어서 보낼 수 있다', async ({
  page,
}) => {
  // 원격 폴더처럼 한 장을 읽는 데 1초가 걸린다. 읽기는 모두 성공한다.
  await page.addInitScript(() => {
    const read = File.prototype.arrayBuffer;
    File.prototype.arrayBuffer = async function (this: File) {
      await new Promise((done) => setTimeout(done, 1000));
      return read.call(this);
    };
  });
  const files = Array.from({ length: 30 }, (_, i) => shot(`p${i}.png`, i + 1));
  await chosenAgain(page, files, 25);
  const panel = page.locator('.upload.warn');
  await expect(panel).toContainText('비교하고 있습니다');
  await expect(panel).toContainText('비교하지 못한 파일이 있습니다', { timeout: 15_000 });
  await expect(panel.getByRole('button', { name: /30장 보내기/ })).toBeEnabled();
  const safe = await panel.getByRole('button', { name: /이어서 보내기/ }).count();
  expect(safe).toBe(1);
});

test('SV31 처음 보낸 박스가 판 충돌로 거절된 뒤 읽지 못하면 그 저장은 거절되었다고 한다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', { task: 'detection', name: '첫 충돌' });
  await api(`/projects/${id}/labels`, { name: '흠' });
  await upload(id, [{ name: 'part.png', buffer: blobPhoto(11).buffer }]);
  await page.addInitScript((p) => localStorage.setItem(`mv.drafts.auto.${p}`, 'off'), id);
  await page.goto(`/p/${id}/data`);
  await waitForSeen(page);
  const [photo] = await photosOf(id);
  await api(
    `/projects/${id}/photos/${photo!.id}/annotation`,
    { boxes: [], reviewed: true, revision: photo!.revision },
    'PUT',
  );
  const replies: number[] = [];
  await page.route('**/annotation', async (route) => {
    if (route.request().method() !== 'PUT') return route.continue();
    const response = await route.fetch();
    replies.push(response.status());
    return route.fulfill({ response });
  });
  await page.route('**/photos/counts*', (r) =>
    replies.length ? r.abort('connectionreset') : r.continue(),
  );
  await page.getByRole('button', { name: '+ 박스 추가', exact: true }).click();
  await page.keyboard.press('Enter');
  const line = page.locator('.save-line');
  await expect(line.getByRole('button', { name: '다시 불러오기' })).toBeVisible();
  expect(replies).toEqual([409]);
  expect((await photosOf(id))[0]?.boxes).toHaveLength(0);
  const text = await line.innerText();
  expect(text).not.toContain('저장 여부를 확인하지 못했습니다');
});

test('같은 사진 두 장의 답을 잃고 다시 골라도 더 보내지 않으며, 두 장은 중복 1쌍으로 보인다', async ({
  page,
}) => {
  // 이름과 내용이 모두 같은 두 장: 이어 보내기의 짝짓기와 중복 표시가 같은 사진을 본다.
  const id = await chosenAgain(page, [shot('part.png', 7), shot('part.png', 7)], 2);
  const panel = page.locator('.upload.warn');
  await expect(panel).toContainText('모두 저장되어 다시 보낼 사진이 없습니다');
  expect(await photosOf(id)).toHaveLength(2);
  await expect(page.getByRole('button', { name: '중복 확인 · 1쌍' })).toBeVisible();
  const mark = page.locator('.strip button').filter({ hasText: '중복' });
  await expect(mark).toHaveCount(1);
  await expect(mark).toHaveAccessibleName(/part-2\.png/);
});

for (const state of ['완료', '지연', '실패', '다른 선택'] as const) {
  test(`SV29 비교 ${state} 때 앞선 전송을 먼저 제시하고 그 번호로 이어 보낸다`, async ({
    page,
  }) => {
    const keys: string[] = [];
    page.on('request', (request) => {
      if (request.method() === 'POST' && request.url().includes('/imports?'))
        keys.push(request.headers()['idempotency-key']!);
    });
    if (state === '지연' || state === '실패') {
      await page.addInitScript((slow) => {
        const read = File.prototype.arrayBuffer;
        const released = new Promise<void>((resolve) =>
          window.addEventListener('finish-comparison', () => resolve(), { once: true }),
        );
        File.prototype.arrayBuffer = async function (this: File) {
          if (!slow) throw new Error('읽기 거절');
          await released;
          return read.call(this);
        };
      }, state === '지연');
    }
    const files = Array.from({ length: 26 }, (_, i) => shot(`p${i}.png`, i + 1));
    const id = await chosenAgain(page, files, 25);
    const panel = page.locator('.upload.warn');
    const first = panel.getByRole('button').first();
    if (state === '다른 선택') {
      const chooser = page.waitForEvent('filechooser');
      await page
        .getByRole('button', { name: /^사진 (선택|더 넣기)$/ })
        .first()
        .click();
      await (await chooser).setFiles(shot('different.png', 99));
      await expect(panel).toContainText('폴더나 파일이 달라졌습니다');
    }
    if (state === '지연') {
      await expect(panel).toContainText('비교를 계속하고 있습니다');
      await expect(first).toHaveText(/이어서 보내기/);
      await expect(first).toBeEnabled();
      await expect(panel.getByRole('button', { name: /26장 보내기/ })).toBeEnabled();
      await page.evaluate(() => window.dispatchEvent(new Event('finish-comparison')));
    }
    if (state === '실패') {
      await expect(panel).toContainText('비교하지 못한 파일이 있습니다');
      await expect(panel).not.toContainText('비교를 계속하고 있습니다');
      await expect(panel).toContainText('중복될 수 있습니다');
    } else {
      await expect(panel.getByRole('button', { name: /1장 보내기/ })).toBeEnabled();
      await expect(panel).not.toContainText('비교하지 못한 파일');
    }
    await expect(first).toHaveText(/이어서 보내기/);
    expect(keys).toHaveLength(1);
    await first.click();
    await expect.poll(async () => (await photosOf(id)).length).toBe(26);
    await expect(page.getByRole('button', { name: '업로드 취소' })).toHaveCount(0);
    expect(keys[0]).toBeTruthy();
    expect(keys[1]).toBe(keys[0]);
    expect(await photosOf(id)).toHaveLength(26);
  });
}

test('SV31 첫 마스크 저장이 409로 거절되면 재조회가 끊겨도 거절을 알린다', async ({ page }) => {
  const { id } = await api<{ id: string }>('/projects', {
    task: 'segmentation',
    name: '첫 마스크 충돌',
  });
  await api(`/projects/${id}/labels`, { name: '흠' });
  await upload(id, [{ name: 'part.png', buffer: blobPhoto(11).buffer }]);
  await page.addInitScript((p) => localStorage.setItem(`mv.drafts.auto.${p}`, 'off'), id);
  await page.goto(`/p/${id}/data`);
  await waitForSeen(page);
  const area = page.getByRole('application', { name: /마스크 편집 영역/ });
  const box = (await area.boundingBox())!;
  await page.mouse.move(box.x + box.width * 0.36, box.y + box.height * 0.35);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * 0.36, box.y + box.height * 0.53, { steps: 7 });
  await page.mouse.up();
  await expect(page.getByText('저장 전 1획')).toBeVisible();
  const [photo] = await photosOf(id);
  await api(
    `/projects/${id}/photos/${photo!.id}/mask`,
    {
      revision: photo!.revision,
      reviewed: true,
      base: 'current',
      strokes: [{ kind: 'brush', cls: '흠', points: [[20, 20]], diameter: 4 }],
    },
    'PUT',
  );
  await page.route('**/photos/counts*', (r) => r.abort('connectionreset'));
  const refused = page.waitForResponse(
    (r) => r.url().endsWith('/mask') && r.request().method() === 'PUT',
  );
  await page.getByRole('button', { name: '저장', exact: true }).click();
  expect((await refused).status()).toBe(409);
  const line = page.locator('.save-line');
  await expect(line).toContainText('이번 변경은 저장되지 않았습니다');
  await expect(line.getByRole('button', { name: '다시 불러오기' })).toBeEnabled();
  await expect(page.locator('.footbar')).toContainText('이번 변경은 저장되지 않았습니다');
});
