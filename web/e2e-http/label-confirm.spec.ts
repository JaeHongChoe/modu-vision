import { mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test, type Page } from '@playwright/test';
import { api, upload } from './site-helpers';
import { png } from './images';
import { SIDE, W, blobPhoto, padPhoto, photosOf, waitForMarks } from './label-photos';

// 사진이 언제 확인됨이 되는지 (실제 서버): `사진 확인 완료`(C)와 `불량 없음`(Shift+N)만 확인으로 바꾼다.
// 화면의 표시만 보지 않고 서버가 기록한 확인 상태와 박스·영역을 읽는다. 사진은 모두 합성이다.

const stage = (page: Page) => page.getByRole('group', { name: /마우스로 드래그/ });
const mask = (page: Page) => page.getByRole('application', { name: /마스크 편집 영역/ });
const boxes = (page: Page) => page.locator('.stage button.box:not(.proposal)');
const position = (page: Page) => page.locator('.nav-pos');
const toast = (page: Page) => page.locator('.toast');
const state = (page: Page) => page.locator('.boxlist-head');
const line = (page: Page) => page.locator('.save-line');
const undo = (page: Page) => page.getByRole('button', { name: '되돌리기', exact: true });
const percent = (page: Page) => page.getByLabel(/^배율 \d+%$/);
const question = (page: Page) => page.locator('.reduced-photo');
const none = (page: Page) => page.getByRole('button', { name: /^불량 없음/ });
const confirm = (page: Page) => page.getByRole('button', { name: '사진 확인 완료', exact: true });
/** 물음이 화면에 나온 뒤 읽을 시간(QUESTION_READ_MS, 1초)이 지나야 다시 누른 것이 답이다 */
const readQuestion = async (page: Page) => {
  await expect(question(page)).toBeVisible();
  await page.waitForTimeout(1100);
};

/** 사진 칸보다 큰 합성 사진 (2,400×1,800) */
const large = [0, 1, 2].map((i) => () => {
  const buffer = png(
    2400,
    (x, y) => {
      const n = ((x >> 4) * 7 + (y >> 4) * 11 + i * 13) % 12;
      return Math.hypot(x - 1200, y - 900) < 700
        ? [150 + n, 155 + n, 157 + n]
        : [224 + n, 225 + n, 223 + n];
    },
    1800,
  );
  return { name: `large-${i}.png`, buffer };
});
const largePhotos = (() => {
  let made: { name: string; buffer: Buffer }[] | undefined;
  return () => (made ??= large.map((make) => make()));
})();
const smallPhotos = (count: number) =>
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

/**
 * 사진이 화면에 나온 뒤 확인하는 누름을 받기까지의 시간(MIN_DWELL_MS, 0.4초)이 지나기를 기다린다. 그보다 먼저 누르면
 * `tooSoon`을 말하고 세지 않는다.
 */
const look = (page: Page) => page.waitForTimeout(500);
const tooSoon = '사진이 방금 바뀌어 이 누름은 세지 않았습니다. 사진을 본 뒤 다시 누르십시오.';

async function openBoxes(page: Page, id: string) {
  await page.addInitScript((p) => localStorage.setItem(`mv.drafts.auto.${p}`, 'off'), id);
  await page.goto(`/p/${id}/data`);
  await expect(stage(page)).toHaveAttribute('aria-busy', 'false', { timeout: 20_000 });
  await look(page);
}
async function openAreas(page: Page, id: string) {
  await page.addInitScript((p) => localStorage.setItem(`mv.drafts.auto.${p}`, 'off'), id);
  await page.goto(`/p/${id}/data`);
  await expect(mask(page)).toHaveAttribute('aria-busy', 'false', { timeout: 20_000 });
  await look(page);
}
/** n번째 사진이 열리고 그 사진이 화면에 나올 때까지 */
async function at(page: Page, n: number, of: number) {
  await expect(position(page)).toHaveText(`${n} / ${of}`);
  await expect(stage(page).or(mask(page))).toHaveAttribute('aria-busy', 'false');
}

async function drag(page: Page, from: [number, number], to: [number, number]) {
  const r = (await stage(page).or(mask(page)).boundingBox())!;
  await page.mouse.move(r.x + r.width * from[0], r.y + r.height * from[1]);
  await page.mouse.down();
  await page.mouse.move(r.x + r.width * to[0], r.y + r.height * to[1], { steps: 6 });
  await page.mouse.up();
}
const photo = async (id: string, n: number) => (await photosOf(id))[n - 1]!;
const saved = (id: string, n: number) => async () => {
  const p = await photo(id, n);
  return { reviewed: p.reviewed, boxes: p.boxes?.length ?? 0 };
};
const savedArea = (id: string, n: number) => async () => {
  const p = await photo(id, n);
  return { reviewed: p.reviewed, areas: p.maskClasses ?? [] };
};

for (const viewport of [
  { width: 1366, height: 768 },
  { width: 1920, height: 1080 },
])
  test.describe(`${viewport.width}x${viewport.height}`, () => {
    test.use({ viewport });

    test('검출 a: 초안을 채택하고 하나를 지우고 되돌려도 확인 전이고, C로 확인하면 다음 사진이 열린다', async ({
      page,
    }) => {
      const made = [0, 1].map((i) => ({ name: `pad-${i}.png`, ...padPhoto(i) }));
      const id = await project('detection', '초안과 확인', made, ['패드']);
      const [x, y] = made[0]!.pads[0]!;
      const first = await photo(id, 1);
      await api(
        `/projects/${id}/photos/${first.id}/annotation`,
        {
          revision: first.revision,
          reviewed: false,
          boxes: [{ id: 'seed', cls: '패드', x, y, w: SIDE, h: SIDE }],
        },
        'PUT',
      );
      await openBoxes(page, id);
      await boxes(page).first().click();
      await page.keyboard.press('f');
      await expect(page.getByText('이 사진의 초안 3개')).toBeVisible({ timeout: 20_000 });
      await page.keyboard.press('Shift+A');
      await expect(boxes(page)).toHaveCount(4);
      await page.getByRole('button', { name: '4번 박스 삭제' }).click();
      await expect(boxes(page)).toHaveCount(3);
      await expect.poll(saved(id, 1)).toEqual({ reviewed: false, boxes: 3 });
      await expect(page.getByText('확인한 사진 0 / 2')).toBeVisible();
      await expect(state(page)).toContainText('확인 전');
      await page.keyboard.press('Control+z');
      await expect(boxes(page)).toHaveCount(4);
      await expect.poll(saved(id, 1)).toEqual({ reviewed: false, boxes: 4 });
      await expect(page.getByText('확인한 사진 0 / 2')).toBeVisible();
      await page.keyboard.press('c');
      await expect(toast(page)).toHaveText('1번 사진을 박스 4개로 확인했습니다.');
      await at(page, 2, 2);
      expect(await saved(id, 1)()).toEqual({ reviewed: true, boxes: 4 });
      await expect(page.getByText('확인한 사진 1 / 2')).toBeVisible();
    });

    test('검출 b: 첫 박스만 그리고 떠나면 확인 전이라고 알리고, 돌아와도 박스와 확인 전이 그대로다', async ({
      page,
    }) => {
      const id = await project('detection', '그리다 떠남', smallPhotos(3));
      await openBoxes(page, id);
      await drag(page, [0.2, 0.2], [0.4, 0.4]);
      await expect(boxes(page)).toHaveCount(1);
      await expect.poll(saved(id, 1)).toEqual({ reviewed: false, boxes: 1 });
      await expect(state(page)).toContainText('확인 전');
      const thumb = page.locator('.strip button.thumb').first();
      await expect(thumb).toHaveAccessibleName('part-0.png, 박스 1개, 확인 전');
      await expect(thumb.locator('.flag')).toHaveText('1');
      await expect(thumb.locator('.flag svg')).toHaveCount(0);
      await page.keyboard.press(']');
      await expect(toast(page)).toContainText(
        '1번 사진은 박스 1개가 저장되었고 확인 전입니다. 확인하려면 1번 사진을 다시 열고 C를 누르십시오.',
      );
      await at(page, 2, 3);
      // 안내의 C는 지금 열린 사진에 하는 말이 아니다: 박스가 없는 이 사진에서는 아무 일도 없다.
      await page.keyboard.press('c');
      expect((await photosOf(id)).some((p) => p.reviewed)).toBe(false);
      await toast(page).getByRole('button', { name: '1번 사진 열기' }).click();
      await at(page, 1, 3);
      await expect(boxes(page)).toHaveCount(1);
      await expect(state(page)).toContainText('확인 전');
      // 같은 사진을 같은 내용으로 다시 떠나면 거듭 알리지 않는다.
      await page.keyboard.press(']');
      await at(page, 2, 3);
      await page.keyboard.press(']');
      await at(page, 3, 3);
      await expect(toast(page)).toHaveCount(0);
      // 다른 화면으로 떠날 때도 알린다.
      await drag(page, [0.2, 0.2], [0.4, 0.4]);
      await expect(line(page)).toContainText('저장됨');
      await page
        .getByRole('navigation', { name: '진행 단계' })
        .getByRole('button', { name: '오늘' })
        .click();
      await expect(toast(page)).toContainText('3번 사진은 박스 1개가 저장되었고 확인 전입니다.');
      await toast(page).getByRole('button', { name: '3번 사진 열기' }).click();
      await at(page, 3, 3);
      expect(await saved(id, 3)()).toEqual({ reviewed: false, boxes: 1 });
    });

    test('검출 c: 불량 없음으로 확인한 사진에 그린 박스를 되돌리면 서버에도 불량 없음으로 확인한 상태다', async ({
      page,
    }) => {
      const id = await project('detection', '불량 없음 되돌리기', smallPhotos(2));
      await openBoxes(page, id);
      await page.keyboard.press('Shift+N');
      await at(page, 2, 2);
      await page.keyboard.press('[');
      await at(page, 1, 2);
      await expect(page.locator('.boxlist')).toHaveText('불량 없음으로 확인한 사진입니다.');
      await drag(page, [0.2, 0.2], [0.4, 0.4]);
      await expect.poll(saved(id, 1)).toEqual({ reviewed: true, boxes: 1 });
      await page.keyboard.press('Control+z');
      await expect(boxes(page)).toHaveCount(0);
      await expect.poll(saved(id, 1)).toEqual({ reviewed: true, boxes: 0 });
      await expect(page.locator('.boxlist')).toHaveText('불량 없음으로 확인한 사진입니다.');
      await page.reload();
      await at(page, 2, 2);
      await expect(page.locator('.boxlist')).toContainText('사진 위에서 끌어 박스를 그리거나');
      await page.keyboard.press('[');
      await expect(page.locator('.boxlist')).toHaveText('불량 없음으로 확인한 사진입니다.');
    });

    test('검출 d: 번호 키는 방금 그린 박스가 아니라 다음 박스의 종류를 정하고, 클릭한 박스의 종류만 바꾼다', async ({
      page,
    }) => {
      const id = await project('detection', '번호 키', smallPhotos(1));
      const kinds = async () => (await photo(id, 1)).boxes?.map((b) => b.cls);
      await openBoxes(page, id);
      await page.keyboard.press('2');
      await expect(toast(page)).toHaveCount(0);
      await drag(page, [0.1, 0.2], [0.3, 0.4]);
      await expect(boxes(page).first()).toHaveClass(/sel/);
      await page.keyboard.press('1');
      await expect(toast(page)).toHaveText(
        "다음 박스의 종류는 '긁힘'입니다. 방금 그린 1번 박스는 '이물' 그대로입니다.",
      );
      await drag(page, [0.6, 0.5], [0.8, 0.7]);
      await expect.poll(kinds).toEqual(['이물', '긁힘']);
      await boxes(page).first().click();
      await page.keyboard.press('1');
      await expect(toast(page)).toHaveText('1번 박스의 종류를 긁힘으로 바꿨습니다.');
      await expect.poll(kinds).toEqual(['긁힘', '긁힘']);
      // 목록의 줄을 눌러도 고른 것이다.
      await page.locator('.boxlist button[data-key^="bs-"]').nth(1).click();
      await page.keyboard.press('2');
      await expect(toast(page)).toHaveText('2번 박스의 종류를 이물로 바꿨습니다.');
      await expect.poll(kinds).toEqual(['긁힘', '이물']);
      expect((await photo(id, 1)).reviewed).toBe(false);
    });

    test('검출 e: 방금 그린 박스는 화살표와 Delete로 바뀌지 않고, 클릭한 뒤에는 움직인다', async ({
      page,
    }) => {
      const id = await project('detection', '화살표 키', smallPhotos(1));
      await openBoxes(page, id);
      await drag(page, [0.2, 0.2], [0.4, 0.4]);
      await expect.poll(saved(id, 1)).toEqual({ reviewed: false, boxes: 1 });
      await expect(line(page)).toContainText('저장됨');
      const before = await photo(id, 1);
      const shown = await boxes(page).first().boundingBox();
      for (const key of ['ArrowRight', 'ArrowRight', 'ArrowRight', 'Delete'])
        await page.keyboard.press(key);
      await expect(toast(page)).toHaveText(
        '키로 1번 박스를 바꾸려면 먼저 그 박스나 목록의 줄을 클릭하십시오.',
      );
      expect(await boxes(page).first().boundingBox()).toEqual(shown);
      // 편집은 0.4초 뒤에 저장된다. 그보다 오래 기다려도 서버의 박스가 그대로다.
      await page.waitForTimeout(1000);
      expect(await photo(id, 1)).toEqual(before);
      await boxes(page).first().click();
      for (let i = 0; i < 3; i++) await page.keyboard.press('ArrowRight');
      await expect
        .poll(async () => (await photo(id, 1)).boxes![0]!.x)
        .toBeGreaterThan(before.boxes![0]!.x);
    });

    test('검출 f: 추가한 박스는 Esc로 지우면 남지 않고 Enter로 저장해도 확인 전이다', async ({
      page,
    }) => {
      const id = await project('detection', '박스 추가', smallPhotos(2));
      const add = page.getByRole('button', { name: '+ 박스 추가', exact: true });
      await openBoxes(page, id);
      const start = await photo(id, 1);
      await add.click();
      await expect(boxes(page)).toHaveCount(1);
      await expect(page.getByText(/^추가한 박스는 아직 저장하지 않았습니다/)).toBeVisible();
      // 저장하지 않은 박스가 보이는 동안에는 불량 없음도 확인 완료도 되지 않는다.
      await page.keyboard.press('Shift+N');
      await expect(toast(page)).toHaveText(
        '추가한 박스를 Enter로 저장하거나 Esc로 지운 뒤 확인하십시오.',
      );
      await page.keyboard.press('Escape');
      await expect(boxes(page)).toHaveCount(0);
      // 사진을 떠나도 지워진다.
      await add.click();
      await page.keyboard.press(']');
      await at(page, 2, 2);
      await page.keyboard.press('[');
      await at(page, 1, 2);
      await expect(boxes(page)).toHaveCount(0);
      expect(await photo(id, 1)).toEqual(start);
      await add.click();
      await page.keyboard.press('Enter');
      await expect.poll(saved(id, 1)).toEqual({ reviewed: false, boxes: 1 });
      await expect(state(page)).toContainText('확인 전');
      // 화살표로 옮기면 저장하고, 옮긴 것까지 한 번에 되돌린다.
      await add.click();
      await page.keyboard.press('ArrowRight');
      await page.keyboard.press('ArrowRight');
      await expect.poll(saved(id, 1)).toEqual({ reviewed: false, boxes: 2 });
      await page.keyboard.press('Control+z');
      await expect.poll(saved(id, 1)).toEqual({ reviewed: false, boxes: 1 });
    });

    test('원본을 기다리는 100% 화면에서 불량 없음은 다시 묻는다', async ({ page }) => {
      const id = await project('detection', '원본 대기', largePhotos());
      let release!: () => void;
      const held = new Promise<void>((resolve) => {
        release = resolve;
      });
      await page.route('**/photos/*/full.jpg', async (route) => {
        await held;
        await route.continue();
      });
      try {
        await openBoxes(page, id);
        const requested = page.waitForRequest('**/photos/*/full.jpg');
        await page.keyboard.press('Shift+0');
        await requested;
        await expect(percent(page)).toHaveText('100%');
        await look(page);
        await page.keyboard.press('Shift+N');
        await expect(question(page)).toBeVisible();
        expect((await photo(id, 1)).reviewed).toBe(false);
      } finally {
        release();
      }
      await expect(question(page)).toHaveCount(0);
    });

    test('검출: 처음부터 일부만 보인 사진을 줄였다가 100%로 돌아오면 물음이 끝난다', async ({
      page,
    }) => {
      const id = await project('detection', '처음부터 원본 배율', largePhotos());
      let release!: () => void;
      const held = new Promise<void>((resolve) => {
        release = resolve;
      });
      await page.route('**/*', async (route) => {
        if (route.request().resourceType() === 'image') await held;
        await route.continue();
      });
      try {
        await page.addInitScript((p) => localStorage.setItem(`mv.drafts.auto.${p}`, 'off'), id);
        await page.goto(`/p/${id}/data`);
        await expect(stage(page)).toBeVisible({ timeout: 20_000 });
        await page.keyboard.press('Shift+0');
        await expect(percent(page)).toHaveText('100%');
      } finally {
        release();
      }
      await expect(stage(page)).toHaveAttribute('aria-busy', 'false', { timeout: 20_000 });
      await look(page);
      await expect
        .poll(async () => Number(await page.locator('.zs').getAttribute('data-share-seen')))
        .toBeGreaterThan(0);
      await page.keyboard.press('Shift+N');
      await expect(question(page)).toContainText('사진의 일부만 보고 있습니다.');
      await question(page).getByRole('button', { name: '사진 전체 보기' }).click();
      await expect(percent(page)).not.toHaveText('100%');
      await page.keyboard.press('Shift+N');
      await expect(question(page)).toContainText('줄여 보고 있습니다.');
      await question(page).getByRole('button', { name: '100%로 보기' }).click();
      await expect(percent(page)).toHaveText('100%');
      await expect(question(page)).toHaveCount(0);
      expect((await photo(id, 1)).reviewed).toBe(false);
    });

    test('검출 g: 줄여 본 사진의 불량 없음은 한 번 더 묻고, 100%로 본 사진은 바로 기록한다', async ({
      page,
    }) => {
      const id = await project('detection', '줄여 본 사진', largePhotos());
      await openBoxes(page, id);
      const start = await photosOf(id);
      const shown = (await percent(page).textContent())!;
      expect(Number.parseInt(shown)).toBeLessThan(100);
      await page.keyboard.press('Shift+N');
      await expect(question(page)).toContainText(
        `사진을 ${shown}로 줄여 보고 있습니다. 작은 불량은 보이지 않을 수 있습니다. 100%로 보십시오. 그대로 불량 없음으로 확인하려면 한 번 더 누르십시오.`,
      );
      await expect(position(page)).toHaveText('1 / 3');
      expect(await photosOf(id)).toEqual(start);
      await question(page).getByRole('button', { name: '100%로 보기' }).click();
      await expect(percent(page)).toHaveText('100%');
      await expect(question(page)).toHaveCount(0);
      // 100%로 본 뒤에는 다시 줄여도 한 번이면 된다.
      await page.keyboard.press('0');
      await expect(percent(page)).toHaveText(shown);
      await page.keyboard.press('Shift+N');
      await at(page, 2, 3);
      expect(await saved(id, 1)()).toEqual({ reviewed: true, boxes: 0 });
      // 앞 사진에서 100%로 본 것은 이 사진에 이어지지 않는다. 단추와 키는 같은 물음을 쓴다.
      await look(page);
      await none(page).click();
      await readQuestion(page);
      expect(await saved(id, 2)()).toEqual({ reviewed: false, boxes: 0 });
      await none(page).click();
      await at(page, 3, 3);
      expect(await saved(id, 2)()).toEqual({ reviewed: true, boxes: 0 });
      // 사진을 바꾸면 처음부터 다시 묻는다.
      await look(page);
      await page.keyboard.press('Shift+N');
      await expect(question(page)).toBeVisible();
      await page.keyboard.press('[');
      await at(page, 2, 3);
      await page.keyboard.press(']');
      await at(page, 3, 3);
      await expect(question(page)).toHaveCount(0);
      await look(page);
      await page.keyboard.press('Shift+N');
      await expect(question(page)).toBeVisible();
      expect(await saved(id, 3)()).toEqual({ reviewed: false, boxes: 0 });
      // 물음 뒤에 박스를 그렸으면 두 번째 누름은 박스를 지우지 않고 거절한다.
      await drag(page, [0.2, 0.2], [0.4, 0.4]);
      await expect.poll(saved(id, 3)).toEqual({ reviewed: false, boxes: 1 });
      await page.keyboard.press('Shift+N');
      await expect(toast(page)).toContainText(
        '박스가 있는 사진은 불량 없음으로 확인할 수 없습니다',
      );
      await expect(none(page)).toHaveCount(0);
      expect(await saved(id, 3)()).toEqual({ reviewed: false, boxes: 1 });
    });

    test('영역 a: 초안을 채택하고 칠한 획을 되돌려도 확인 전이고, C로 확인하면 다음 사진이 열린다', async ({
      page,
    }) => {
      const blob = blobPhoto();
      const id = await project(
        'segmentation',
        '영역 초안과 확인',
        [{ name: 'a.png', buffer: blob.buffer }, ...smallPhotos(1)],
        ['얼룩'],
      );
      await openAreas(page, id);
      await page.keyboard.press('1');
      await page.keyboard.press('g');
      const [bx, by, bw, bh] = blob.box;
      const h = 160;
      await drag(page, [(bx - 8) / W, (by - 8) / h], [(bx + bw + 8) / W, (by + bh + 8) / h]);
      await expect(page.getByText('이 사진의 초안 1개')).toBeVisible({ timeout: 60_000 });
      await page.keyboard.press('Escape');
      await page.keyboard.press('a');
      await expect.poll(savedArea(id, 1)).toEqual({ reviewed: false, areas: ['얼룩'] });
      // 채택한 영역을 화면이 다시 받은 뒤에 칠한다 (받는 동안의 획은 놓이지 않는다).
      await expect(page.getByText(/칠한 종류: 얼룩/)).toBeVisible();
      await expect(mask(page)).toHaveAttribute('aria-busy', 'false');
      await drag(page, [0.05, 0.1], [0.12, 0.1]);
      await page.keyboard.press('Control+s');
      await expect(line(page)).toContainText('저장됨');
      expect((await photo(id, 1)).reviewed).toBe(false);
      await expect(undo(page)).toBeEnabled();
      await page.keyboard.press('Control+z');
      await expect(page.getByText('확인한 사진 0 / 2장')).toBeVisible();
      await expect(page.getByText('확인 전', { exact: true })).toBeVisible();
      await expect(mask(page)).toHaveAttribute('aria-busy', 'false');
      await expect(undo(page)).toBeEnabled();
      await page.keyboard.press('c');
      await expect(toast(page)).toHaveText('1번 사진을 얼룩 영역으로 확인했습니다.');
      await at(page, 2, 2);
      expect(await savedArea(id, 1)()).toEqual({ reviewed: true, areas: ['얼룩'] });
    });

    test('영역 b: 칠하고 떠나거나 저장하면 확인 전이고, 확인한 사진은 고쳐도 확인됨이다', async ({
      page,
    }) => {
      const id = await project('segmentation', '칠하다 떠남', smallPhotos(2));
      await openAreas(page, id);
      await drag(page, [0.2, 0.2], [0.4, 0.2]);
      await page.keyboard.press(']');
      await expect(toast(page)).toContainText(
        '1번 사진은 영역이 저장되었고 확인 전입니다. 확인하려면 1번 사진을 다시 열고 C를 누르십시오.',
      );
      await at(page, 2, 2);
      expect(await savedArea(id, 1)()).toEqual({ reviewed: false, areas: ['긁힘'] });
      const thumb = page.locator('.strip button.thumb').first();
      await expect(thumb.locator('.flag')).toHaveText('영역');
      await toast(page).getByRole('button', { name: '1번 사진 열기' }).click();
      await at(page, 1, 2);
      await expect(page.getByText('확인 전', { exact: true })).toBeVisible();
      await look(page);
      // 칠한 영역이 있으면 불량 없음은 몇 곳이 있는지 말하고 거절한다.
      await drag(page, [0.6, 0.7], [0.8, 0.7]);
      await page.keyboard.press('Shift+N');
      await expect(toast(page)).toContainText('이 사진에는 칠한 영역이 2곳 있어');
      await expect(page.getByRole('button', { name: '불량 없음으로 저장' })).toBeDisabled();
      await page.keyboard.press('Control+s');
      await expect(line(page)).toContainText('저장됨');
      await page.keyboard.press('Shift+N');
      await expect(toast(page)).toContainText('이 사진에는 칠한 영역이 2곳 있어');
      expect(await savedArea(id, 1)()).toEqual({ reviewed: false, areas: ['긁힘'] });
      // 단추로 확인한다.
      await page.getByRole('button', { name: '사진 확인 완료', exact: true }).click();
      await at(page, 2, 2);
      expect(await savedArea(id, 1)()).toEqual({ reviewed: true, areas: ['긁힘'] });
      await page.keyboard.press('[');
      await at(page, 1, 2);
      await drag(page, [0.3, 0.45], [0.4, 0.45]);
      await page.keyboard.press('Control+s');
      await expect(line(page)).toContainText('저장됨');
      expect((await photo(id, 1)).reviewed).toBe(true);
      // 모두 지우면 확인이 풀리고, 되돌리면 영역과 확인이 함께 돌아온다.
      await page.getByRole('radio', { name: /지우개/ }).check();
      for (const y of [0.2, 0.45, 0.7]) await drag(page, [0.02, y], [0.98, y]);
      await page.keyboard.press('Control+s');
      await expect(page.getByText('칠한 영역이 없습니다.')).toBeVisible();
      await expect.poll(async () => (await photo(id, 1)).reviewed).toBe(false);
      await expect(mask(page)).toHaveAttribute('aria-busy', 'false');
      await page.keyboard.press('Control+z');
      await expect(page.getByText(/칠한 종류: 긁힘/)).toBeVisible();
      await expect.poll(async () => (await photo(id, 1)).reviewed).toBe(true);
    });

    test('영역 g: 줄여 본 사진의 불량 없음은 한 번 더 묻고, 되돌린 획은 불량 없음 확인을 남긴다', async ({
      page,
    }) => {
      const id = await project('segmentation', '줄여 본 영역', largePhotos());
      await openAreas(page, id);
      const start = await photosOf(id);
      const shown = (await percent(page).textContent())!;
      await page.keyboard.press('Shift+N');
      await expect(question(page)).toContainText(`사진을 ${shown}로 줄여 보고 있습니다.`);
      expect(await photosOf(id)).toEqual(start);
      await question(page).getByRole('button', { name: '100%로 보기' }).click();
      await expect(percent(page)).toHaveText('100%');
      await expect(question(page)).toHaveCount(0);
      await page.keyboard.press('Shift+N');
      await at(page, 2, 3);
      expect(await savedArea(id, 1)()).toEqual({ reviewed: true, areas: [] });
      // 배율은 다음 사진에도 이어진다. 이 사진은 아직 일부만 보았으므로 그렇다고 묻는다.
      await expect(percent(page)).toHaveText('100%');
      await look(page);
      const button = page.getByRole('button', { name: '불량 없음으로 저장' });
      await button.click();
      await expect(question(page)).toContainText('사진의 일부만 보고 있습니다.');
      await question(page).getByRole('button', { name: '사진 전체 보기' }).click();
      await expect(question(page)).toHaveCount(0);
      await expect(percent(page)).toHaveText(shown);
      await button.click();
      await expect(question(page)).toContainText(`사진을 ${shown}로 줄여 보고 있습니다.`);
      await question(page).getByRole('button', { name: '100%로 보기' }).click();
      await expect(percent(page)).toHaveText('100%');
      await expect(question(page)).toHaveCount(0);
      expect((await photo(id, 2)).reviewed).toBe(false);
      await button.click();
      await at(page, 3, 3);
      expect(await savedArea(id, 2)()).toEqual({ reviewed: true, areas: [] });
      // 불량 없음으로 확인한 사진에 칠한 것을 되돌리면 불량 없음 확인이 남는다.
      await page.keyboard.press('[');
      await at(page, 2, 3);
      // 이어진 100%에서 벗어나 원래 획을 그릴 자리가 두 창 크기 모두에서 보이게 한다.
      await page.keyboard.press('0');
      await expect(percent(page)).toHaveText(shown);
      await drag(page, [0.3, 0.3], [0.5, 0.3]);
      await page.keyboard.press('Control+s');
      await expect.poll(savedArea(id, 2)).toEqual({ reviewed: true, areas: ['긁힘'] });
      await expect(mask(page)).toHaveAttribute('aria-busy', 'false');
      await page.keyboard.press('Control+z');
      await expect.poll(savedArea(id, 2)).toEqual({ reviewed: true, areas: [] });
    });
  });

test('마지막 박스를 지우면 확인 전이 되고 되돌리면 박스와 확인이 함께 돌아온다', async ({
  page,
}) => {
  const id = await project('detection', '마지막 박스', smallPhotos(2));
  await openBoxes(page, id);
  await drag(page, [0.2, 0.2], [0.4, 0.4]);
  // 저장을 기다리지 않고 누른 C도 그 박스까지 저장하고 확인한다.
  await page.keyboard.press('c');
  await at(page, 2, 2);
  expect(await saved(id, 1)()).toEqual({ reviewed: true, boxes: 1 });
  await page.keyboard.press('[');
  await at(page, 1, 2);
  await expect(state(page)).toContainText('확인됨');
  const kept = await photo(id, 1);
  await page.keyboard.press('c');
  await expect(position(page)).toHaveText('1 / 2');
  expect(await photo(id, 1)).toEqual(kept);
  await page.getByRole('button', { name: '1번 박스 삭제' }).click();
  await expect(toast(page)).toContainText(
    '1번 사진의 마지막 박스를 삭제해 확인 전으로 바꿨습니다.',
  );
  await expect.poll(saved(id, 1)).toEqual({ reviewed: false, boxes: 0 });
  await expect(state(page)).toContainText('확인 전');
  await page.keyboard.press('Control+z');
  await expect.poll(saved(id, 1)).toEqual({ reviewed: true, boxes: 1 });
  await expect(state(page)).toContainText('확인됨');
  await page.keyboard.press('Control+Shift+z');
  await expect.poll(saved(id, 1)).toEqual({ reviewed: false, boxes: 0 });
});

test('다각형을 닫자마자 누른 C도 그 영역까지 저장하고 확인한다', async ({ page }) => {
  const id = await project('segmentation', '닫자마자 확인', smallPhotos(3));
  await openAreas(page, id);
  for (const n of [1, 2, 3]) {
    await at(page, n, 3);
    await look(page);
    await mask(page).focus();
    await page.keyboard.press('p');
    const r = (await mask(page).boundingBox())!;
    for (const [x, y] of [
      [0.2, 0.2],
      [0.5, 0.2],
      [0.5, 0.6],
    ] as const)
      await page.mouse.click(r.x + r.width * x, r.y + r.height * y);
    await page.keyboard.press('Enter');
    await page.keyboard.press('c');
    await expect.poll(savedArea(id, n)).toEqual({ reviewed: true, areas: ['긁힘'] });
  }
});

test('그린 박스가 저장된 바로 뒤에 누른 C를 세고, 그 사이에 박스가 사라지지 않는다', async ({
  page,
}) => {
  // 저장의 답과 화면의 목록은 서로 다른 그리기에 나올 수 있다. 목록을 알리는 0 ms 타이머를 늦추면 언제나 그렇게 된다.
  await page.addInitScript(() => {
    const real = window.setTimeout.bind(window);
    window.setTimeout = ((run: () => void, ms?: number, ...rest: unknown[]) =>
      real(run, ms || 60, ...rest)) as typeof window.setTimeout;
  });
  const id = await project('detection', '저장 바로 뒤의 확인', smallPhotos(2));
  await openBoxes(page, id);
  await drag(page, [0.3, 0.3], [0.5, 0.5]);
  await expect(boxes(page)).toHaveCount(1);
  // 첫 사진이 열려 있는 동안 그리기마다 박스를 세어 가장 적은 수를 남긴다
  await page.evaluate(() => {
    const data = document.body.dataset;
    const count = () => {
      if (document.querySelector('.nav-pos')?.textContent?.startsWith('1 /')) {
        const now = document.querySelectorAll('.stage button.box').length;
        data.least = String(Math.min(now, Number(data.least ?? now)));
      }
      requestAnimationFrame(count);
    };
    count();
  });
  await expect(line(page)).toContainText('저장됨');
  await page.keyboard.press('c');
  await expect(toast(page)).toHaveText('1번 사진을 박스 1개로 확인했습니다.');
  await at(page, 2, 2);
  expect(await page.evaluate(() => document.body.dataset.least)).toBe('1');
  await expect.poll(saved(id, 1)).toEqual({ reviewed: true, boxes: 1 });
});

test('저장하지 못한 확인은 그 뒤에 그린 박스에 이어지지 않는다', async ({ page }) => {
  const id = await project('detection', '확인 저장 실패', smallPhotos(2));
  await openBoxes(page, id);
  await drag(page, [0.2, 0.2], [0.4, 0.4]);
  await expect.poll(saved(id, 1)).toEqual({ reviewed: false, boxes: 1 });
  await expect(line(page)).toContainText('저장됨');
  await page.route('**/annotation', (r) => r.abort('connectionreset'), { times: 1 });
  await page.keyboard.press('c');
  await expect(page.getByRole('button', { name: '다시 저장' })).toBeVisible();
  await expect(position(page)).toHaveText('1 / 2');
  await expect(state(page)).toContainText('확인 전');
  await drag(page, [0.6, 0.5], [0.8, 0.7]);
  await expect.poll(saved(id, 1)).toEqual({ reviewed: false, boxes: 2 });
  await expect(state(page)).toContainText('확인 전');
});

test('단축키 목록의 보이는 줄에 확인 완료(C)가 있다', async ({ page }) => {
  const id = await project('detection', '단축키', smallPhotos(1));
  await openBoxes(page, id);
  await page.keyboard.press('?');
  const row = page.getByRole('row', { name: /박스가 있는 사진을 확인 완료하고 다음 사진/ });
  await expect(row).toBeInViewport();
  await expect(row).toContainText('C');
});

/**
 * 그 사진이 나온 바로 그때(또는 after ms 뒤에) 키를 누른다. 시험 도구가 기다리는 동안 시간이 지나지 않도록 화면 안에서
 * 보낸다.
 */
const pressOnOpen = (page: Page, position: string, key: string, after = 0) =>
  page.evaluate(
    ([text, k, ms]) =>
      new Promise<void>((done) => {
        const press = () => {
          const shiftKey = k === 'N';
          const init = { key: k, code: `Key${k.toUpperCase()}`, shiftKey, bubbles: true };
          document.body.dispatchEvent(new KeyboardEvent('keydown', init));
          document.body.dispatchEvent(new KeyboardEvent('keyup', init));
          done();
        };
        const tick = () => {
          const open = document.querySelector('.nav-pos')?.textContent === text;
          const area = document.querySelector('.stage[aria-busy], .mask-stage[aria-busy]');
          const failed = document.querySelector('.editor-photo-error');
          if (!open || failed || area?.getAttribute('aria-busy') !== 'false')
            return void requestAnimationFrame(tick);
          if (ms) setTimeout(press, ms);
          else press();
        };
        tick();
      }),
    [position, key, after] as const,
  );

for (const task of ['detection', 'segmentation'] as const) {
  const box = task === 'detection';
  const editor = box ? '검출' : '영역';
  const open = box ? openBoxes : openAreas;
  /** 두 번 클릭의 첫 클릭과, 다음 사진이 열린 뒤에 도착한 둘째 클릭 (저장이 빠른 서버) */
  const firstClick = async (page: Page, button: ReturnType<typeof none>) => {
    const r = (await button.boundingBox())!;
    await page.mouse.move(r.x + r.width / 2, r.y + r.height / 2);
    await page.mouse.down({ clickCount: 1 });
    await page.mouse.up({ clickCount: 1 });
  };
  const secondClick = async (page: Page) => {
    await page.mouse.down({ clickCount: 2 });
    await page.mouse.up({ clickCount: 2 });
  };
  /** n번째 사진에 박스나 영역을 그려 저장한다 (확인 전) */
  const mark = async (page: Page, id: string, n: number) => {
    await drag(page, [0.2, 0.3], [0.4, 0.5]);
    if (!box) await page.keyboard.press('Control+s');
    await expect(line(page)).toContainText('저장됨');
    expect((await photo(id, n)).reviewed).toBe(false);
  };

  test(`${editor}: 누르고 있는 Enter와 두 번 클릭은 줄여 본 사진의 물음에 답하지 않는다`, async ({
    page,
  }) => {
    const id = await project(task, `한 동작 ${editor}`, largePhotos());
    await open(page, id);
    const start = await photosOf(id);
    const unchanged = async (n: number) => {
      await expect(question(page)).toBeVisible();
      await expect(position(page)).toHaveText(`${n} / 3`);
    };
    await none(page).focus();
    // 읽을 시간보다 오래 누르고 있어도 답이 아니다.
    for (let i = 0; i < 15; i++) {
      await page.keyboard.down('Enter');
      await page.waitForTimeout(100);
    }
    await unchanged(1);
    expect(await photosOf(id)).toEqual(start);
    await page.keyboard.up('Enter');
    await unchanged(1);
    await page.keyboard.press('Enter');
    await at(page, 2, 3);
    expect((await photosOf(id)).map((p) => p.reviewed)).toEqual([true, false, false]);

    await look(page);
    await none(page).dblclick();
    await unchanged(2);
    // 읽기 전에 따로 누른 것도 답이 아니다. 물음은 그대로 있다.
    await page.keyboard.press('Shift+N');
    await unchanged(2);
    await page.waitForTimeout(1500);
    await unchanged(2);
    expect((await photosOf(id)).map((p) => p.reviewed)).toEqual([true, false, false]);
    await none(page).click();
    await at(page, 3, 3);
    expect((await photosOf(id)).map((p) => p.reviewed)).toEqual([true, true, false]);
  });

  test(`${editor}: 사진 확인 완료를 두 번 클릭해도 다음 사진은 확인 전이다`, async ({ page }) => {
    const id = await project(task, `두 번 클릭 ${editor}`, smallPhotos(4));
    await open(page, id);
    for (const n of [1, 2, 3]) {
      await at(page, n, 4);
      await mark(page, id, n);
      if (n < 3) await page.keyboard.press(']');
    }
    for (const n of [2, 1]) {
      await page.keyboard.press('[');
      await at(page, n, 4);
    }
    await look(page);
    const checked = async () => (await photosOf(id)).map((p) => p.reviewed);
    // 다음 사진에 확인 전인 박스나 영역이 있다: 둘째 클릭이 그 사진의 같은 단추에 떨어진다.
    await firstClick(page, confirm(page));
    await at(page, 2, 4);
    await expect(confirm(page)).toBeEnabled();
    await secondClick(page);
    await expect(toast(page)).toContainText(tooSoon);
    await page.waitForTimeout(1000);
    await expect(position(page)).toHaveText('2 / 4');
    expect(await checked()).toEqual([true, false, false, false]);
    // 누르고 있는 Enter도 한 장만 확인한다.
    await confirm(page).focus();
    await page.keyboard.down('Enter');
    await at(page, 3, 4);
    await expect(confirm(page)).toBeEnabled();
    await confirm(page).focus();
    // 한 번 누르고 있는 키에는 한 번만 말한다: 말이 사라진 뒤에도 누르고 있으면 다시 말하지 않는다.
    await page.keyboard.down('Enter');
    await expect(toast(page)).toContainText(tooSoon);
    for (let i = 0; i < 45; i++) {
      await page.keyboard.down('Enter');
      await page.waitForTimeout(100);
    }
    await expect(toast(page)).toHaveCount(0);
    await page.keyboard.up('Enter');
    await expect(position(page)).toHaveText('3 / 4');
    expect(await checked()).toEqual([true, true, false, false]);
    // 다음 사진은 100%로 맞고 박스가 없다: 박스 편집기에서는 같은 자리가 불량 없음 단추다.
    await page.waitForTimeout(600);
    await firstClick(page, confirm(page));
    await at(page, 4, 4);
    await expect(none(page)).toBeEnabled();
    await secondClick(page);
    // 영역 편집기에서는 같은 자리가 칠한 것이 없어 쓸 수 없는 사진 확인 완료 단추다: 누를 것이 없어 말도 없다.
    if (box) await expect(toast(page)).toContainText(tooSoon);
    await page.waitForTimeout(1000);
    expect(await checked()).toEqual([true, true, true, false]);
    await expect(question(page)).toHaveCount(0);
    // 따로 누르면 확인한다.
    await none(page).click();
    await expect.poll(checked).toEqual([true, true, true, true]);
  });

  test(`${editor}: 불량 없음을 두 번 클릭해도 다음 사진은 확인 전이다`, async ({ page }) => {
    const id = await project(task, `불량 없음 두 번 ${editor}`, smallPhotos(2));
    await open(page, id);
    await firstClick(page, none(page));
    await at(page, 2, 2);
    await expect(none(page)).toBeEnabled();
    await secondClick(page);
    await expect(toast(page)).toContainText(tooSoon);
    await page.waitForTimeout(1000);
    const checked = async () => (await photosOf(id)).map((p) => p.reviewed);
    expect(await checked()).toEqual([true, false]);
    // 쉬지 않고 이어 누르는 동안은 누를 때마다 말한다. 쉰 뒤에 누르면 확인한다.
    for (let i = 0; i < 20; i++) {
      await secondClick(page);
      await page.waitForTimeout(200);
    }
    await expect(toast(page)).toContainText(tooSoon);
    expect(await checked()).toEqual([true, false]);
    await page.waitForTimeout(700);
    await firstClick(page, none(page));
    await expect.poll(checked).toEqual([true, true]);
  });

  test(`${editor}: 다음 사진이 나오기 전에 시작한 누름은 그 사진을 확인하지 않고 까닭을 말한다`, async ({
    page,
  }) => {
    const id = await project(task, `먼저 시작한 누름 ${editor}`, smallPhotos(4));
    await open(page, id);
    for (const n of [1, 2]) {
      await at(page, n, 4);
      await mark(page, id, n);
      if (n < 2) await page.keyboard.press(']');
    }
    const checked = async () => (await photosOf(id)).map((p) => p.reviewed);
    // 2번과 3번 사진의 화면 자료를 붙잡는다.
    const ids = (await photosOf(id)).map((p) => p.id);
    const gates = new Map<string, () => void>();
    const held = new Map(
      ids.slice(1, 3).map((x) => [x, new Promise<void>((done) => gates.set(x, done))]),
    );
    await page.route('**/*', async (route) => {
      const url = route.request().url();
      if (route.request().resourceType() === 'image' || /\/(original|mask)(\?|$)/.test(url))
        await held.get(ids.find((x) => url.includes(x)) ?? '');
      await route.continue().catch(() => undefined);
    });
    await page.reload();
    await page.locator('.strip button.thumb').first().click();
    await at(page, 1, 4);
    await look(page);
    for (const [n, button, start, end] of [
      [2, confirm(page), () => page.mouse.down(), () => page.mouse.up()],
      [3, none(page), () => page.keyboard.down('Space'), () => page.keyboard.up('Space')],
    ] as const) {
      await page.keyboard.press('c');
      await expect(position(page)).toHaveText(`${n} / 4`);
      await expect(stage(page).or(mask(page))).toHaveAttribute('aria-busy', 'true');
      await expect(button).toHaveAttribute('aria-disabled', 'true');
      await page.waitForTimeout(700);
      if (n === 2) await button.hover({ force: true });
      else await button.focus();
      await start();
      gates.get(ids[n - 1]!)!();
      await at(page, n, 4);
      // 오래 누르고 있어도 사진이 나오기 전에 시작한 누름이다.
      await page.waitForTimeout(700);
      await end();
      await expect(toast(page)).toContainText(tooSoon);
      await page.waitForTimeout(500);
      await expect(position(page)).toHaveText(`${n} / 4`);
      expect(await checked()).toEqual(ids.map((_, i) => i < n - 1));
    }
    // 사진을 보고 다시 누르면 확인한다.
    await none(page).click();
    await expect.poll(checked).toEqual([true, true, true, false]);
  });

  test(`${editor}: 다음 사진이 나오자마자 누른 C와 Shift+N은 세지 않고, 본 뒤에 누르면 확인한다`, async ({
    page,
  }) => {
    const id = await project(task, `나오자마자 ${editor}`, smallPhotos(5));
    await open(page, id);
    for (const n of [1, 2]) {
      await at(page, n, 5);
      await mark(page, id, n);
      if (n < 2) await page.keyboard.press(']');
    }
    await page.keyboard.press('[');
    await at(page, 1, 5);
    await look(page);
    const checked = async () => (await photosOf(id)).filter((p) => p.reviewed).length;
    for (const [n, first, second] of [
      [2, 'c', 'c'],
      [3, 'c', 'N'],
      [4, 'Shift+N', 'N'],
    ] as const) {
      const early = pressOnOpen(page, `${n} / 5`, second, 50);
      await page.keyboard.press(first);
      await early;
      await expect(toast(page)).toContainText(tooSoon);
      await page.waitForTimeout(800);
      await expect(position(page)).toHaveText(`${n} / 5`);
      expect(await checked()).toBe(n - 1);
      await expect(question(page)).toHaveCount(0);
    }
    await page.keyboard.press('Shift+N');
    await expect.poll(checked).toBe(4);
  });

  for (const how of ['받지 못해 다시 불러온', '보조 도구를 켠 채 열고 끈'] as const)
    test(`${editor}: ${how} 사진도 나온 뒤 0.4초부터 확인한다`, async ({ page }) => {
      const id = await project(task, `${how} ${editor}`, smallPhotos(3));
      await open(page, id);
      await mark(page, id, 1);
      const checked = async () => (await photosOf(id)).map((p) => p.reviewed);
      const ids = (await photosOf(id)).map((p) => p.id);
      const again = how === '받지 못해 다시 불러온';
      let fail = false;
      let late: Promise<void> | null = null;
      let release = () => {};
      await page.route('**/original*', async (route) => {
        if (!ids.slice(0, 2).some((x) => route.request().url().includes(x)))
          return route.continue();
        if (fail) return route.abort('connectionreset');
        if (late) await late;
        // 브라우저가 앞에서 받은 사진을 다시 쓰지 않게 한다.
        const response = await route.fetch().catch(() => null);
        if (response)
          await route
            .fulfill({ response, headers: { ...response.headers(), 'cache-control': 'no-store' } })
            .catch(() => undefined);
      });
      const tool = page.getByRole('button', { name: '보조 도구' });
      const thumb = (n: number) => page.locator('.strip button.thumb').nth(n - 1);
      // 1번: 표시가 있어 C로, 2번: 표시가 없어 Shift+N으로 확인한다.
      for (const [n, key, press] of [
        [1, 'c', 'c'],
        [2, 'N', 'Shift+N'],
      ] as const) {
        fail = again;
        late = again ? null : new Promise<void>((done) => (release = done));
        // 확인 전인 첫 사진, 곧 n번 사진이 열리지만 나오지 않는다.
        await page.reload();
        await expect(position(page)).toHaveText(`${n} / 3`, { timeout: 20_000 });
        if (!again) {
          await thumb(3).click();
          await at(page, 3, 3);
          await tool.click();
          await expect(tool).toHaveAttribute('aria-pressed', 'true');
          // 보조 도구가 앞 사진을 읽는 동안에는 사진을 옮기지 않는다.
          await expect(async () => {
            await thumb(n).click();
            await expect(position(page)).toHaveText(`${n} / 3`, { timeout: 500 });
          }).toPass();
        }
        // 사진이 없는 동안의 시간은 세지 않는다.
        await page.waitForTimeout(700);
        const early = pressOnOpen(page, `${n} / 3`, key, 50);
        if (again) {
          await expect(page.getByRole('button', { name: '사진 다시 불러오기' })).toBeVisible();
          fail = false;
          await page.getByRole('button', { name: '사진 다시 불러오기' }).click();
        } else {
          await tool.click();
          await page.waitForTimeout(300);
          release();
          late = null;
        }
        await early;
        await expect(toast(page)).toContainText(tooSoon);
        await page.waitForTimeout(700);
        await expect(position(page)).toHaveText(`${n} / 3`);
        expect((await checked())[n - 1]).toBe(false);
        await page.keyboard.press(press);
        await expect.poll(async () => (await checked())[n - 1]).toBe(true);
      }
    });
}

test('일부만 보이며 열린 사진도 창을 넓혀 100% 이상으로 전체가 보이면 바로 확인한다', async ({
  page,
}) => {
  const whole = () =>
    page.evaluate(() => {
      const view = document.querySelector('.zs-viewport[data-zoom]')!;
      const [frame, shown] = [view, view.querySelector('.zs-content')!].map((e) =>
        e.getBoundingClientRect(),
      );
      return {
        zoom: Number(view.getAttribute('data-zoom')) >= 1.5,
        whole: shown!.width <= frame!.width + 1 && shown!.height <= frame!.height + 1,
      };
    });
  await page.setViewportSize({ width: 1366, height: 768 });
  const photos = [0, 1, 2].map((i) => ({
    name: `part-${i}.png`,
    buffer: png(600, (x, y) => [190 + ((x + y + i) % 5), 192 + ((x * 3 + y) % 5), 194], 450),
  }));
  const id = await project('segmentation', '넓힌 창', photos);
  await openAreas(page, id);
  await page.keyboard.press('Shift+0');
  await expect(percent(page)).toHaveText('100%');
  while (!(await whole()).zoom) {
    const before = await percent(page).textContent();
    await page.keyboard.press('+');
    await expect(percent(page)).not.toHaveText(before!);
  }
  await page.keyboard.press(']');
  await at(page, 2, 3);
  await look(page);
  // 앞 사진의 배율로 열려 일부만 보인다: 묻는다.
  expect(await whole()).toEqual({ zoom: true, whole: false });
  await page.keyboard.press('Shift+N');
  await expect(question(page)).toContainText('사진의 일부만 보고 있습니다.');
  await page.keyboard.press(']');
  await at(page, 3, 3);
  await look(page);
  expect(await whole()).toEqual({ zoom: true, whole: false });
  await page.setViewportSize({ width: 2400, height: 1500 });
  await expect.poll(whole).toEqual({ zoom: true, whole: true });
  await page.keyboard.press('Shift+N');
  await expect.poll(savedArea(id, 3)).toEqual({ reviewed: true, areas: [] });
  await expect(question(page)).toHaveCount(0);
  expect((await photo(id, 2)).reviewed).toBe(false);
});

test('100%로 본 채 다음 사진을 열어도 그 사진은 다시 묻는다', async ({ page }) => {
  const id = await project('detection', '100% 이어지지 않음', largePhotos());
  await openBoxes(page, id);
  const fitted = (await percent(page).textContent())!;
  await page.keyboard.press('Shift+0');
  await expect(percent(page)).toHaveText('100%');
  await page.keyboard.press(']');
  await at(page, 2, 3);
  await expect(percent(page)).toHaveText(fitted);
  await look(page);
  await page.keyboard.press('Shift+N');
  await expect(question(page)).toContainText(`사진을 ${fitted}로 줄여 보고 있습니다.`);
  expect(await saved(id, 2)()).toEqual({ reviewed: false, boxes: 0 });
});

/* ---------- 다른 사람이 바꿔 저장이 거절된 때 ---------- */

/** 화면을 보고 판단할 그림. 저장소 밖의 폴더를 지정했을 때만 남긴다. */
async function capture(page: Page, name: string) {
  const folder = process.env.MV_LOOK_DIR;
  if (!folder) return;
  mkdirSync(folder, { recursive: true });
  const { width } = page.viewportSize()!;
  await page.screenshot({ path: join(folder, `${name}-${width}.png`), animations: 'disabled' });
}

/** 다른 사람이 n번 사진을 바꾼다: 박스는 옮기고, 영역은 다른 곳을 더 칠한다. 확인 전으로 둔다. */
async function changeByAnother(id: string, n: number, task: 'detection' | 'segmentation') {
  const { id: photoId, revision } = await photo(id, n);
  if (task === 'detection')
    await api(
      `/projects/${id}/photos/${photoId}/annotation`,
      {
        revision,
        reviewed: false,
        boxes: [{ id: 'another', cls: '이물', x: 150, y: 100, w: 40, h: 30 }],
      },
      'PUT',
    );
  else
    await api(
      `/projects/${id}/photos/${photoId}/mask`,
      {
        revision,
        reviewed: false,
        base: 'current',
        strokes: [{ kind: 'brush', cls: '이물', points: [[180, 120]], diameter: 20 }],
      },
      'PUT',
    );
}

/**
 * 다른 사람의 것이 화면에 나온 순간부터 0.25초 동안 C를 이어 누른다. 시험의 왕복 시간에 기대지 않으려고 화면 안에서
 * 누른다. 나온 순간: 저장 줄의 오류가 있고(retry면 다시 불러오기를 눌러 사라지고) 사진 자리가 준비되었을 때다.
 */
const pressOnRenewal = (page: Page, retry: boolean) =>
  page.evaluate((again) => {
    const press = (type: string) =>
      document.body.dispatchEvent(
        new KeyboardEvent(type, { key: 'c', code: 'KeyC', bubbles: true, cancelable: true }),
      );
    if (again) document.querySelector<HTMLButtonElement>('.save-line.error button')!.click();
    let from = 0;
    let presses = 0;
    const step = () => {
      const t = performance.now();
      const area = document.querySelector('.stage[aria-busy], .mask-stage[aria-busy]');
      const error = document.querySelector('.save-line.error') !== null;
      if (!from && error !== again && area?.getAttribute('aria-busy') === 'false') from = t;
      if (from && t - from > 250) {
        document.body.dataset.pressed = String(presses);
        return;
      }
      if (from) {
        press('keydown');
        press('keyup');
        presses++;
      }
      requestAnimationFrame(step);
    };
    step();
  }, retry);

for (const task of ['detection', 'segmentation'] as const)
  for (const { how, size } of [
    { how: '거절되며 나온', size: { width: 1366, height: 768 } },
    { how: '거절되며 나온', size: { width: 1920, height: 1080 } },
    { how: '다시 불러온', size: { width: 1366, height: 768 } },
  ]) {
    const box = task === 'detection';
    const what = box ? '박스' : '영역';
    test(`${size.width}x${size.height} › 다른 사람이 바꿔 ${how} ${what}: 이어 누른 C는 확인하지 않고, 볼 시간이 지난 뒤의 C만 저장한다`, async ({
      page,
    }) => {
      await page.setViewportSize(size);
      const retry = how === '다시 불러온';
      const id = await project(task, `${how} ${what}`, smallPhotos(2));
      await (box ? openBoxes : openAreas)(page, id);
      await drag(page, [0.2, 0.3], [0.4, 0.5]);
      if (!box) await page.keyboard.press('Control+s');
      await expect(line(page)).toContainText('저장됨');
      await page.waitForLoadState('networkidle');
      const before = (await page.locator('.det-main .zs').boundingBox())!;
      await changeByAnother(id, 1, task);
      const theirs = await photo(id, 1);
      let sent = 0;
      page.on('request', (r) => {
        if (r.method() === 'PUT' && /\/(annotation|mask)$/.test(new URL(r.url()).pathname)) sent++;
      });
      let cut = retry;
      await page.route('**/photos?limit=500*', (r) => (cut ? r.abort() : r.fallback()));
      if (retry) {
        await page.keyboard.press('c');
        await expect(line(page)).toContainText('불러오지 못했습니다');
        cut = false;
        await pressOnRenewal(page, true);
      } else {
        await pressOnRenewal(page, false);
        await page.keyboard.press('c');
      }
      await expect(page.locator('body[data-pressed]')).toBeAttached();
      expect(Number(await page.locator('body').getAttribute('data-pressed'))).toBeGreaterThan(1);
      await page.waitForTimeout(1000);
      // 첫 C만 보냈고 서버가 거절했다. 다른 사람의 것이 그대로 확인 전이고, 까닭을 적은 줄도 남아 있다.
      expect(sent).toBe(1);
      expect(await photo(id, 1)).toEqual(theirs);
      expect(theirs.reviewed).toBe(false);
      await expect(position(page)).toHaveText('1 / 2');
      await expect(toast(page)).toContainText(
        `${box ? '박스가' : '영역이'} 방금 바뀌어 이 누름은 세지 않았습니다.`,
      );
      if (!retry) await capture(page, `refused-${task}`);
      if (!retry) await expect(line(page)).toContainText('불러왔습니다');
      expect(await page.locator('.det-main .zs').boundingBox()).toEqual(before);
      await page.keyboard.press('c');
      await at(page, 2, 2);
      const now = await photo(id, 1);
      expect(now.reviewed).toBe(true);
      if (box) expect(now.boxes).toMatchObject([{ x: 150, y: 100 }]);
      else expect(now.maskClasses?.toSorted()).toEqual(['긁힘', '이물']);
      expect(sent).toBe(2);
    });
  }

test('두 사진의 저장이 차례로 거절되면 저장 줄은 나중 사진을 말하고, 그 사진을 저장되었다고 알리지 않는다', async ({
  page,
}) => {
  const id = await project('detection', '거절된 두 사진', smallPhotos(3));
  await openBoxes(page, id);
  const refuse = async (n: number) => {
    await at(page, n, 3);
    await page.waitForLoadState('networkidle');
    await changeByAnother(id, n, 'detection');
    await drag(page, [0.2, 0.3], [0.4, 0.5]);
    await page.keyboard.press(']');
    await expect(line(page)).toContainText(`part-${n - 1}.png`);
    await expect(line(page)).toContainText('최신 박스를 불러왔습니다');
  };
  await refuse(1);
  await refuse(2);
  await at(page, 3, 3);
  await page.waitForTimeout(1000);
  await expect(line(page)).toContainText('part-1.png');
  await expect(page.getByText(/저장되었고 확인 전입니다/)).toHaveCount(0);
  // 나중 것을 보고 물리면 앞의 것을 말한다: 잃은 말이 없다.
  await line(page).getByRole('button').click();
  await at(page, 2, 3);
  await expect(boxes(page)).toHaveCount(1);
  await line(page).getByRole('button').click();
  await expect(line(page)).toContainText('part-0.png');
  expect((await photosOf(id)).map((p) => p.boxes?.map((b) => b.x) ?? [])).toEqual([
    [150],
    [150],
    [],
  ]);
});

for (const task of ['detection', 'segmentation'] as const) {
  const box = task === 'detection';
  const what = box ? '박스' : '영역';
  test(`연결이 돌아와 다른 사람이 바꾼 ${what} 표시가 나타나면 그때부터 확인 시간을 센다`, async ({
    page,
  }) => {
    const id = await project(task, `다시 읽은 ${what}`, smallPhotos(2));
    await page.addInitScript((p) => localStorage.setItem(`mv.drafts.auto.${p}`, 'off'), id);
    await page.goto(`/p/${id}/data`);
    await expect(box ? stage(page) : mask(page)).toHaveAttribute('aria-busy', 'false');
    if (box) await expect(confirm(page)).toHaveCount(0);
    else await expect(confirm(page)).toBeDisabled();
    await waitForMarks(page);
    await changeByAnother(id, 1, task);
    const theirs = await photo(id, 1);
    // 왕복 시간의 영향을 받지 않도록 새 표시가 나온 첫 프레임에 페이지 안에서 누른다.
    await page.evaluate(async () => {
      window.dispatchEvent(new Event('offline'));
      window.dispatchEvent(new Event('online'));
      for (let frame = 0; frame < 600; frame++) {
        await new Promise(requestAnimationFrame);
        const ready = [
          ...document.querySelectorAll('button:enabled:not([aria-disabled=true])'),
        ].some((b) => b.textContent?.startsWith('사진 확인 완료'));
        if (!ready) continue;
        for (const type of ['keydown', 'keyup'])
          document.body.dispatchEvent(
            new KeyboardEvent(type, { key: 'c', code: 'KeyC', bubbles: true, cancelable: true }),
          );
        return;
      }
      throw new Error('확인 단추가 나오지 않았습니다.');
    });
    await expect(toast(page)).toContainText(box ? '박스가 방금' : '영역이 방금');
    expect(await photo(id, 1)).toEqual(theirs);
    await waitForMarks(page);
    await page.keyboard.press('c');
    await expect.poll(async () => (await photo(id, 1)).reviewed).toBe(true);
  });
}

for (const task of ['detection', 'segmentation'] as const)
  for (const width of [1366, 1920])
    test(`${task} ${width} 불량 없음은 가장 작은 불량에 맞춰 묻는다`, async ({ page }) => {
      await page.setViewportSize({ width, height: width === 1366 ? 768 : 1080 });
      const id = await project(task, '필요한 배율', largePhotos());
      for (const pixels of [3, 120]) {
        await api(`/projects/${id}/smallest-defect`, { pixels }, 'PUT');
        const read = page.waitForResponse((r) => r.url().endsWith('/smallest-defect'), {
          timeout: 10_000,
        });
        await page.goto(`/p/${id}/data`);
        await read;
        await expect(task === 'detection' ? stage(page) : mask(page)).toHaveAttribute(
          'aria-busy',
          'false',
        );
        await waitForMarks(page);
        await page.keyboard.press('Shift+N');
        if (pixels === 3) {
          await expect(question(page)).toContainText('400%로 보십시오');
          expect((await photo(id, 1)).reviewed).toBe(false);
          await capture(page, `scale-${task}`);
          await question(page).getByRole('button', { name: '400%로 보기' }).click();
          await expect(percent(page)).toHaveText('400%');
          await expect(question(page)).toHaveCount(0);
        } else {
          await expect.poll(async () => (await photo(id, 1)).reviewed).toBe(true);
        }
      }
    });

test('이름표에서 잰 크기는 불량 없음을 묻는 배율을 높이기만 한다', async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const id = await project('detection', '잰 크기', largePhotos());
  // 셋째 사진에만 확인한 박스가 있다. 큰 불량만 표시된 동안에도 100%보다 줄여 본 사진은 묻는다.
  for (const [side, target] of [
    [120, '100%'],
    [3, '400%'],
  ] as const) {
    const { id: photoId, revision } = await photo(id, 3);
    await api(
      `/projects/${id}/photos/${photoId}/annotation`,
      {
        revision,
        reviewed: true,
        boxes: [{ id: 'measured', cls: '이물', x: 100, y: 100, w: side, h: 150 }],
      },
      'PUT',
    );
    await expect
      .poll(async () => (await api<{ pixels: number }>(`/projects/${id}/smallest-defect`)).pixels)
      .toBe(side);
    const read = page.waitForResponse((r) => r.url().endsWith('/smallest-defect'));
    await page.goto(`/p/${id}/data`);
    await read;
    await expect(stage(page)).toHaveAttribute('aria-busy', 'false');
    await waitForMarks(page);
    await page.keyboard.press('Shift+N');
    await expect(question(page)).toContainText(`${target}로 보십시오`);
    expect((await photo(id, 1)).reviewed).toBe(false);
  }
});

/* ---------- 화면이 사진을 아직 다 표시하지 못한 때 ---------- */

const NOT_SHOWN = '사진을 아직 다 표시하지 못했습니다. 표시가 끝난 뒤 다시 누르십시오.';
const writes = (page: Page) => {
  const sent: string[] = [];
  page.on('request', (r) => {
    if (r.method() !== 'GET' && /\/(annotation|mask)$/.test(new URL(r.url()).pathname))
      sent.push(r.method());
  });
  return sent;
};

for (const task of ['detection', 'segmentation'] as const) {
  const canvas = (page: Page) => (task === 'detection' ? stage(page) : mask(page));

  test(`${task} 사진이 나온 뒤 화면이 0.25초 멈추면 줄여 보았다고 하지 않고, 다 표시한 뒤 한 번 눌러 확인한다`, async ({
    page,
  }) => {
    const id = await project(task, '잠깐 멈춘 화면', smallPhotos(2));
    const sent = writes(page);
    await page.addInitScript((p) => {
      localStorage.setItem(`mv.drafts.auto.${p}`, 'off');
      const said: { text: string; buttons: number }[] = [];
      Object.assign(window, { said });
      let stalled = false;
      const press = () => {
        for (const type of ['keydown', 'keyup'])
          document.body.dispatchEvent(
            new KeyboardEvent(type, {
              key: 'N',
              code: 'KeyN',
              shiftKey: true,
              bubbles: true,
              cancelable: true,
            }),
          );
      };
      new MutationObserver(() => {
        const note = document.querySelector('.reduced-photo');
        if (note && said.at(-1)?.text !== note.textContent)
          said.push({
            text: note.textContent ?? '',
            buttons: note.querySelectorAll('button').length,
          });
        if (
          stalled ||
          !document.querySelector(
            '.stage[aria-busy="false"], .mask-stage[aria-busy="false"], [role="application"][aria-busy="false"]',
          )
        )
          return;
        stalled = true;
        setTimeout(() => {
          const from = performance.now();
          while (performance.now() - from < 250);
        }, 100);
        // 확인하는 누름을 받기 시작한 직후, 아직 본 것으로 세기 전에 두 번 누른다.
        setTimeout(press, 450);
        setTimeout(press, 510);
      }).observe(document, { subtree: true, childList: true, attributes: true });
    }, id);
    await page.goto(`/p/${id}/data`);
    await expect(canvas(page)).toHaveAttribute('aria-busy', 'false', { timeout: 20_000 });
    const said = () =>
      page.evaluate(
        () => (window as unknown as { said: { text: string; buttons: number }[] }).said,
      );
    await expect.poll(said).toEqual([{ text: NOT_SHOWN, buttons: 0 }]);
    await expect(question(page)).toHaveCount(0);
    expect(sent).toEqual([]);
    await expect(position(page)).toHaveText('1 / 2');
    await page.keyboard.press('Shift+N');
    await at(page, 2, 2);
    expect(sent).toEqual(['PUT']);
    expect((await photo(id, 1)).reviewed).toBe(true);
  });

  for (const viewport of [
    { width: 1366, height: 768 },
    { width: 1920, height: 1080 },
  ])
    test(`${task} ${viewport.width} 다 표시하지 못한 사진은 몇 번 눌러도 확인하지 않고, 다 표시하면 물음이 사라진다`, async ({
      page,
    }) => {
      await page.setViewportSize(viewport);
      const id = await project(task, '표시가 늦는 화면', smallPhotos(2));
      const sent = writes(page);
      // 본 시간을 세는 화면의 답을 붙잡는다. 놓을 때까지 사진은 본 것이 되지 않는다.
      await page.addInitScript((p) => {
        localStorage.setItem(`mv.drafts.auto.${p}`, 'off');
        const Real = window.IntersectionObserver;
        let held: (() => void)[] | null = [];
        window.IntersectionObserver = class extends Real {
          constructor(run: IntersectionObserverCallback, options?: IntersectionObserverInit) {
            super((entries, self) => {
              if (held && entries.some((e) => e.target.matches('.zs-viewport')))
                held.push(() => run(entries, self));
              else run(entries, self);
            }, options);
          }
        };
        Object.assign(window, {
          showAll: () => {
            const waiting = held ?? [];
            held = null;
            for (const run of waiting) run();
          },
        });
      }, id);
      await page.goto(`/p/${id}/data`);
      await expect(canvas(page)).toHaveAttribute('aria-busy', 'false', { timeout: 20_000 });
      await waitForMarks(page);
      expect(Number.parseInt((await percent(page).textContent())!)).toBeGreaterThan(100);
      await page.keyboard.press('Shift+N');
      await expect(question(page)).toHaveText(NOT_SHOWN);
      await expect(question(page).getByRole('button')).toHaveCount(0);
      await capture(page, `not-shown-${task}`);
      await page.keyboard.press('Shift+N');
      await readQuestion(page);
      await page.keyboard.press('Shift+N');
      await page.waitForTimeout(500);
      await expect(question(page)).toHaveText(NOT_SHOWN);
      expect(sent).toEqual([]);
      expect((await photo(id, 1)).reviewed).toBe(false);
      await page.evaluate(() => (window as unknown as { showAll: () => void }).showAll());
      await expect(question(page)).toHaveCount(0);
      expect(sent).toEqual([]);
      await page.keyboard.press('Shift+N');
      await at(page, 2, 2);
      expect(sent).toEqual(['PUT']);
      expect((await photo(id, 1)).reviewed).toBe(true);
    });
}

test('줄여 본 사진의 물음은 100%로 보면 말이 바뀌고, 원본까지 표시한 뒤 사라지면 한 번 눌러 확인한다', async ({
  page,
}) => {
  const id = await project('detection', '물은 뒤 확대', largePhotos());
  let release!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route('**/photos/*/full.jpg', async (route) => {
    await held;
    await route.continue();
  });
  try {
    await openBoxes(page, id);
    await page.keyboard.press('Shift+N');
    await expect(question(page)).toContainText('줄여 보고 있습니다.');
    await question(page).getByRole('button', { name: '100%로 보기' }).click();
    await expect(percent(page)).toHaveText('100%');
    await expect(question(page)).toHaveText(NOT_SHOWN);
    await expect(question(page).getByRole('button')).toHaveCount(0);
    await readQuestion(page);
    await page.keyboard.press('Shift+N');
    await page.waitForTimeout(500);
    await expect(question(page)).toHaveText(NOT_SHOWN);
    expect((await photo(id, 1)).reviewed).toBe(false);
  } finally {
    release();
  }
  await expect(question(page)).toHaveCount(0);
  expect((await photo(id, 1)).reviewed).toBe(false);
  await page.keyboard.press('Shift+N');
  await at(page, 2, 3);
  expect((await photo(id, 1)).reviewed).toBe(true);
});

test('줄여 본 사진을 확대했으나 원본을 받지 못하면 물음이 끝나고, 다시 누르면 일부만 본다고 묻는다', async ({
  page,
}) => {
  const id = await project('detection', '확대한 원본을 받지 못함', largePhotos());
  await page.route('**/photos/*/full.jpg', (route) => route.abort());
  await openBoxes(page, id);
  await page.keyboard.press('Shift+N');
  await question(page).getByRole('button', { name: '100%로 보기' }).click();
  await expect(page.locator('.zs')).toHaveAttribute('data-original-not-seen', 'not-loaded');
  await expect(question(page)).toHaveCount(0);
  await page.keyboard.press('Shift+N');
  await expect(question(page)).toContainText('사진의 일부만 보고 있습니다.');
  expect((await photo(id, 1)).reviewed).toBe(false);
});

/* ---------- 끝내 본 것으로 세지 않는 사진 ---------- */

const ORIGINAL_LATE =
  '이 사진의 원본을 아직 받지 못했습니다. 지금 보이는 사진에서는 작은 불량이 보이지 않을 수 있습니다. 그대로 불량 없음으로 확인하려면 한 번 더 누르십시오.';
const ORIGINAL_LOST =
  '이 사진의 원본을 받지 못했습니다. 지금 보이는 사진에서는 작은 불량이 보이지 않을 수 있습니다. 그대로 불량 없음으로 확인하려면 한 번 더 누르십시오.';
const NOTHING_SHARPER =
  '이 사진은 지금 보이는 것보다 선명한 사진이 없습니다. 작은 불량은 보이지 않을 수 있습니다. 그대로 불량 없음으로 확인하려면 한 번 더 누르십시오.';
const NOT_COUNTED =
  '사진이 모두 표시되었는지 확인하지 못했습니다. 작은 불량은 보이지 않을 수 있습니다. 그대로 불량 없음으로 확인하려면 한 번 더 누르십시오.';
/** 화면이 원본을 기다리는 한도 (REREAD_LIMIT_MS, 8초)와 여유 */
const LIMIT = { timeout: 11_000 };
const ORIGINAL = '**/photos/*/full.jpg';

/** 물음에 배율이나 단추가 없고, 읽기 전의 누름은 아무것도 하지 않으며, 읽은 뒤의 누름은 확인한다. */
async function confirmsAfterReading(page: Page, id: string, text: string, sent: string[], of = 3) {
  await expect(question(page)).toHaveText(text);
  await expect(question(page).getByRole('button')).toHaveCount(0);
  await page.keyboard.press('Shift+N');
  await page.waitForTimeout(400);
  await expect(question(page)).toHaveText(text);
  expect(sent).toEqual([]);
  await page.waitForTimeout(900);
  await page.keyboard.press('Shift+N');
  await at(page, 2, of);
  expect(sent).toEqual(['PUT']);
  expect((await photo(id, 1)).reviewed).toBe(true);
}
/** 줄인 사진의 맞춤이 필요한 배율(10%)보다 크다 */
async function statedLarge(name: string, task: 'detection' | 'segmentation' = 'detection') {
  const id = await project(task, name, largePhotos());
  await api(`/projects/${id}/smallest-defect`, { pixels: 120 }, 'PUT');
  return id;
}

test('원본을 받지 못한 뒤 전체를 보면 받지 못했다고 말하고, 읽은 뒤 다시 누르면 확인한다', async ({
  page,
}) => {
  const id = await statedLarge('받지 못한 원본');
  const sent = writes(page);
  await page.route(ORIGINAL, (route) => route.abort());
  await openBoxes(page, id);
  await page.keyboard.press('Shift+0');
  await expect(page.locator('.zs')).toHaveAttribute('data-original-not-seen', 'not-loaded');
  await page.keyboard.press('0');
  await expect(percent(page)).not.toHaveText('100%');
  await page.keyboard.press('Shift+N');
  await expect(question(page)).toHaveText(ORIGINAL_LOST);
  await expect(page.locator('.zs').getByRole('button', { name: '다시 받기' })).toBeEnabled();
  await capture(page, 'original-lost');
  await confirmsAfterReading(page, id, ORIGINAL_LOST, sent);
});

test.describe('전체를 볼 때에도 원본이 필요한 고해상도 화면', () => {
  test.use({ deviceScaleFactor: 3, viewport: { width: 1920, height: 1080 } });

  for (const task of ['detection', 'segmentation'] as const) {
    const open = task === 'detection' ? openBoxes : openAreas;

    test(`${task} 원본을 받지 못하면 받지 못했다고 말하고, 읽은 뒤 다시 누르면 확인한다`, async ({
      page,
    }) => {
      const id = await statedLarge('고해상도 받지 못함', task);
      const sent = writes(page);
      await page.route(ORIGINAL, (route) => route.abort());
      await open(page, id);
      await expect(page.locator('.zs')).toHaveAttribute('data-original-not-seen', 'not-loaded');
      await page.keyboard.press('Shift+N');
      await expect(page.locator('.zs').getByRole('button', { name: '다시 받기' })).toBeEnabled();
      await confirmsAfterReading(page, id, ORIGINAL_LOST, sent);
    });

    test(`${task} 원본의 답이 오지 않으면 8초까지는 기다리고, 그 뒤에는 읽고 다시 눌러 확인한다`, async ({
      page,
    }) => {
      const id = await statedLarge('고해상도 답 없음', task);
      const sent = writes(page);
      let asked = 0;
      await page.route(ORIGINAL, () => {
        asked ||= Date.now();
        return new Promise(() => undefined);
      });
      await open(page, id);
      await page.keyboard.press('Shift+N');
      await expect(question(page)).toHaveText(NOT_SHOWN);
      await readQuestion(page);
      await page.keyboard.press('Shift+N');
      await expect(question(page)).toHaveText(NOT_SHOWN);
      await expect(question(page)).toHaveText(ORIGINAL_LATE, LIMIT);
      // 누른 때가 아니라 원본을 청한 때부터 센다
      const waited = Date.now() - asked;
      console.info(task, '원본을 청한 뒤 문장이 바뀌기까지', waited);
      expect(waited).toBeGreaterThan(7_500);
      expect(waited).toBeLessThan(9_500);
      await capture(page, `original-late-${task}`);
      await confirmsAfterReading(page, id, ORIGINAL_LATE, sent);
    });
  }

  test('한도가 지난 뒤에 온 원본도 본 것으로 세고, 물음이 사라진 뒤 한 번 눌러 확인한다', async ({
    page,
  }) => {
    const id = await statedLarge('늦게 온 원본');
    const sent = writes(page);
    let release!: () => void;
    const held = new Promise<void>((resolve) => {
      release = resolve;
    });
    await page.route(ORIGINAL, async (route) => {
      await held;
      await route.continue();
    });
    try {
      await openBoxes(page, id);
      // 한도가 이미 지났으면 처음부터 아직 받지 못했다고 말한다
      await page.waitForTimeout(8_000);
      await page.keyboard.press('Shift+N');
      await expect(question(page)).toHaveText(ORIGINAL_LATE);
    } finally {
      release();
    }
    await expect(question(page)).toHaveCount(0);
    expect(sent).toEqual([]);
    await page.keyboard.press('Shift+N');
    await at(page, 2, 3);
    expect(sent).toEqual(['PUT']);
  });

  test('기다리던 원본을 받지 못하게 되면 물음은 남고 말만 바뀐다', async ({ page }) => {
    const id = await statedLarge('기다리다 받지 못함');
    const sent = writes(page);
    let fail!: () => void;
    const held = new Promise<void>((resolve) => {
      fail = resolve;
    });
    await page.route(ORIGINAL, async (route) => {
      await held;
      await route.abort();
    });
    await openBoxes(page, id);
    await page.keyboard.press('Shift+N');
    await expect(question(page)).toHaveText(NOT_SHOWN);
    await readQuestion(page);
    fail();
    await confirmsAfterReading(page, id, ORIGINAL_LOST, sent);
  });
});

test('줄여 본 물음에서 확대한 원본의 답이 오지 않으면 8초 뒤 읽고 다시 눌러 확인한다', async ({
  page,
}) => {
  const id = await project('detection', '확대한 원본의 답 없음', largePhotos());
  const sent = writes(page);
  await page.route(ORIGINAL, () => new Promise(() => undefined));
  await openBoxes(page, id);
  await page.keyboard.press('Shift+N');
  await question(page).getByRole('button', { name: '100%로 보기' }).click();
  await expect(question(page)).toHaveText(NOT_SHOWN);
  await expect(question(page)).toHaveText(ORIGINAL_LATE, LIMIT);
  await confirmsAfterReading(page, id, ORIGINAL_LATE, sent);
});

test('알린 크기보다 작은 사진뿐이면 더 선명한 사진이 없다고 말하고, 읽은 뒤 다시 누르면 확인한다', async ({
  page,
}) => {
  const id = await project('detection', '작은 그림', smallPhotos(3));
  const sent = writes(page);
  await page.route(/\/photos\?/, async (route) => {
    const response = await route.fetch();
    const body = await response.json();
    for (const p of body.items) Object.assign(p, { width: p.width * 2, height: p.height * 2 });
    await route.fulfill({ response, json: body });
  });
  await openBoxes(page, id);
  expect(Number.parseInt((await percent(page).textContent())!)).toBeGreaterThan(100);
  await page.keyboard.press('Shift+N');
  await confirmsAfterReading(page, id, NOTHING_SHARPER, sent);
});

test('창이 보이지 않는 동안에는 한도가 없고, 다시 보인 뒤 8초까지 세지 못하면 확인하지 못했다고 말한다', async ({
  page,
}) => {
  test.setTimeout(60_000);
  const id = await project('detection', '보이지 않는 창', smallPhotos(3));
  const sent = writes(page);
  await page.addInitScript(() => {
    let hidden = false;
    Object.defineProperty(document, 'hidden', { get: () => hidden });
    Object.assign(window, {
      hide: (now: boolean) => {
        hidden = now;
        document.dispatchEvent(new Event('visibilitychange'));
      },
    });
    const Real = window.IntersectionObserver;
    window.IntersectionObserver = class extends Real {
      constructor(run: IntersectionObserverCallback, options?: IntersectionObserverInit) {
        super((entries, self) => {
          if (!entries.some((e) => e.target.matches('.zs-viewport'))) run(entries, self);
        }, options);
      }
    };
  });
  const hide = (now: boolean) =>
    page.evaluate((h) => (window as unknown as { hide: (h: boolean) => void }).hide(h), now);
  await openBoxes(page, id);
  await page.keyboard.press('Shift+N');
  await expect(question(page)).toHaveText(NOT_SHOWN);
  await hide(true);
  await page.waitForTimeout(9_500);
  await expect(question(page)).toHaveText(NOT_SHOWN);
  await hide(false);
  await page.waitForTimeout(6_500);
  await expect(question(page)).toHaveText(NOT_SHOWN);
  await expect(question(page)).toHaveText(NOT_COUNTED);
  await confirmsAfterReading(page, id, NOT_COUNTED, sent);
});
