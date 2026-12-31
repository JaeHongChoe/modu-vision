import { test, expect, type Page } from '@playwright/test';
import { emptyRaster, replay } from '../src/domain/mask';
import type { MaskStroke } from '../src/api/segmentation';
import { api, upload } from './site-helpers';
import { png } from './images';
import { photosOf } from './label-photos';

async function make(width = 240, height = 160) {
  const { id } = await api<{ id: string }>('/projects', {
    task: 'segmentation',
    name: '획 대조 ' + Date.now(),
  });
  for (const name of ['점', '선']) await api('/projects/' + id + '/labels', { name });
  await upload(id, [{ name: 'pixel.png', buffer: png(width, () => [120, 90, 75], height) }]);
  const [photo] = await photosOf(id);
  return { id, path: '/projects/' + id + '/photos/' + photo!.id + '/mask' };
}

const area = (page: Page) => page.getByRole('application', { name: /마스크 편집 영역/ });
const save = (page: Page) => page.getByRole('button', { name: '저장', exact: true });
async function paint(page: Page, x: number) {
  await expect(area(page)).toHaveAttribute('aria-busy', 'false');
  const b = (await area(page).boundingBox())!;
  await page.mouse.move(b.x + b.width * x, b.y + b.height * 0.3);
  await page.mouse.down();
  await page.mouse.move(b.x + b.width * x, b.y + b.height * 0.7, { steps: 5 });
  await page.mouse.up();
}

for (const reopen of [false, true]) {
  test(`다른 사람이 먼저 저장하면 ${reopen ? '다시 열어도' : '그 자리에서'} 처음 그린 획을 복원한다`, async ({
    page,
  }) => {
    const { id, path } = await make();
    const url = '/p/' + id + '/data';
    await page.goto(url);
    await paint(page, 0.32);
    await expect(page.getByText('저장 전 1획')).toBeVisible();
    await api(
      path,
      {
        revision: 0,
        reviewed: false,
        base: 'current',
        strokes: [
          {
            kind: 'rectangle',
            cls: '선',
            points: [
              [1, 1],
              [7, 7],
            ],
          },
        ],
      },
      'PUT',
    );
    await save(page).click();
    const restore = page.getByRole('button', { name: '획 복원', exact: true });
    await expect(restore).toBeEnabled();
    await expect(page.getByText(/그 뒤에 다른 곳에서 이 사진의 영역이 바뀌었습니다/)).toBeVisible();
    await paint(page, 0.71);
    await expect(restore).toBeEnabled();
    if (reopen) {
      await page.goto('/');
      await page.goto(url);
    }
    await restore.click();
    await expect(page.getByText('저장 전 1획')).toBeVisible();
    expect((await photosOf(id))[0]?.revision).toBe(1);
    const sent = page.waitForRequest((r) => r.url().endsWith(path) && r.method() === 'PUT');
    await save(page).click();
    const body = (await sent).postDataJSON() as { strokes: MaskStroke[] };
    expect(body.strokes).toHaveLength(1);
    expect(body.strokes[0]!.points[0]![0]).toBeLessThan(120);
    await expect.poll(async () => (await photosOf(id))[0]?.maskClasses).toEqual(['선', '점']);
  });
}

test('첫 복구본 조회만 키 입력을 막고 같은 사진을 다시 조회할 때는 다시 실행을 받는다', async ({
  page,
}) => {
  const { id } = await make();
  const [photo] = await photosOf(id);
  await page.goto('/p/' + id + '/data');
  await page.evaluate(() => {
    window.addEventListener('mv-mask-recovery-change', () => {
      document.documentElement.dataset.recorded = 'yes';
    });
  });
  await paint(page, 0.32);
  await expect(page.locator('html')).toHaveAttribute('data-recorded', 'yes');
  // 실제 편집기에서 이 사진의 복구본 목록만 붙잡는다. 다른 사진 조회와 쓰기는 그대로 둔다.
  await page.addInitScript(
    (base) => {
      const keys = IDBObjectStore.prototype.getAllKeys;
      let reads = 0;
      IDBObjectStore.prototype.getAllKeys = function (query, count) {
        if (query instanceof IDBKeyRange && query.lower === base) {
          const tx = this.transaction;
          tx.addEventListener('complete', (event) => {
            event.stopImmediatePropagation();
            document.documentElement.dataset.reads = String(++reads);
            window.addEventListener('release-read', () => tx.oncomplete?.call(tx, event), {
              once: true,
            });
          });
        }
        return keys.call(this, query, count);
      };
    },
    id + '/' + photo!.id,
  );
  const release = () => page.evaluate(() => window.dispatchEvent(new Event('release-read')));
  const pending = (n: number) =>
    expect(page.locator('html')).toHaveAttribute('data-reads', String(n));
  await page.reload();
  await pending(1);
  await expect(area(page)).toHaveAttribute('aria-busy', 'false');
  const redo = () =>
    page.evaluate(() => {
      const event = new KeyboardEvent('keydown', {
        key: 'Z',
        ctrlKey: true,
        shiftKey: true,
        cancelable: true,
      });
      window.dispatchEvent(event);
      return event.defaultPrevented;
    });
  expect(await redo()).toBe(false);
  await release();
  await page.getByRole('button', { name: '획 복원', exact: true }).click();
  await expect(page.getByText('저장 전 1획')).toBeVisible();
  await page.keyboard.press('Control+z');
  await pending(2);
  expect(await redo()).toBe(true);
  await expect(page.getByText('저장 전 1획')).toBeVisible();
  await release();
  await expect(save(page)).toBeEnabled();
});

test('복구본 저장소가 응답하지 않아도 서버로 보낸다', async ({ page }) => {
  const { id } = await make();
  await page.goto('/p/' + id + '/data');
  await paint(page, 0.35);
  await expect(save(page)).toBeEnabled();
  await page.evaluate(() => {
    indexedDB.open = () => ({}) as IDBOpenDBRequest;
  });
  await save(page).click();
  await expect.poll(async () => (await photosOf(id))[0]?.revision, { timeout: 5000 }).toBe(1);
});

test('모든 도구에서 편집기와 서버의 실제 PNG가 픽셀마다 일치한다', async ({ page }) => {
  await page.goto('/');
  let seed = 173;
  const random = (n: number) => {
    seed = (Math.imul(1664525, seed) + 1013904223) >>> 0;
    return (n * seed) / 4294967296;
  };
  for (const [w, h] of [
    [63, 55],
    [180, 128],
    [417, 259],
  ] as const) {
    const { path } = await make(w, h);
    const point = (): [number, number] => [random(w), random(h)];
    let expected = { raster: emptyRaster(w, h), palette: [] as string[] };
    const groups: MaskStroke[][] = [
      [{ kind: 'rectangle', cls: '점', points: [[0, 0], point()] }],
      [{ kind: 'polygon', cls: '선', points: [point(), [w, 0], point(), point(), [0, h]] }],
      ...[1, 2, 5, 8, 17].map((diameter): MaskStroke[] => [
        { kind: 'brush', cls: '점', diameter, points: [[w, h], point(), point(), [0, 0]] },
        { kind: 'brush', cls: '선', diameter, points: [point()] },
      ]),
      [{ kind: 'brush', cls: null, diameter: 6, points: [[0, 0], point(), [w, h]] }],
      [{ kind: 'polygon', cls: null, points: [point(), [0, h], point(), point()] }],
    ];
    for (const [revision, strokes] of groups.entries()) {
      expected = replay(expected.raster, expected.palette, strokes);
      const { photo } = await api<{ photo: { revision: number; maskClasses: string[] } }>(
        path,
        { revision, reviewed: false, base: 'current', strokes },
        'PUT',
      );
      expect(photo.maskClasses).toEqual(expected.palette);
      const indices = await page.evaluate(
        async (url) => {
          const response = await fetch(url);
          const bitmap = await createImageBitmap(await response.blob());
          const c = document.createElement('canvas');
          c.width = bitmap.width;
          c.height = bitmap.height;
          const ctx = c.getContext('2d')!;
          ctx.drawImage(bitmap, 0, 0);
          bitmap.close();
          const pixels = ctx.getImageData(0, 0, c.width, c.height).data;
          return Array.from(pixels.filter((_, i) => i % 4 === 0));
        },
        '/api/v2' + path + '?expectedRevision=' + photo.revision,
      );
      expect(indices.length).toBe(w * h);
      expect(
        indices.findIndex((v, i) => v !== expected.raster.data[i]),
        `${w} × ${h}, ${revision}`,
      ).toBe(-1);
    }
  }
});

/** 연결이 끊겼다 이어진 때처럼 사진 목록을 다시 읽는다. */
async function readListAgain(page: Page, id: string) {
  const list = page.waitForResponse(
    (r) =>
      r.request().method() === 'GET' &&
      new URL(r.url()).pathname.endsWith(`/projects/${id}/photos`),
  );
  await page.evaluate(() => {
    window.dispatchEvent(new Event('offline'));
    window.dispatchEvent(new Event('online'));
  });
  await (await list).finished();
  await page.waitForTimeout(500);
}
/** 다른 사람이 앞의 영역을 지우고 오른쪽 위를 칠해 저장한다. */
const paintedByAnother = (path: string, revision: number) =>
  api(
    path,
    {
      revision,
      reviewed: false,
      base: 'empty',
      strokes: [
        {
          kind: 'rectangle',
          cls: '선',
          points: [
            [200, 5],
            [235, 40],
          ],
        },
      ],
    },
    'PUT',
  );
/** 내가 칠한 곳과 다른 사람이 칠한 곳에 지금 색이 있는가 */
const colored = (page: Page) =>
  area(page)
    .locator('canvas')
    .first()
    .evaluate((c: HTMLCanvasElement) => {
      const at = (x: number, y: number) =>
        c.getContext('2d')!.getImageData(Math.round(x * c.width), Math.round(y * c.height), 1, 1)
          .data[3]! > 0;
      return { mine: at(0.32, 0.5), theirs: at(0.9, 0.1) };
    });
const overtaken = (page: Page) =>
  page.getByText(/저장한 뒤 다른 곳에서 이 사진의 마스크를 수정했습니다/).first();

// 박스의 같은 사례는 proposal-boxes.spec.ts에 있다 (R822).
for (const how of ['저장', '확인'] as const)
  test(`마스크 ${how}의 답보다 먼저 다른 사람의 새 마스크를 읽어도 그린 획은 그대로이고, 답이 오면 바뀌었다고 말한 뒤 새 마스크를 보인다`, async ({
    page,
  }) => {
    const { id, path } = await make();
    let release = () => {};
    const held = new Promise<void>((resolve) => (release = resolve));
    let answered = false;
    await page.route('**' + path, async (route) => {
      if (route.request().method() !== 'PUT') return route.fallback();
      const response = await route.fetch();
      answered = true;
      await held;
      await route.fulfill({ response });
    });
    await page.goto('/p/' + id + '/data');
    await paint(page, 0.32);
    await expect(page.getByText('저장 전 1획')).toBeVisible();
    await expect.poll(() => colored(page)).toEqual({ mine: true, theirs: false });
    try {
      if (how === '저장') await save(page).click();
      else await page.keyboard.press('c');
      await expect.poll(() => answered).toBe(true);
      await paintedByAnother(path, 1);
      await readListAgain(page, id);
      expect(await colored(page)).toEqual({ mine: true, theirs: false });
      await expect(overtaken(page)).toHaveCount(0);
    } finally {
      release();
    }
    await expect(overtaken(page)).toBeVisible();
    await expect.poll(() => colored(page)).toEqual({ mine: false, theirs: true });
    await expect(page.locator('.toast', { hasText: /저장했습니다|확인/ })).toHaveCount(0);
    expect((await photosOf(id))[0]).toMatchObject({ revision: 2, reviewed: false });
    // 그린 획은 잃지 않는다.
    await page.getByRole('button', { name: '획 복원', exact: true }).click();
    await expect.poll(() => colored(page)).toEqual({ mine: true, theirs: true });
  });

test('저장하지 않은 획은 다른 사람의 새 마스크를 읽어도 그대로이고, 저장이 거절될 때 바뀌었다고 말한다', async ({
  page,
}) => {
  const { id, path } = await make();
  await page.goto('/p/' + id + '/data');
  await paint(page, 0.32);
  await expect(page.getByText('저장 전 1획')).toBeVisible();
  await paintedByAnother(path, 0);
  await readListAgain(page, id);
  await expect(page.getByText('저장 전 1획')).toBeVisible();
  expect(await colored(page)).toEqual({ mine: true, theirs: false });
  await save(page).click();
  await expect(
    page.getByText(/다른 곳에서 이 사진의 마스크를 먼저 수정했습니다/).first(),
  ).toBeVisible();
  await expect.poll(() => colored(page)).toEqual({ mine: false, theirs: true });
  await expect(page.getByRole('button', { name: '획 복원', exact: true })).toBeVisible();
});
