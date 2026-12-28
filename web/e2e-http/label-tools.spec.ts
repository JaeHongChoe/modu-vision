import { existsSync, readdirSync, readFileSync, renameSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test, type Page, type Locator } from '@playwright/test';
import { api, upload } from './site-helpers';
import { png } from './images';
import { blobPhoto, padPhoto, photosOf, SIDE } from './label-photos';

// 박스·영역 편집기의 도구 (실제 서버): 작은 박스, 겹친 박스, 새 박스의 모양, 사각형·다각형, 이어지는 도구와 배율,
// 종류의 이름이 바뀌거나 없어진 뒤의 저장. 화면만 보지 않고 서버에 저장된 값을 읽는다. 사진은 모두 합성이다.

type StoredBox = { id: string; cls: string; x: number; y: number; w: number; h: number } & {
  rotated?: { angle: number };
};
type Stored = {
  id: string;
  revision: number;
  reviewed: boolean;
  boxes?: StoredBox[];
  maskClasses?: string[];
  defectPixels?: Record<string, number>;
};

test.describe.configure({ timeout: 60_000 });

const stage = (page: Page) => page.getByRole('group', { name: /마우스로 드래그/ });
const mask = (page: Page) => page.getByRole('application', { name: /마스크 편집 영역/ });
const boxes = (page: Page) => page.locator('.stage button.box:not(.proposal)');
const toast = (page: Page) => page.locator('.toast');
const line = (page: Page) => page.locator('.save-line');
const undo = (page: Page) => page.getByRole('button', { name: '되돌리기', exact: true });
const percent = (page: Page) => page.getByLabel(/^배율 \d+%$/);
const tool = (page: Page, name: string) =>
  page.getByRole('radiogroup', { name: '도구', exact: true }).getByRole('radio', { name });
const askKind = (page: Page) => page.locator('.kind-gone');
/** 다른 사람이 바꾼 사진에서 저장된 박스를 고친 내용을 버렸다는 문장. 확인을 누를 때까지 있다. */
const dropped = (page: Page) => page.locator('.stored-dropped');
const DROPPED =
  '그 사이 다른 사람이 이 사진을 바꿔, 저장된 박스를 고친 내용은 반영하지 않았습니다.';
const saw = (page: Page) =>
  dropped(page).getByRole('button', { name: '확인', exact: true }).click();
/** 이 브라우저에 남긴 박스와 적어 둔 것 */
const keptHere = (page: Page) =>
  page.evaluate(() =>
    Object.entries(localStorage)
      .filter(([k]) => k.startsWith('mv-box-'))
      .map(
        ([, v]) => JSON.parse(v) as { boxes: { id: string }[]; revision: number; lost: boolean },
      ),
  );

const flat = (w: number, h: number) =>
  png(w, (x, y) => [190 + ((x + y) % 5), 192 + ((x * 3 + y) % 5), 194], h);
const large = (() => {
  let made: Buffer | undefined;
  return () => (made ??= flat(2400, 1800));
})();
const small = (count: number) =>
  Array.from({ length: count }, (_, i) => ({
    name: `part-${i}.png`,
    buffer: blobPhoto(i + 3).buffer,
  }));

async function project(
  task: 'detection' | 'segmentation',
  name: string,
  photos: { name: string; buffer: Buffer }[],
  classes = ['긁힘', '이물'],
) {
  const { id } = await api<{ id: string }>('/projects', { task, name });
  for (const c of classes) await api(`/projects/${id}/labels`, { name: c });
  await upload(id, photos);
  return id;
}
const photo = async (id: string, n: number) => ((await photosOf(id)) as Stored[])[n - 1]!;
async function put(id: string, n: number, list: StoredBox[], reviewed = false) {
  const p = await photo(id, n);
  await api(
    `/projects/${id}/photos/${p.id}/annotation`,
    { revision: p.revision, reviewed, boxes: list },
    'PUT',
  );
}
const rename = (id: string, from: string, name: string) =>
  api(`/projects/${id}/labels?label=${encodeURIComponent(from)}`, { name }, 'PATCH');
const remove = (id: string, name: string) =>
  api(`/projects/${id}/labels?label=${encodeURIComponent(name)}`, undefined, 'DELETE');
const kinds = (id: string, n: number) => async () =>
  (await photo(id, n)).boxes!.map((b) => b.cls).sort();

async function open(page: Page, id: string) {
  await page.addInitScript((p) => localStorage.setItem(`mv.drafts.auto.${p}`, 'off'), id);
  await page.goto(`/p/${id}/data`);
  await ready(page);
}
const ready = (page: Page) =>
  expect(stage(page).or(mask(page))).toHaveAttribute('aria-busy', 'false', { timeout: 20_000 });
async function at(page: Page, n: number, of: number) {
  await expect(page.locator('.nav-pos')).toHaveText(`${n} / ${of}`);
  await ready(page);
}
/** 사진 안의 자리 (0–1) → 화면 좌표 */
async function spot(page: Page, [x, y]: [number, number]) {
  const r = (await stage(page).or(mask(page)).boundingBox())!;
  return [r.x + r.width * x, r.y + r.height * y] as const;
}
async function pull(page: Page, from: readonly [number, number], to: readonly [number, number]) {
  await page.mouse.move(...from);
  await page.mouse.down();
  await page.mouse.move(...to, { steps: 5 });
  await page.mouse.up();
}
const drag = async (page: Page, from: [number, number], to: [number, number]) =>
  pull(page, await spot(page, from), await spot(page, to));
const rect = async (l: Locator) => (await l.boundingBox())!;
const visible = async (page: Page, l: Locator) => {
  const r = await rect(l);
  const { width, height } = page.viewportSize()!;
  expect(r.y).toBeGreaterThanOrEqual(0);
  expect(r.y + r.height).toBeLessThanOrEqual(height);
  expect(r.x + r.width).toBeLessThanOrEqual(width);
};

for (const viewport of [
  { width: 1366, height: 768 },
  { width: 1920, height: 1080 },
]) {
  test.describe(`${viewport.width}x${viewport.height}`, () => {
    test.use({ viewport });

    for (const view of ['맞춤', '100%'] as const) {
      test(`작은 박스 16 px (${view}): 손잡이와 이름은 바깥에 있고, 안에서 끌면 옮기고, 손잡이로만 크기를 바꾼다`, async ({
        page,
      }) => {
        const id = await project('detection', '작은 박스', [
          { name: 'large.png', buffer: large() },
        ]);
        await open(page, id);
        const fitted = Number(await page.locator('.zs-viewport').getAttribute('data-zoom'));
        const side = Math.round(16 / (view === '맞춤' ? fitted : 1));
        const x = 1200 - Math.round(side / 2);
        const y = 900 - Math.round(side / 2);
        await put(id, 1, [{ id: 'tiny', cls: '긁힘', x, y, w: side, h: side }]);
        await page.reload();
        await ready(page);
        if (view === '100%') await page.keyboard.press('Shift+0');
        const box = boxes(page).first();
        await box.click();
        await expect(box).toHaveClass(/sel/);
        const inner = await rect(box);
        expect(Math.round(inner.width)).toBe(16);
        const parts = [box.locator('.box-caption')];
        for (const c of ['nw', 'ne', 'sw', 'se']) parts.push(box.locator(`.corner-handle.${c}`));
        for (const part of parts) {
          const r = await rect(part);
          const apart =
            r.x >= inner.x + inner.width ||
            r.x + r.width <= inner.x ||
            r.y >= inner.y + inner.height ||
            r.y + r.height <= inner.y;
          expect(apart, JSON.stringify({ r, inner })).toBe(true);
        }
        // 박스 안의 어느 자리에서 끌어도 옮긴다 (모서리 2 px 안쪽까지).
        const scale = view === '맞춤' ? fitted : 1;
        let left = x;
        for (const [dx, dy] of [
          [8, 8],
          [2, 2],
          [14, 14],
        ] as const) {
          const now = await rect(box);
          await pull(page, [now.x + dx, now.y + dy], [now.x + dx + 30, now.y + dy]);
          left += 30 / scale;
          await expect
            .poll(async () => Math.abs((await photo(id, 1)).boxes![0]!.x - left))
            .toBeLessThan(3 / scale);
          const kept = (await photo(id, 1)).boxes![0]!;
          expect(kept.w).toBeCloseTo(side, 1);
          expect(kept.h).toBeCloseTo(side, 1);
        }
        const grip = await rect(box.locator('.corner-handle.se'));
        await pull(page, [grip.x + 5, grip.y + 5], [grip.x + 25, grip.y + 25]);
        await expect
          .poll(async () => (await photo(id, 1)).boxes![0]!.w)
          .toBeGreaterThan(side + 15 / scale);
        expect((await photo(id, 1)).boxes).toHaveLength(1);
      });
    }

    test('겹친 불량: Shift를 누른 채 끌면 다른 박스 안에서도 새 박스를 그리고, 그냥 끌면 옮긴다', async ({
      page,
    }) => {
      const id = await project('detection', '겹친 박스', small(2));
      await open(page, id);
      await drag(page, [0.2, 0.2], [0.8, 0.8]);
      await expect(boxes(page)).toHaveCount(1);
      await page.keyboard.down('Shift');
      await drag(page, [0.4, 0.4], [0.6, 0.6]);
      await page.keyboard.up('Shift');
      await expect(boxes(page)).toHaveCount(2);
      await expect.poll(async () => (await photo(id, 1)).boxes!.length).toBe(2);
      const [outer, inner] = (await photo(id, 1)).boxes!;
      expect(outer!.w).toBeGreaterThan(inner!.w * 2);
      expect(inner!.x).toBeGreaterThan(outer!.x);
      // 새로 그린 박스가 골라졌고, 바깥 박스는 그대로다.
      await expect(boxes(page).nth(1)).toHaveClass(/sel/);
      await expect(boxes(page).first()).not.toHaveClass(/sel/);
      // 그냥 끌면 옮기고, 겹쳐 그리는 방법을 한 번 알린다.
      await drag(page, [0.25, 0.7], [0.3, 0.75]);
      await expect(toast(page)).toContainText('Shift를 누른 채 끄십시오.');
      await visible(page, toast(page));
      await expect
        .poll(async () => (await photo(id, 1)).boxes![0]!.x)
        .toBeGreaterThan(outer!.x + 5);
      expect((await photo(id, 1)).boxes).toHaveLength(2);
      await page.waitForTimeout(3500);
      await expect(toast(page)).toHaveCount(0);
      await drag(page, [0.3, 0.7], [0.25, 0.7]);
      await expect(line(page)).toContainText('저장됨');
      await expect(toast(page)).toHaveCount(0);
      await page.keyboard.press('?');
      await expect(page.getByRole('dialog')).toContainText('다른 박스 안에서도 새 박스 그리기');
    });

    test('새 박스는 축 정렬이고, 한 사람이 고른 회전 박스는 그 브라우저의 그 프로젝트에만 남으며, 섞이면 보이는 곳에 알린다', async ({
      page,
      browser,
      baseURL,
    }) => {
      const id = await project('detection', '박스 모양', small(3));
      const r = { cx: 60, cy: 60, width: 40, height: 20, angle: 30 };
      const c = Math.cos(Math.PI / 6);
      const w = 40 * c + 20 * 0.5;
      const h = 40 * 0.5 + 20 * c;
      const turned = { x: 60 - w / 2, y: 60 - h / 2, w, h, rotated: r };
      await put(id, 1, [{ id: 'turned', cls: '긁힘', ...turned }], true);
      await put(
        id,
        2,
        [0, 1, 2].map((i) => ({ id: `up${i}`, cls: '긁힘', x: 10 + i * 50, y: 10, w: 30, h: 30 })),
        true,
      );
      await open(page, id);
      await at(page, 3, 3);
      const shape = (p: Page, name: string) =>
        p.getByRole('radiogroup', { name: '박스 모양' }).getByRole('radio', { name });
      await expect(shape(page, '축 정렬')).toBeChecked();
      const mixed = page.getByText('축 정렬 박스 3개와 회전 박스 1개가 섞여 있습니다.');
      await expect(mixed).toBeVisible();
      await visible(page, mixed);
      await drag(page, [0.2, 0.2], [0.4, 0.4]);
      await expect.poll(async () => (await photo(id, 3)).boxes!.length).toBe(1);
      expect((await photo(id, 3)).boxes![0]!.rotated ?? null).toBeNull();
      // 이 사람은 회전 박스를 고른다. 다시 열어도 이 프로젝트에서는 회전 박스다.
      await shape(page, '회전 박스').check({ force: true });
      await page.reload();
      await ready(page);
      await expect(shape(page, '회전 박스')).toBeChecked();
      const other = await project('detection', '다른 프로젝트', small(1));
      await open(page, other);
      await expect(shape(page, '축 정렬')).toBeChecked();
      // 다른 사람(다른 브라우저)은 축 정렬로 시작한다.
      const context = await browser.newContext({ baseURL: baseURL!, viewport });
      const next = await context.newPage();
      await open(next, id);
      await expect(shape(next, '축 정렬')).toBeChecked();
      await context.close();
    });

    test('사각형은 두 번 눌러도 끌어도 그려지고, 다른 도구로 지운 도형은 되돌리기로 돌아온다', async ({
      page,
    }) => {
      const id = await project('segmentation', '영역 도형', small(1));
      await open(page, id);
      await tool(page, '사각형').check({ force: true });
      const click = async (p: [number, number]) => page.mouse.click(...(await spot(page, p)));
      await click([0.2, 0.2]);
      await expect(page.getByText('맞은편 꼭짓점을 누르십시오.')).toBeVisible();
      expect(await undo(page).isEnabled()).toBe(false);
      await click([0.4, 0.4]);
      await expect(page.getByText('저장 전 1획')).toBeVisible();
      await drag(page, [0.6, 0.6], [0.8, 0.8]);
      await expect(page.getByText('저장 전 2획')).toBeVisible();
      await page.keyboard.press('Control+s');
      await expect(line(page)).toContainText('저장됨');
      const area = (await photo(id, 1)).defectPixels!['긁힘']!;
      expect(Math.abs(area - 2 * 48 * 32)).toBeLessThan(400);

      // 닫지 않은 다각형: 사진을 옮겨도 남고, 다른 도구를 고르면 알리고 지우고, 되돌리면 이어 그린다.
      await ready(page);
      await page.keyboard.press('p');
      for (const p of [
        [0.1, 0.6],
        [0.3, 0.6],
        [0.3, 0.9],
      ] as [number, number][])
        await click(p);
      const corners = page.locator('.mask-svg circle');
      await expect(corners).toHaveCount(3);
      const a = await spot(page, [0.5, 0.5]);
      await page.mouse.move(...a);
      await page.mouse.down({ button: 'middle' });
      await page.mouse.move(a[0] + 20, a[1] + 10, { steps: 3 });
      await page.mouse.up({ button: 'middle' });
      await expect(corners).toHaveCount(3);
      await tool(page, '브러시').check({ force: true });
      await expect(toast(page)).toContainText('마치지 않은 도형을 지웠습니다.');
      await expect(corners).toHaveCount(0);
      await undo(page).click();
      await expect(tool(page, '다각형')).toBeChecked();
      await expect(corners).toHaveCount(3);
      // 돌아온 도형에 초점이 있어 Enter가 되돌리기 단추를 다시 누르지 않는다.
      await expect(mask(page)).toBeFocused();
      await page.keyboard.press('Enter');
      await expect(page.getByText('저장 전 1획')).toBeVisible();
      // 초점이 편집 영역 밖에 있어도 Esc가 그리던 도형을 취소한다.
      await click([0.6, 0.6]);
      await expect(corners).toHaveCount(1);
      await page.locator('.strip button[aria-pressed="true"]').focus();
      await page.keyboard.press('Escape');
      await expect(corners).toHaveCount(0);
      // 첫 꼭짓점만 누른 사각형도 같다.
      await page.keyboard.press('r');
      await click([0.7, 0.2]);
      await page.keyboard.press('e');
      await expect(toast(page)).toContainText('마치지 않은 도형을 지웠습니다.');
      await page.keyboard.press('Control+z');
      await expect(tool(page, '사각형')).toBeChecked();
      await click([0.9, 0.4]);
      await expect(page.getByText('저장 전 2획')).toBeVisible();
    });

    test('영역 편집기의 도구·브러시 크기·배율은 다음 사진에 남고, 글자 키는 도구를 누른 뒤에도 동작한다', async ({
      page,
    }) => {
      const id = await project(
        'segmentation',
        '이어지는 도구',
        [0, 1, 2].map((i) => ({ name: `l${i}.png`, buffer: large() })),
      );
      await open(page, id);
      const size = page.getByLabel('브러시 크기');
      await expect(size).toHaveValue('8');
      await page.keyboard.press('Shift+0');
      await expect(percent(page)).toHaveText('100%');
      await page.keyboard.press('.');
      const grown = await size.inputValue();
      expect(Number(grown)).toBeGreaterThan(8);
      await drag(page, [0.45, 0.45], [0.5, 0.5]);
      await expect(page.getByText('저장 전 1획')).toBeVisible();
      // 초점이 도구 단추, 크기 막대, 표시 확인란에 있어도 글자 키가 동작한다.
      await tool(page, '지우개').click({ force: true });
      await page.keyboard.press('p');
      await expect(tool(page, '다각형')).toBeChecked();
      await page.keyboard.press('b');
      await size.focus();
      await page.keyboard.press('r');
      await expect(tool(page, '사각형')).toBeChecked();
      const shown = page.getByRole('checkbox', { name: '마스크 표시' });
      await shown.focus();
      await page.keyboard.press('c');
      await at(page, 2, 3);
      expect(await photo(id, 1)).toMatchObject({ reviewed: true, maskClasses: ['긁힘'] });
      await expect(tool(page, '사각형')).toBeChecked();
      await expect(size).toHaveValue(grown);
      await expect(percent(page)).toHaveText('100%');
      await page.keyboard.press('0');
      await page.keyboard.press(']');
      await at(page, 3, 3);
      await expect(percent(page)).not.toHaveText('100%');
      // 다시 열면 도구와 배율은 처음으로, 브러시 크기는 마지막으로 쓴 크기다.
      await page.reload();
      await ready(page);
      await expect(tool(page, '브러시')).toBeChecked();
      await expect(size).toHaveValue(grown);
    });

    test('보조 도구가 없는 서버에서는 고를 때 알리고, 안내는 사진을 가리지 않는다', async ({
      page,
    }) => {
      for (const task of ['segmentation', 'detection'] as const) {
        const id = await project(task, '보조 도구 없음', small(1));
        await page.route('**/label-drafts/engines', async (route) => {
          const response = await route.fetch();
          const json = await response.json();
          await route.fulfill({
            response,
            json: { ...json, outline: { ...json.outline, engine: 'grabcut' } },
          });
        });
        await open(page, id);
        await page.getByRole('button', { name: '보조 도구' }).click();
        const says = page
          .getByRole('alert')
          .getByText(/서버에서 보조 도구를 사용할 수 없습니다/)
          .or(page.locator('.assist-status [role=alert]'));
        await expect(says.first()).toContainText('서버에서 보조 도구를 사용할 수 없습니다.');
        await visible(page, says.first());
        const view = await rect(page.locator('.assist-pane .zs-viewport'));
        expect((await rect(page.locator('.assist-status'))).y).toBeGreaterThanOrEqual(
          view.y + view.height,
        );
        await expect(page.locator('.assist-pane .zs-notice')).toHaveCount(0);
        await page.getByRole('button', { name: '보조 도구' }).click();
        await ready(page);
      }
    });

    test('이름이 바뀐 종류: 저장하지 않은 박스가 새 이름으로 저장된다', async ({ page }) => {
      const id = await project('detection', '이름 바뀜', small(3));
      const at0 = { x: 10, y: 10, w: 30, h: 30 };
      await put(id, 1, [{ id: 'one', cls: '긁힘', ...at0 }]);
      await put(id, 3, [{ id: 'three', cls: '긁힘', ...at0 }]);
      await open(page, id);
      // 이 사진에도 그 종류의 박스가 저장되어 있다: 서버는 수정 번호가 다르다고 답한다.
      await page.waitForLoadState('networkidle');
      await rename(id, '긁힘', '스크래치');
      await drag(page, [0.5, 0.5], [0.7, 0.7]);
      await expect(toast(page)).toContainText("종류 '긁힘'의 이름이 '스크래치'로 바뀌어");
      await expect.poll(kinds(id, 1)).toEqual(['스크래치', '스크래치']);
      await expect(boxes(page)).toHaveCount(2);
      await expect(line(page)).toContainText('저장됨');
      // 되돌리기도 새 이름으로 동작한다.
      await page.keyboard.press('Control+z');
      await expect.poll(kinds(id, 1)).toEqual(['스크래치']);
      // 이 사진에는 그 종류의 박스가 없다: 서버는 종류를 거절한다. 다른 사진의 박스로 새 이름을 안다.
      await page.keyboard.press(']');
      await at(page, 2, 3);
      await rename(id, '스크래치', '흠집');
      await drag(page, [0.2, 0.2], [0.4, 0.4]);
      await expect(toast(page)).toContainText("종류 '스크래치'의 이름이 '흠집'으로 바뀌어");
      await expect.poll(kinds(id, 2)).toEqual(['흠집']);
      await expect(boxes(page)).toHaveCount(1);
      await expect(askKind(page)).toHaveCount(0);
      // 바뀐 이름을 안 채로 C를 눌러 확인한다.
      await page.keyboard.press('c');
      await expect.poll(async () => (await photo(id, 2)).reviewed).toBe(true);
    });

    test('없어진 종류: 박스가 남아 종류를 묻고, 화면을 떠났다 와도 남는다', async ({ page }) => {
      const id = await project('detection', '종류 없어짐', small(2));
      await open(page, id);
      // 화면이 처음 목록을 다 받은 뒤에 다른 사람이 종류를 지운다.
      await page.waitForLoadState('networkidle');
      await remove(id, '긁힘');
      await drag(page, [0.2, 0.2], [0.4, 0.4]);
      await expect(askKind(page)).toContainText(
        "박스 1개의 종류 '긁힘'이 목록에 없어 사진의 변경을 저장하지 못했습니다.",
      );
      await visible(page, askKind(page));
      await expect(boxes(page)).toHaveCount(1);
      await expect(page.getByRole('button', { name: '다시 저장' })).toHaveCount(0);
      // 다음 박스는 남아 있는 종류로 그려지지만, 사진의 저장은 첫 박스의 종류를 정한 뒤에 된다.
      await drag(page, [0.6, 0.6], [0.8, 0.8]);
      await expect(boxes(page)).toHaveCount(2);
      // 확인도 할 수 없다. 이유를 말한다.
      await page.keyboard.press('c');
      await expect(toast(page)).toContainText('종류가 목록에 없는 박스가 있습니다.');
      expect(await photo(id, 1)).toMatchObject({ reviewed: false, boxes: [] });
      // 다른 사진에서는 그 사진을 여는 단추가 있다.
      await page.keyboard.press(']');
      await at(page, 2, 2);
      await line(page).getByRole('button', { name: '1번 사진 열기' }).click();
      await at(page, 1, 2);
      await expect(boxes(page)).toHaveCount(2);
      // 화면을 떠날 때 버릴지 묻지 않고 남긴다.
      await page.waitForTimeout(600);
      await page.locator('a[href="/"]').first().click();
      await expect(page.locator('#main h1')).toHaveText('오늘');
      await expect(toast(page)).toContainText('이 브라우저에 남겼습니다.');
      await open(page, id);
      await expect(boxes(page)).toHaveCount(2);
      await expect(askKind(page)).toContainText("박스 1개의 종류 '긁힘'");
      await page.reload();
      await ready(page);
      await expect(boxes(page)).toHaveCount(2);
      await askKind(page).getByRole('combobox').selectOption('이물');
      await askKind(page).getByRole('button', { name: '이 종류로 저장' }).click();
      await expect.poll(kinds(id, 1)).toEqual(['이물', '이물']);
      await expect(askKind(page)).toHaveCount(0);
      expect((await photo(id, 1)).reviewed).toBe(false);
      await page.reload();
      await ready(page);
      await expect(boxes(page)).toHaveCount(2);
      await expect(line(page)).not.toContainText('저장하지 못했습니다');
    });
  });
}

for (const when of ['화면을 떠난 사이에', '종류를 묻기 전에'] as const)
  test(`${when} 다른 사람이 지운 박스는 남긴 박스와 함께 돌아오지 않고, 바뀐 사진은 확인 전이다`, async ({
    page,
  }) => {
    const id = await project('detection', '그 사이 바뀐 사진', small(2));
    const [a, b] = [
      { id: 'a', cls: '이물', x: 20, y: 20, w: 30, h: 30 },
      { id: 'b', cls: '이물', x: 180, y: 110, w: 30, h: 30 },
    ];
    await put(id, 1, [a, b], true);
    await put(id, 2, [a], true);
    const openFirst = async () => {
      await open(page, id);
      await page.waitForLoadState('networkidle');
      await page.locator('.strip button.thumb').first().click();
      await at(page, 1, 2);
    };
    await openFirst();
    await expect(boxes(page)).toHaveCount(2);
    await remove(id, '긁힘');
    if (when === '종류를 묻기 전에') await put(id, 1, [a], true);
    await drag(page, [0.35, 0.35], [0.5, 0.5]);
    await expect(askKind(page)).toContainText("박스 1개의 종류 '긁힘'");
    if (when === '화면을 떠난 사이에') {
      await expect(boxes(page)).toHaveCount(3);
      await page.locator('a[href="/"]').first().click();
      await expect(page.locator('#main h1')).toHaveText('오늘');
      await put(id, 1, [a], true);
      await openFirst();
      await expect(askKind(page)).toContainText("박스 1개의 종류 '긁힘'");
    }
    await expect(boxes(page)).toHaveCount(2);
    await expect(page.locator('.boxlist-head')).toContainText('확인 전');
    await askKind(page).getByRole('combobox').selectOption('이물');
    await askKind(page).getByRole('button', { name: '이 종류로 저장' }).click();
    await expect.poll(async () => (await photo(id, 1)).boxes).toHaveLength(2);
    const now = await photo(id, 1);
    expect(now.reviewed).toBe(false);
    expect(now.boxes!.map((x) => x.id)).toContain('a');
    expect(now.boxes!.map((x) => x.id)).not.toContain('b');
  });

for (const when of ['화면을 떠난 사이에', '열어 둔 사이에'] as const)
  test(`${when} 다른 사람이 바꾼 사진에서 저장된 박스를 고친 것만 남으면, 반영하지 않았다고 말하고 저장하지 않는다`, async ({
    page,
  }) => {
    const id = await project('detection', '고친 저장된 박스', small(2));
    const [a, b] = [
      { id: 'a', cls: '이물', x: 40, y: 40, w: 60, h: 50 },
      { id: 'b', cls: '이물', x: 170, y: 100, w: 50, h: 40 },
    ];
    await put(id, 1, [a, b], true);
    const openPhoto = async (n: number) => {
      await page
        .locator('.strip button.thumb')
        .nth(n - 1)
        .click();
      await at(page, n, 2);
    };
    await open(page, id);
    await page.waitForLoadState('networkidle');
    await openPhoto(1);
    const other = [
      { ...b, x: 150 },
      { ...a, x: 30 },
    ];
    const away = when === '화면을 떠난 사이에';
    await remove(id, '긁힘');
    if (!away) await put(id, 1, other, true);
    // 저장된 박스의 종류를, 그 사이 없어진 종류로 바꾼다.
    await boxes(page).first().click();
    await page.keyboard.press('1');
    if (away) {
      await expect(askKind(page)).toContainText("박스 1개의 종류 '긁힘'");
      await page.locator('a[href="/"]').first().click();
      await expect(page.locator('#main h1')).toHaveText('오늘');
      await put(id, 1, other, true);
      // 확인 전인 2번이 먼저 열린다: 다른 사진에서는 말하지 않는다.
      await open(page, id);
      await at(page, 2, 2);
      await page.waitForTimeout(1000);
      await expect(dropped(page)).toHaveCount(0);
      await openPhoto(1);
      await expect(dropped(page)).toContainText(DROPPED);
    } else await expect(line(page)).toContainText('다른 편집자가 사진을 수정했습니다.');
    await expect(boxes(page)).toHaveCount(2);
    await expect(askKind(page)).toHaveCount(0);
    await expect(page.locator('.boxlist-head')).toContainText('확인됨');
    await page.waitForTimeout(1000);
    await expect(line(page)).not.toContainText('저장됨');
    const now = await photo(id, 1);
    // 다른 사람의 박스와 확인이 그대로 있다.
    expect(now.reviewed).toBe(true);
    expect(now.boxes).toMatchObject(other);
    if (away) {
      // 확인을 누를 때까지 적어 두고, 다른 화면으로 떠날 때 묻지 않는다.
      expect(await keptHere(page)).toMatchObject([{ revision: now.revision, lost: true }]);
      await page.locator('a[href="/"]').first().click();
      await expect(page.locator('#main h1')).toHaveText('오늘');
      await open(page, id);
      await openPhoto(1);
      await expect(dropped(page)).toContainText(DROPPED);
      await saw(page);
    }
    await expect(dropped(page)).toHaveCount(0);
    expect(await keptHere(page)).toEqual([]);
    await open(page, id);
    await openPhoto(1);
    await page.waitForTimeout(700);
    await expect(dropped(page)).toHaveCount(0);
    expect(await photo(id, 1)).toEqual(now);
  });

test('저장된 박스를 고치고 새 박스도 그렸으면 새 박스만 남기고, 고친 내용은 반영하지 않았다고 말한다', async ({
  page,
}) => {
  const id = await project('detection', '고친 박스와 새 박스', small(1));
  const a = { id: 'a', cls: '이물', x: 40, y: 40, w: 60, h: 50 };
  await put(id, 1, [a], true);
  await open(page, id);
  await page.waitForLoadState('networkidle');
  await remove(id, '긁힘');
  await drag(page, [0.6, 0.6], [0.8, 0.8]);
  await expect(askKind(page)).toContainText("박스 1개의 종류 '긁힘'");
  await page.getByRole('button', { name: '1번 박스 삭제' }).click();
  await expect(boxes(page)).toHaveCount(1);
  await page.waitForTimeout(600);
  await page.locator('a[href="/"]').first().click();
  await expect(page.locator('#main h1')).toHaveText('오늘');
  await put(id, 1, [{ ...a, x: 30 }], true);
  await open(page, id);
  await expect(dropped(page)).toContainText(DROPPED);
  await expect(boxes(page)).toHaveCount(2);
  await expect(askKind(page)).toContainText("박스 1개의 종류 '긁힘'");
  expect(await photo(id, 1)).toMatchObject({ reviewed: true, boxes: [{ id: 'a', x: 30 }] });
  // 종류를 묻는 칸이 길어도, 편집 칸을 접어도 문장과 단추가 화면 안에 있다.
  const fold = page.getByRole('button', { name: '편집 칸 접기' });
  const unfold = page.getByRole('button', { name: '편집 칸 펼치기' });
  for (const [width, height] of [
    [1366, 768],
    [1920, 1080],
  ] as const) {
    await page.setViewportSize({ width, height });
    for (const button of [fold, unfold]) {
      await expect(async () => visible(page, dropped(page))).toPass({ timeout: 5000 });
      await button.click();
    }
  }
  // 확인을 누르면 다음에 열 때 남은 박스의 종류만 묻는다.
  await saw(page);
  await expect(dropped(page)).toHaveCount(0);
  expect(await keptHere(page)).toMatchObject([{ boxes: [{ id: 'a' }, {}], lost: false }]);
  await page.waitForTimeout(700);
  await page.locator('a[href="/"]').first().click();
  await expect(page.locator('#main h1')).toHaveText('오늘');
  await open(page, id);
  await expect(askKind(page)).toContainText("박스 1개의 종류 '긁힘'");
  await page.waitForTimeout(1000);
  await expect(dropped(page)).toHaveCount(0);
});

/**
 * 1번 사진의 저장된 박스를 없어진 종류로 바꾸고 떠난 뒤, 다른 사람이 그 사진을 바꿨다. 새 박스를 그리면 그것은 있는
 * 종류다. 2번이 확인 전이라 다시 열면 2번부터 나온다.
 */
async function changedByAnother(page: Page, name: string, draw = false) {
  const id = await project('detection', name, small(2));
  const a = { id: 'a', cls: '이물', x: 40, y: 40, w: 60, h: 50 };
  await put(id, 1, [a], true);
  await open(page, id);
  await page.waitForLoadState('networkidle');
  await page.locator('.strip button.thumb').first().click();
  await at(page, 1, 2);
  await remove(id, '긁힘');
  await boxes(page).first().click();
  await page.keyboard.press('1');
  await expect(askKind(page)).toContainText("박스 1개의 종류 '긁힘'");
  if (draw) {
    // 고른 박스를 놓아야 종류 단추가 다음 박스의 종류만 정한다.
    await page.keyboard.press('Escape');
    await page
      .locator('.det-side-classes')
      .getByRole('button', { name: '이물', exact: true })
      .click();
    await drag(page, [0.6, 0.6], [0.8, 0.8]);
    await expect(boxes(page)).toHaveCount(2);
    await expect.poll(async () => (await keptHere(page))[0]?.boxes.length).toBe(2);
  }
  await page.locator('a[href="/"]').first().click();
  await expect(page.locator('#main h1')).toHaveText('오늘');
  const other = [{ ...a, x: 30 }];
  await put(id, 1, other, true);
  return { id, other };
}

test('버린 변경의 문장은 다른 사진의 저장 알림에 밀려나지 않고, 확인을 누를 때까지 있다', async ({
  page,
}) => {
  const { id, other } = await changedByAnother(page, '버린 변경과 저장 알림');
  await open(page, id);
  await at(page, 2, 2);
  await drag(page, [0.2, 0.2], [0.4, 0.4]);
  await page.keyboard.press('[');
  await at(page, 1, 2);
  await expect(toast(page)).toContainText('2번 사진은 박스 1개가 저장되었고 확인 전입니다.');
  await page.waitForTimeout(5000);
  await expect(dropped(page)).toContainText(DROPPED);
  const now = await photo(id, 1);
  expect(now).toMatchObject({ reviewed: true, boxes: other });
  expect((await photo(id, 2)).boxes).toHaveLength(1);
  expect(await keptHere(page)).toMatchObject([{ revision: now.revision, lost: true }]);
  // 이 문장은 이 사진의 것이다.
  await page.keyboard.press(']');
  await at(page, 2, 2);
  await expect(dropped(page)).toHaveCount(0);
  await page.keyboard.press('[');
  await at(page, 1, 2);
  await saw(page);
  await expect(dropped(page)).toHaveCount(0);
  expect(await keptHere(page)).toEqual([]);
  expect(await photo(id, 1)).toEqual(now);
});

test('버린 변경의 확인을 이어서 두 번 눌러도 둘째 누름은 아래에 닿지 않는다', async ({ page }) => {
  const { id } = await changedByAnother(page, '이어서 두 번 누름');
  await open(page, id);
  await page.locator('.strip button.thumb').first().click();
  await at(page, 1, 2);
  const now = await photo(id, 1);
  let kept: [string, string] = ['', ''];
  for (const folded of [false, true]) {
    if (folded) {
      // 확인을 누르기 전으로 돌려, 접은 칸에서도 본다.
      await page.evaluate(([k, v]) => localStorage.setItem(k!, v!), kept);
      await page.reload();
      await page.locator('.strip button.thumb').first().click();
      await at(page, 1, 2);
      await page.getByRole('button', { name: '편집 칸 접기' }).click();
    }
    await expect(dropped(page)).toContainText(DROPPED);
    kept = await page.evaluate(() =>
      Object.entries(localStorage).find(([k]) => k.startsWith('mv-box-keep:'))!,
    );
    const button = dropped(page).getByRole('button', { name: '확인', exact: true });
    // 방금 나온 문장은 읽을 시간이 지난 뒤에 확인을 받는다.
    await expect(button).toBeEnabled();
    const r = await rect(button);
    const [x, y] = [r.x + r.width / 2, r.y + r.height / 2];
    await page.mouse.click(x, y);
    expect(await keptHere(page)).toEqual([]);
    await page.waitForTimeout(150);
    const under = await page.evaluate(
      ([px, py]) => {
        const el = document.elementFromPoint(px!, py!)?.closest('button');
        return { line: Boolean(el?.closest('.stored-dropped')), disabled: el?.disabled };
      },
      [x, y],
    );
    expect(under).toEqual({ line: true, disabled: true });
    await page.mouse.click(x, y);
    await expect(dropped(page)).toHaveCount(0, { timeout: 1000 });
  }
  expect(await photo(id, 1)).toEqual(now);
});

test('버린 변경의 확인은 같은 사진을 연 다른 창이 남긴 박스를 지우지 않는다', async ({
  page,
  context,
}) => {
  const { id } = await changedByAnother(page, '창 두 개');
  await api(`/projects/${id}/labels`, { name: '흠' });
  const second = await context.newPage();
  for (const p of [page, second]) {
    await open(p, id);
    await p.locator('.strip button.thumb').first().click();
    await at(p, 1, 2);
    await expect(dropped(p)).toContainText(DROPPED);
  }
  await second
    .locator('.det-side-classes')
    .getByRole('button', { name: '흠', exact: true })
    .click();
  await remove(id, '흠');
  await drag(second, [0.6, 0.6], [0.8, 0.8]);
  await expect(askKind(second)).toContainText("박스 1개의 종류 '흠'");
  await saw(page);
  await expect(dropped(page)).toHaveCount(0);
  expect(await keptHere(page)).toMatchObject([{ boxes: [{ id: 'a' }, {}], lost: false }]);
  await second.reload();
  await second.locator('.strip button.thumb').first().click();
  await at(second, 1, 2);
  await expect(askKind(second)).toContainText("박스 1개의 종류 '흠'");
});

test('버린 변경의 문장은 사진이 5초 늦게 나와도 그 사진과 함께 있다', async ({ page }) => {
  const { id, other } = await changedByAnother(page, '늦게 나오는 사진');
  const { id: first } = await photo(id, 1);
  await page.route(`**/${first}/**`, async (route) => {
    if (
      route.request().resourceType() === 'image' ||
      /original|rendition/.test(route.request().url())
    )
      await new Promise((done) => setTimeout(done, 5000));
    await route.continue();
  });
  await open(page, id);
  await at(page, 2, 2);
  await page.locator('.strip button.thumb').first().click();
  await expect(page.locator('.nav-pos')).toHaveText('1 / 2');
  await page.waitForTimeout(3500);
  await expect(stage(page)).toHaveAttribute('aria-busy', 'true');
  await at(page, 1, 2);
  await expect(dropped(page)).toContainText(DROPPED);
  const now = await photo(id, 1);
  expect(now).toMatchObject({ reviewed: true, boxes: other });
  expect(await keptHere(page)).toMatchObject([{ revision: now.revision, lost: true }]);
});

test('새 박스가 뒤에서 저장되고 그 사진을 열지 않은 채 떠나도, 버린 변경을 다음에 말한다', async ({
  page,
}) => {
  const { id } = await changedByAnother(page, '뒤에서 저장된 박스', true);
  await open(page, id);
  await at(page, 2, 2);
  await expect.poll(async () => (await photo(id, 1)).boxes).toHaveLength(2);
  const now = await photo(id, 1);
  expect(now.reviewed).toBe(false);
  expect(now.boxes![0]).toMatchObject({ id: 'a', cls: '이물', x: 30 });
  await expect
    .poll(() => keptHere(page))
    .toMatchObject([{ boxes: [{ id: 'a' }, {}], revision: now.revision, lost: true }]);
  // 저장하지 않은 변경이 아니다: 묻지 않고 떠난다.
  await page.locator('a[href="/"]').first().click();
  await expect(page.locator('#main h1')).toHaveText('오늘');
  await open(page, id);
  await page.locator('.strip button.thumb').first().click();
  await at(page, 1, 2);
  await expect(dropped(page)).toContainText(DROPPED);
  await expect(boxes(page)).toHaveCount(2);
  await saw(page);
  expect(await keptHere(page)).toEqual([]);
  await open(page, id);
  await page.locator('.strip button.thumb').first().click();
  await at(page, 1, 2);
  await page.waitForTimeout(700);
  await expect(dropped(page)).toHaveCount(0);
  // 문장도 확인도 서버의 것을 바꾸지 않았다.
  expect(await photo(id, 1)).toEqual(now);
});

test('없어진 사진에 남긴 박스는 지우고, 프로젝트는 일주일 뒤에도 찾지 못할 때만 지운다', async ({
  page,
}) => {
  const id = await project('detection', '지울 사진', small(3));
  const other = await project('detection', '남을 프로젝트', small(1));
  /** 이 브라우저에 박스를 남긴 사진 */
  const left = () =>
    page.evaluate(() =>
      Object.keys(localStorage)
        .filter((k) => k.startsWith('mv-box-keep:'))
        .map((k) => k.split('/').at(-1)!)
        .sort(),
    );
  const keep = async (project: string) => {
    await open(page, project);
    await page.waitForLoadState('networkidle');
    await remove(project, '긁힘');
    await drag(page, [0.2, 0.2], [0.4, 0.4]);
    await expect(askKind(page)).toContainText("박스 1개의 종류 '긁힘'");
    await page.locator('a[href="/"]').first().click();
    await expect(page.locator('#main h1')).toHaveText('오늘');
  };
  await keep(id);
  await keep(other);
  const [first, second] = (await photosOf(id)).map((p) => p.id);
  const stays = (await photosOf(other))[0]!.id;
  // 같은 프로젝트의 둘째 사진에도 남은 박스가 있다.
  await page.evaluate(
    ([from, to]) => {
      const key = Object.keys(localStorage).find((k) => k.endsWith(`/${from}`))!;
      localStorage.setItem(key.replace(from!, to!), localStorage.getItem(key)!);
    },
    [first, second],
  );
  await expect.poll(left).toEqual([first, second, stays].sort());
  // 사진이 없어졌다: 그 프로젝트를 열면 지운다. 있는 사진과 다른 프로젝트의 것은 그대로다.
  await api(`/projects/${id}/photos/${first}`, undefined, 'DELETE');
  await open(page, id);
  await expect.poll(left).toEqual([second, stays].sort());
  /** 서버가 이 프로젝트를 처음 찾지 못한 때 */
  const since = () =>
    page.evaluate((x) => {
      const key = Object.keys(localStorage).find((k) => k.startsWith('mv-box-gone:'));
      return key?.includes(x) ? Number(localStorage.getItem(key)) : null;
    }, id);
  const age = (days: number) =>
    page.evaluate((ms) => {
      const key = Object.keys(localStorage).find((k) => k.startsWith('mv-box-gone:'))!;
      localStorage.setItem(key, String(Date.now() - ms));
    }, days * 86_400_000);
  const today = async () => {
    const answer = page.waitForResponse((r) =>
      new URL(r.url()).pathname.endsWith(`/projects/${id}`),
    );
    await page.goto('/');
    return (await answer).status();
  };
  const temporary = process.env.MV_E2E_TMP!;
  const projects = join(temporary, 'projects');
  const folder = readdirSync(projects).find((dir) => {
    const file = join(projects, dir, 'project.json');
    return existsSync(file) && readFileSync(file, 'utf8').includes(id);
  })!;
  // 프로젝트의 파일을 잠시 읽지 못한다: 서버가 그렇게 답하므로 없어진 것으로 세지 않는다.
  const file = join(projects, folder, 'project.json');
  renameSync(file, `${file}.away`);
  try {
    expect(await today()).toBe(503);
    await page.waitForTimeout(500);
    expect(await since()).toBeNull();
    expect(await left()).toEqual([second, stays].sort());
  } finally {
    renameSync(`${file}.away`, file);
  }
  // 폴더가 잠시 보이지 않는다: 서버는 없다고 답하지만, 돌아올 수 있으므로 지우지 않는다.
  const away = join(temporary, `away-${folder}`);
  renameSync(join(projects, folder), away);
  try {
    expect(await today()).toBe(404);
    await expect.poll(since).not.toBeNull();
    await age(6);
    expect(await today()).toBe(404);
    await page.waitForTimeout(500);
    expect(await left()).toEqual([second, stays].sort());
  } finally {
    renameSync(away, join(projects, folder));
  }
  // 다시 찾으면 처음부터 센다. 박스는 그대로 있다.
  await page.goto('/');
  await expect.poll(since).toBeNull();
  expect(await left()).toEqual([second, stays].sort());
  await open(page, id);
  await expect(askKind(page)).toContainText("박스 1개의 종류 '긁힘'");
  // 정말 없어졌다: 처음에는 남고, 일주일이 지난 뒤에도 없으면 지운다.
  await api(`/projects/${id}`, undefined, 'DELETE');
  expect(await today()).toBe(404);
  await expect.poll(since).not.toBeNull();
  expect(await left()).toEqual([second, stays].sort());
  await age(7.01);
  expect(await today()).toBe(404);
  await expect.poll(left).toEqual([stays]);
  expect(await since()).toBeNull();
});

test('저장된 박스가 없던 종류의 이름이 바뀌면 새 이름을 짐작으로 내놓고 사람이 정한다', async ({
  page,
}) => {
  const id = await project('detection', '짐작한 이름', small(1));
  await open(page, id);
  await page.waitForLoadState('networkidle');
  await rename(id, '긁힘', '스크래치');
  await drag(page, [0.2, 0.2], [0.4, 0.4]);
  await expect(askKind(page)).toContainText("'긁힘'의 이름이 '스크래치'로 바뀐 것으로 보입니다.");
  await expect(askKind(page).getByRole('combobox')).toHaveValue('스크래치');
  expect((await photo(id, 1)).boxes).toHaveLength(0);
  await askKind(page).getByRole('button', { name: '이 종류로 저장' }).click();
  await expect.poll(kinds(id, 1)).toEqual(['스크래치']);
});

test('사진을 불러오는 동안 C와 불량 없음은 불러오는 중이라고 말한다', async ({ page }) => {
  for (const task of ['detection', 'segmentation'] as const) {
    const id = await project(task, '불러오는 중', small(1));
    await page.addInitScript((p) => localStorage.setItem(`mv.drafts.auto.${p}`, 'off'), id);
    let release = () => {};
    const held = new Promise<void>((resolve) => (release = resolve));
    await page.route('**/*', async (route) => {
      if (route.request().resourceType() === 'image') await held;
      await route.continue();
    });
    await page.goto(`/p/${id}/data`);
    await expect(stage(page).or(mask(page))).toHaveAttribute('aria-busy', 'true');
    for (const key of ['c', 'Shift+N']) {
      await page.keyboard.press(key);
      await expect(toast(page)).toContainText('사진을 불러오는 중입니다.');
      await expect(toast(page)).toHaveCount(0, { timeout: 6000 });
    }
    // 단추는 쓸 수 없는 모습이지만, 누르면 이유를 말한다.
    const none = page.getByRole('button', { name: /^불량 없음/ });
    await expect(none).toHaveAttribute('aria-disabled', 'true');
    await none.click({ force: true });
    await expect(toast(page)).toContainText('사진을 불러오는 중입니다.');
    expect((await photo(id, 1)).reviewed).toBe(false);
    release();
    await ready(page);
    await page.unroute('**/*');
  }
});

test('너무 짧게 끌면 사진마다 한 번 이유를 말한다', async ({ page }) => {
  const id = await project('detection', '짧은 끌기', small(2));
  await open(page, id);
  const [x, y] = await spot(page, [0.3, 0.3]);
  // 끌지 않고 누르기만 하면 말하지 않는다.
  await page.mouse.click(x, y);
  await page.waitForTimeout(300);
  await expect(toast(page)).toHaveCount(0);
  await pull(page, [x, y], [x + 2, y + 2]);
  await expect(toast(page)).toContainText('3픽셀보다 짧게 끌어 박스를 그리지 않았습니다.');
  await expect(toast(page)).toHaveCount(0, { timeout: 6000 });
  await pull(page, [x, y], [x + 2, y + 2]);
  await page.waitForTimeout(300);
  await expect(toast(page)).toHaveCount(0);
  await expect(boxes(page)).toHaveCount(0);
});

test('확인한 사진에서 초안을 채택하거나 되돌려 확인 전이 되면 한 줄로 알린다', async ({ page }) => {
  const made = { name: 'pad.png', ...padPhoto(0) };
  const id = await project('detection', '확인이 풀림', [made], ['패드']);
  const [x, y] = made.pads[0]!;
  await put(id, 1, [{ id: 'seed', cls: '패드', x, y, w: SIDE, h: SIDE }]);
  await open(page, id);
  const state = page.locator('.boxlist-head');
  // 확인 전에 옮긴 것을 확인한 뒤 되돌린다.
  await boxes(page).first().click();
  await page.keyboard.press('ArrowRight');
  await expect(line(page)).toContainText('저장됨');
  await page.keyboard.press('c');
  await expect(state).toContainText('확인됨');
  await page.keyboard.press('Control+z');
  await expect(toast(page)).toContainText('1번 사진이 확인 전으로 바뀌었습니다.');
  await expect(state).toContainText('확인 전');
  await page.keyboard.press('c');
  await expect(state).toContainText('확인됨');
  await boxes(page).first().click();
  await page.keyboard.press('f');
  await expect(page.getByText('이 사진의 초안 3개')).toBeVisible({ timeout: 20_000 });
  await page.keyboard.press('Shift+A');
  await expect(toast(page)).toContainText('초안을 채택해 1번 사진이 확인 전으로 바뀌었습니다.');
  await expect.poll(async () => (await photo(id, 1)).reviewed).toBe(false);
});
