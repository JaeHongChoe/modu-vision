import { expect, test } from '@playwright/test';
import { OPENED } from './opened';
import { blobPhoto, photosOf, waitForMarks, waitForSeen } from './label-photos';
import { api, fixture, unrouteSettled, upload } from './site-helpers';

test('Q57 되돌림을 저장한 뒤의 안내', { tag: OPENED }, async ({ page }) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '되돌림 알림',
    task: 'classification',
  });
  const [first] = JSON.parse(await fixture('line_review_fixture', id, '2', '0', '0', '0', '0')) as [
    string,
    string,
  ];
  await page.goto(`/p/${id}/operate/inspect/line/${first}`);
  const review = page.locator('.review');
  const status = review.locator('.decide-status');
  const reject = review.getByRole('button', { name: '불합격으로 확정', exact: true });
  await reject.click();
  await expect(status).toContainText('불합격으로 확정했습니다.');
  await expect(review.getByRole('button', { name: '다음 사진 확인' })).toBeEnabled();

  let release!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  let reading = false;
  let message: string;
  try {
    await page.route(/\/review\?/, async (route) => {
      reading = true;
      await held;
      await route.fallback();
    });
    const response = page.waitForResponse(
      (r) => r.request().method() === 'PUT' && r.url().includes('/confirmation'),
    );
    await page.keyboard.press('z');
    expect((await response).ok()).toBe(true);
    await expect.poll(() => reading).toBe(true);
    const queue = await api<{ items: { id: string }[] }>(`/projects/${id}/review?kind=line`);
    expect(queue.items.map((item) => item.id)).toContain('line/' + first);
    const waiting = '확정을 되돌리는 중입니다.';
    const changed = expect(status).not.toContainText(waiting, { timeout: 3000 });
    await changed.catch(() => undefined);
    message = await status.innerText();
    console.info('Q57', message);
  } finally {
    release();
    await unrouteSettled(page);
  }
  await expect(reject).toBeEnabled();
  test.fail(true, 'Q57 서버가 되돌린 뒤에도 목록을 기다리는 동안 되돌리는 중이라고 합니다.');
  expect(message).not.toContain('확정을 되돌리는 중입니다.');
});

for (const mode of ['전송 전', '저장 뒤', '목록 지연', '다른 사람의 변경']) {
  test(`불량 없음 응답 끊김 · ${mode}`, async ({ page }) => {
    const { id } = await api<{ id: string }>('/projects', { task: 'detection', name: mode });
    const base = `/projects/${id}`;
    await api(base + '/labels', { name: '긁힘' });
    await upload(
      id,
      [0, 1].map((i) => ({ name: `part-${i}.png`, buffer: blobPhoto(i + 3).buffer })),
    );
    await page.goto(`/p/${id}/data`);
    await expect(page.getByRole('button', { name: '불량 없음', exact: true })).toBeEnabled();
    await expect(page.locator('.stage')).toHaveAttribute('aria-busy', 'false');
    await waitForMarks(page);
    await waitForSeen(page);
    const current = page.locator('.strip [aria-current="true"]');
    const name = await current.getAttribute('aria-label');
    const before = await photosOf(id);
    const first = before.find((p) => p.name === name)!;
    const other = before.find((p) => p.name !== name)!;
    const retry = page.getByRole('button', { name: '다시 저장' });
    const line = page.locator('.save-line');
    const attempts: number[] = [];
    let release!: () => void;
    const held = new Promise<void>((resolve) => {
      release = resolve;
    });
    let checking = false;
    page.on('request', (r) => {
      if (r.method() === 'PUT' && r.url().endsWith('/annotation'))
        attempts.push(r.postDataJSON().revision);
    });
    await page.route('**/photos/counts', async (route) => {
      if (attempts.length) {
        checking = true;
        if (mode === '목록 지연') await held;
      }
      await route.fallback();
    });
    await page.route(
      '**/annotation',
      async (r) => {
        if (mode === '저장 뒤') expect((await r.fetch()).ok()).toBe(true);
        await r.abort('connectionreset');
      },
      { times: 1 },
    );
    try {
      await page.keyboard.press('Shift+N');
      await expect.poll(() => checking).toBe(true);
      if (mode === '목록 지연') {
        const visible = await retry
          .waitFor({ timeout: 16_000 })
          .then(() => true)
          .catch(() => false);
        console.info(mode, await line.innerText(), visible, attempts);
        expect(await photosOf(id)).toEqual(before);
        await expect(current).toHaveAttribute('aria-label', first.name);
        await expect(line).not.toContainText('저장됨');
        release();
      }
      if (mode !== '저장 뒤') {
        await expect(retry).toBeVisible();
        expect(attempts).toEqual([first.revision]);
        await expect(current).toHaveAttribute('aria-label', first.name);
        expect(await photosOf(id)).toEqual(before);
        if (mode === '다른 사람의 변경') {
          await api(
            `${base}/photos/${first.id}/annotation`,
            {
              revision: first.revision,
              reviewed: true,
              boxes: [{ id: 'other', cls: '긁힘', x: 15, y: 25, w: 30, h: 31 }],
            },
            'PUT',
          );
        }
        await retry.click();
        if (mode === '다른 사람의 변경')
          await expect(line).toContainText('최신 박스를 불러왔습니다');
        else await expect(line).toContainText('저장됨');
        await page.keyboard.press(']');
      }
      await expect(page.locator('.nav-pos')).toHaveText('2 / 2');
      await expect(line).not.toContainText('저장됨');
      const after = await photosOf(id);
      const saved = after.find((p) => p.id === first.id)!;
      expect(after.find((p) => p.id === other.id)).toEqual(other);
      expect(saved.reviewed).toBe(true);
      expect(saved.revision).toBe(first.revision + 1);
      expect(saved.boxes).toHaveLength(mode === '다른 사람의 변경' ? 1 : 0);
      expect(attempts).toEqual(Array(mode === '저장 뒤' ? 1 : 2).fill(first.revision));
      const reviewed = after.map((p) => p.reviewed);
      console.info(mode, attempts, reviewed, await line.innerText());
    } finally {
      release();
      await unrouteSettled(page);
    }
  });
}
