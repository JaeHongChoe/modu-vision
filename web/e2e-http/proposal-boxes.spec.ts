import { mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test, type Locator, type Page } from '@playwright/test';
import { png } from './images';
import { SIDE, padPhoto, photosOf } from './label-photos';
import { api, fixture, upload } from './site-helpers';

// 사전 박스(학습한 모델이 만든 박스)와 초안(비슷한 곳으로 만든 박스)의 검수. 실제 서버에 저장된 값을 다시 읽어 확인한다.
// 모델은 학습하지 않는다: 모델이 낸 박스만 서버의 표에 넣고(proposal_fixture.py) 그 뒤는 모두 제품의 동작이다.

type Box = { cls: string; x: number; y: number; w: number; h: number; id?: string };
type Proposed = Box & { score: number; certainty: 'certain' | 'ambiguous' };
type Stored = {
  photo: { reviewed: boolean; revision: number; boxes: Box[] };
  batch: { confirmedAt: string | null; proposals: { id: string; status: string }[] };
};
type Drafts = { drafts: (Box & { id: string })[] };

const MODEL = 'model_fixture';
const SIZES = [
  { width: 1366, height: 768 },
  { width: 1920, height: 1080 },
];
const W = 800;
const H = 600;
/** 밝은 판에 가는 긁힘 하나. 모델이 낸 박스는 모두 다른 자리에 있다. */
const scratchPhoto = (seed: number) =>
  png(
    W,
    (x, y) => {
      const n = (x * 7 + y * 11 + seed * 13) % 9;
      return x >= 612 && x < 636 && Math.abs(y - (470 + (x - 612) / 3)) < 2
        ? [60, 52, 50]
        : [212 + n, 214 + n, 210 + n];
    },
    H,
  );

// 시험이 끝날 때 붙잡아 둔 답은 보내지 않아도 된다.
test.afterEach(({ page }) => page.unrouteAll({ behavior: 'ignoreErrors' }));

const side = (page: Page) => page.locator('.proposal-side');
const rows = (page: Page) => page.locator('.proposal-list > li');
const stored = (id: string, photo: string) =>
  api<Stored>(`/projects/${id}/photos/${photo}/prelabel`);
const draftsOf = (id: string, photo: string) =>
  api<Drafts>(`/projects/${id}/photos/${photo}/label-drafts`);
const pixels = (boxes: Box[]) =>
  boxes.map(({ cls, x, y, w, h }) => [cls, x, y, w, h].join(' ')).sort();
const propose = (id: string, wanted: Record<string, Proposed[]>) =>
  fixture('proposal_fixture', id, MODEL, JSON.stringify(wanted));

async function project(name: string, label: string, files: { name: string; buffer: Buffer }[]) {
  const { id } = await api<{ id: string }>('/projects', { task: 'detection', name });
  await api(`/projects/${id}/labels`, { name: label });
  await upload(id, files);
  return { id, photos: await photosOf(id) };
}

/** 모델이 있는 프로젝트의 화면처럼 편집기 위에 사전 박스 줄을 함께 보인다 (편집기의 높이가 실제와 같게). */
async function withModel(page: Page, id: string) {
  await page.addInitScript((p) => localStorage.setItem(`mv.drafts.auto.${p}`, 'off'), id);
  await page.route(`**/api/v2/projects/${id}`, async (route) => {
    if (route.request().method() !== 'GET') return route.continue();
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...(await response.json()), latestModelId: MODEL } });
  });
  await page.route(`**/models/${MODEL}/prelabel-calibration`, (route) =>
    route.fulfill({
      json: {
        modelId: MODEL,
        status: 'ready',
        validationPhotos: 40,
        defectivePhotos: 20,
        truthBoxes: 20,
        budgets: [1, 3, 5, 10].map((budget) => ({
          budget,
          threshold: 0.01,
          falsePerPhoto: budget,
          pointingRecall: 0.5,
          iou50Recall: 0.4,
          medianProposals: budget,
          p90Proposals: budget + 1,
          truncatedPhotos: 0,
        })),
      },
    }),
  );
}

/** 화면을 보고 판단할 그림. 저장소 밖의 폴더를 지정했을 때만 남긴다. */
async function look(page: Page, name: string) {
  const folder = process.env.MV_LOOK_DIR;
  if (!folder) return;
  mkdirSync(folder, { recursive: true });
  const { width } = page.viewportSize()!;
  await page.screenshot({ path: join(folder, `${name}-${width}.png`), animations: 'disabled' });
}

/** 사진이 화면에 나온 지 0.4초가 지났다. 그 전에 시작한 확인의 누름은 세지 않는다. */
async function seen(page: Page) {
  await expect(page.locator('.det-main .stage')).toHaveAttribute('aria-busy', 'false');
  await page.waitForTimeout(500);
}

/** 불량 없음으로 확인한다. 100%로 본 적이 없는 사진은 한 번 더 누르라고 묻고, 물음을 읽을 시간이 지난 누름만 답이다. */
async function confirmNone(page: Page, number: number, press: () => Promise<void>) {
  const done = page.locator('.toast', {
    hasText: `${number}번 사진을 불량 없음으로 표시했습니다.`,
  });
  const question = page.locator('.reduced-photo');
  await press();
  await expect(done.or(question)).toBeVisible();
  if (await question.isVisible()) {
    await page.waitForTimeout(1100);
    await press();
  }
  await expect(done).toBeVisible();
}

const box = async (target: Locator) => (await target.boundingBox())!;

/** 비슷한 곳으로 만든 초안 3개와 모델이 낸 박스 1개가 한 사진에 있다. 모델의 박스는 첫 초안과 같은 자리다. */
async function bothKinds(name: string) {
  const made = [0, 1].map((i) => ({ name: `pad-${i}.png`, ...padPhoto(i) }));
  const { id, photos } = await project(name, '패드', made);
  const photo = photos[0]!;
  const [x, y] = made[0]!.pads[0]!;
  await api(
    `/projects/${id}/photos/${photo.id}/annotation`,
    {
      revision: photo.revision,
      reviewed: false,
      boxes: [{ id: 'seed', cls: '패드', x, y, w: SIDE, h: SIDE }],
    },
    'PUT',
  );
  await api(`/projects/${id}/label-drafts/similar`, {
    photoId: photo.id,
    boxId: 'seed',
    photoIds: [photo.id],
  });
  const { drafts } = await draftsOf(id, photo.id);
  expect(drafts).toHaveLength(3);
  const first = drafts[0]!;
  await propose(id, {
    [photo.id]: [
      {
        cls: '패드',
        x: first.x,
        y: first.y,
        w: first.w,
        h: first.h,
        score: 0.8,
        certainty: 'certain',
      },
    ],
  });
  return { id, photo };
}

test('사전 박스를 채택해 덮인 초안은 목록에서 빠지고, 모두 채택은 한 번에 보이는 초안만 저장한다', async ({
  page,
}) => {
  const { id, photo } = await bothKinds('두 가지 박스');
  await withModel(page, id);
  await page.goto(`/p/${id}/data`);
  await expect(page.locator('.box.proposal')).toHaveCount(1, { timeout: 20_000 });
  await expect(page.getByRole('button', { name: '별도 초안 3개 보기' })).toBeVisible();
  await page.keyboard.press('a');
  await expect(page.locator('.box.proposal')).toHaveCount(0);
  await expect.poll(async () => (await stored(id, photo.id)).photo.boxes.length).toBe(2);
  await page.getByRole('button', { name: /^별도 초안/ }).click();
  const bar = page.getByRole('region', { name: '라벨링 보조' });
  const shown = bar.locator('.draft-list > li');
  await expect(shown).toHaveCount(2);
  const { drafts } = await draftsOf(id, photo.id);
  expect(drafts).toHaveLength(2);
  const before = (await stored(id, photo.id)).photo.boxes;
  await bar.getByRole('button', { name: /^모두 채택/ }).click();
  await expect(bar.getByText('이 사진에는 초안이 없습니다.')).toBeVisible();
  const after = (await stored(id, photo.id)).photo.boxes;
  expect(pixels(after)).toEqual(pixels([...before, ...drafts]));
});

for (const size of SIZES)
  test(`${size.width}x${size.height} › 목록에 보이던 초안을 다른 곳에서 먼저 처리했으면 아무것도 저장하지 않고 이유를 말한다`, async ({
    page,
  }) => {
    await page.setViewportSize(size);
    const { id, photo } = await bothKinds(`먼저 처리한 초안 ${size.width}`);
    await withModel(page, id);
    await page.goto(`/p/${id}/data`);
    await page.getByRole('button', { name: '별도 초안 3개 보기' }).click();
    const bar = page.getByRole('region', { name: '라벨링 보조' });
    await expect(bar.locator('.draft-list > li')).toHaveCount(3);
    const { drafts } = await draftsOf(id, photo.id);
    const { revision, boxes } = (await stored(id, photo.id)).photo;
    await api(`/projects/${id}/label-drafts/decide`, {
      items: [{ photoId: photo.id, revision, accept: [], reject: [drafts[0]!.id] }],
    });
    await bar.getByRole('button', { name: /^모두 채택/ }).click();
    await expect(bar.getByRole('status')).toContainText(
      '저장한 것이 없습니다. 초안 1개는 이미 처리했거나 같은 종류의 박스와 겹쳐 목록에서 뺐습니다. 남은 초안 2개의 번호와 위치를 확인한 뒤 다시 누르십시오.',
    );
    await expect(bar.locator('.draft-list > li')).toHaveCount(2);
    await look(page, 'changed-list');
    expect(pixels((await stored(id, photo.id)).photo.boxes)).toEqual(pixels(boxes));
    await bar.getByRole('button', { name: /^모두 채택/ }).click();
    await expect(bar.getByText('이 사진에는 초안이 없습니다.')).toBeVisible();
    expect(pixels((await stored(id, photo.id)).photo.boxes)).toEqual(
      pixels([...boxes, ...drafts.slice(1)]),
    );
  });

for (const size of SIZES)
  test(`${size.width}x${size.height} › 초안 한꺼번에 확인: 점선 박스의 번호가 목록의 번호와 같다`, async ({
    page,
  }) => {
    const { id, photo } = await bothKinds(`초안 번호 ${size.width}`);
    await page.addInitScript((p) => localStorage.setItem(`mv.drafts.auto.${p}`, 'off'), id);
    await page.setViewportSize(size);
    await page.goto(`/p/${id}/data`);
    await page.getByRole('button', { name: '별도 초안 3개 보기' }).click();
    await page.getByRole('button', { name: '초안 한꺼번에 확인 (1장)' }).click();
    const card = page
      .getByRole('dialog', { name: '초안 한꺼번에 확인' })
      .locator('.draft-card')
      .first();
    await expect(card.locator('.draft-tag')).toHaveText(['1', '2', '3']);
    const names = await card.locator('.draft-card-list label').allInnerTexts();
    expect(names.map((t) => t.trim())).toEqual(['1. 패드', '2. 패드', '3. 패드']);
    // 번호마다 목록에서 그 초안을 끄면 같은 번호의 점선 박스가 흐려지고, 번호표는 그 박스의 왼쪽 위에 있다.
    const { drafts } = await draftsOf(id, photo.id);
    for (const [i, draft] of drafts.entries()) {
      const tag = card.locator('.draft-tag').nth(i);
      await expect(tag).toHaveAttribute('data-draft-id', draft.id);
      await card.locator('.draft-card-list input').nth(i).uncheck();
      await expect(tag).toHaveClass(/\boff\b/);
      await expect(card.locator('.draft-shape').nth(i)).toHaveClass(/\boff\b/);
      await expect(card.locator('.draft-tag.off')).toHaveCount(1);
      const at = await box(tag);
      const shape = await box(card.locator('.draft-shape rect').nth(i));
      expect(Math.abs(at.x - shape.x)).toBeLessThan(6);
      expect(Math.abs(at.y + at.height - shape.y)).toBeLessThan(20);
      await card.locator('.draft-card-list input').nth(i).check();
    }
    await look(page, 'drafts-review');
  });

/** 사진 여러 장에 초안이 있는 프로젝트에서 `초안 한꺼번에 확인`을 연다. 첫 사진에는 저장한 박스가 하나 있다. */
async function openDrawer(page: Page, name: string, count: number) {
  const made = Array.from({ length: count }, (_, i) => ({ name: `pad-${i}.png`, ...padPhoto(i) }));
  const { id, photos } = await project(name, '패드', made);
  const [x, y] = made[0]!.pads[0]!;
  await api(
    `/projects/${id}/photos/${photos[0]!.id}/annotation`,
    {
      revision: photos[0]!.revision,
      reviewed: false,
      boxes: [{ id: 'seed', cls: '패드', x, y, w: SIDE, h: SIDE }],
    },
    'PUT',
  );
  await api(`/projects/${id}/label-drafts/similar`, {
    photoId: photos[0]!.id,
    boxId: 'seed',
    photoIds: photos.map((p) => p.id),
  });
  type Listed = { photoCount: number; draftCount: number; job: { state: string } | null };
  const listed = () => api<Listed>(`/projects/${id}/label-drafts`);
  await expect
    .poll(async () => (await listed()).job?.state !== 'running' && (await listed()).photoCount, {
      timeout: 60_000,
    })
    .toBe(count);
  await page.addInitScript((p) => localStorage.setItem(`mv.drafts.auto.${p}`, 'off'), id);
  await page.goto(`/p/${id}/data`);
  await page.getByRole('button', { name: `초안 한꺼번에 확인 (${count}장)` }).click();
  const drawer = page.getByRole('dialog', { name: '초안 한꺼번에 확인' });
  await expect(drawer.locator('.draft-card')).toHaveCount(count);
  return {
    id,
    drawer,
    drafts: (await listed()).draftCount,
    accept: drawer.getByRole('button', { name: /^선택한 초안 채택/ }),
    saved: async () => (await photosOf(id)).map((p) => p.boxes?.length ?? 0),
  };
}

for (const size of SIZES)
  test(`${size.width}x${size.height} › 초안 한꺼번에 확인: 열 장이 넘으면 화면에 나오지 않은 사진 수를 말하고 먼저 묻는다`, async ({
    page,
  }) => {
    await page.setViewportSize(size);
    const { id, drawer, drafts, accept, saved } = await openDrawer(
      page,
      `많은 초안 ${size.width}`,
      12,
    );
    await expect(accept).toHaveText(`선택한 초안 채택 (초안 ${drafts}개 · 사진 12장)`);
    await expect(accept).not.toHaveClass(/\bprimary\b/);
    // 화면에 그림의 절반 이상이 나온 사진을 직접 센다.
    const inSight = () =>
      drawer.locator('.draft-thumb').evaluateAll(
        (all) =>
          all.filter((e) => {
            const r = e.getBoundingClientRect();
            const seen = Math.min(r.bottom, innerHeight) - Math.max(r.top, 0);
            return e.querySelector('img')?.complete && seen >= r.height / 2;
          }).length,
      );
    await expect.poll(inSight).toBeGreaterThan(1);
    // 그림을 모두 받은 뒤 목록을 끝까지 순식간에 넘겼다 돌아온다. 스쳐 지나간 사진은 나온 사진으로 세지 않는다.
    const glance = await drawer.locator('.draft-thumb').evaluateAll(async (all) => {
      const frame = () => new Promise((r) => requestAnimationFrame(r));
      const last = all.at(-1)!;
      let box = last.parentElement!;
      while (box.scrollHeight <= box.clientHeight || getComputedStyle(box).overflowY === 'visible')
        box = box.parentElement!;
      for (const e of all) {
        const img = e.querySelector('img')!;
        img.loading = 'eager';
        await img.decode();
      }
      await new Promise((r) => setTimeout(r, 500));
      box.scrollTop = box.scrollHeight;
      await frame();
      await frame();
      const r = last.getBoundingClientRect();
      const shown = Math.min(r.bottom, innerHeight) - Math.max(r.top, 0) >= r.height / 2;
      box.scrollTop = 0;
      await frame();
      return shown;
    });
    expect(glance).toBe(true);
    await page.waitForTimeout(500);
    const hidden = 12 - (await inSight());
    expect(hidden).toBeGreaterThan(0);
    await look(page, 'drawer');
    const before = await saved();
    await accept.click();
    const ask = page.getByRole('alertdialog');
    await expect(ask).toContainText(`사진 12장의 초안 ${drafts}개를 채택하시겠습니까?`);
    await expect(ask).toContainText(
      `사진 ${hidden}장은 이 목록에서 아직 화면에 나오지 않았습니다.`,
    );
    await look(page, 'drawer-ask');
    // 묻는 동안 편집기의 채택 키는 듣지 않는다.
    await page.keyboard.press('a');
    await page.keyboard.press('Shift+A');
    await ask.getByRole('button', { name: '목록으로 돌아가기' }).click();
    await expect(ask).toHaveCount(0);
    expect(await saved()).toEqual(before);
    for (const card of await drawer.locator('.draft-card').all()) {
      await card.scrollIntoViewIfNeeded();
      await expect
        .poll(() => card.locator('img').evaluate((e) => (e as HTMLImageElement).complete))
        .toBe(true);
      await page.waitForTimeout(500);
    }
    await accept.click();
    await expect(ask).toContainText('선택한 사진은 모두 이 목록에서 화면에 나왔습니다.');
    await ask.getByRole('button', { name: `초안 ${drafts}개 채택` }).click();
    await expect(drawer.getByRole('status')).toHaveText(
      `초안 ${drafts}개를 채택하고 0개를 제외했습니다. 사진 12장에 저장했습니다.`,
    );
    await look(page, 'drawer-answer');
    const after = await saved();
    expect(after.reduce((a, b) => a + b)).toBe(1 + drafts);
    expect(after.every((n) => n > 0)).toBe(true);
    expect((await photosOf(id)).some((p) => p.reviewed)).toBe(false);
  });

test('초안 한꺼번에 확인: 열 장까지는 묻지 않고 저장한다', async ({ page }) => {
  const { drawer, drafts, accept, saved } = await openDrawer(page, '열 장의 초안', 11);
  await accept.click();
  await expect(page.getByRole('alertdialog')).toContainText('사진 11장의 초안');
  await page.keyboard.press('Escape');
  await expect(page.getByRole('alertdialog')).toHaveCount(0);
  await expect(drawer).toBeVisible();
  const last = drawer.locator('.draft-card').last();
  const left = await last.locator('.draft-card-list input').count();
  await last.locator('.draft-card-head input').uncheck();
  await expect(accept).toHaveText(`선택한 초안 채택 (초안 ${drafts - left}개 · 사진 10장)`);
  await accept.click();
  await expect(drawer.getByRole('status')).toHaveText(
    `초안 ${drafts - left}개를 채택하고 0개를 제외했습니다. 사진 10장에 저장했습니다.`,
  );
  await expect(page.getByRole('alertdialog')).toHaveCount(0);
  expect((await saved()).filter((n) => n > 0)).toHaveLength(10);
  await expect(accept).toHaveText('선택한 초안 채택');
  await expect(accept).toBeDisabled();
});

/** 옆 칸에서 첫 줄보다 아래, 저장된 박스 목록보다 위에 있는 단추와 접힘의 자리 */
const placesBelow = (page: Page) =>
  page.locator('.detside').evaluate((side) => {
    const first = side.querySelector('.proposal-list > li')!.getBoundingClientRect();
    const boxes = side.querySelector('.boxlist')!;
    return [...side.querySelectorAll('button, summary, input')]
      .filter(
        (e) =>
          e.getBoundingClientRect().top >= first.bottom &&
          Boolean(e.compareDocumentPosition(boxes) & Node.DOCUMENT_POSITION_FOLLOWING),
      )
      .map((e) => {
        const r = e.getBoundingClientRect();
        const label = e.querySelector('.proposal-name') ?? e;
        const name = e.getAttribute('aria-label') ?? label.textContent;
        return [name, Math.round(r.x), Math.round(r.y), Math.round(r.width)].join(' | ');
      });
  });

for (const size of SIZES) {
  test.describe(`${size.width}x${size.height}`, () => {
    test.use({ viewport: size });

    test('사전 박스 네 개를 모두 제외하면 확인 단추와 답이 불량 없음으로 저장한다고 말한다', async ({
      page,
    }) => {
      const { id, photos } = await project(`모두 제외 ${size.width}`, '긁힘', [
        { name: 'a.png', buffer: scratchPhoto(1) },
        { name: 'b.png', buffer: scratchPhoto(2) },
      ]);
      const photo = photos[0]!;
      await propose(id, {
        [photo.id]: [0, 1, 2, 3].map((i) => ({
          cls: '긁힘',
          x: 60 + 130 * i,
          y: 70 + 60 * i,
          w: 90,
          h: 60,
          score: 0.031 - i * 0.006,
          certainty: 'ambiguous' as const,
        })),
      });
      await withModel(page, id);
      await page.goto(`/p/${id}/data`);
      await expect(rows(page)).toHaveCount(4, { timeout: 20_000 });
      const confirm = page.getByRole('button', { name: /확인 완료/ });
      for (let left = 4; left > 0; left--) {
        await expect(confirm).toHaveCount(0);
        await page.keyboard.press('r');
        await expect(page.locator('.box.proposal')).toHaveCount(left - 1);
      }
      await expect(rows(page)).toHaveCount(4);
      await expect(rows(page).getByText('제외함')).toHaveCount(4);
      await expect(side(page)).toContainText(
        "이 사진에는 채택한 사전 박스가 없습니다. 불량이 없으면 '불량 없음으로 확인 완료'를 누르고, 불량이 있으면 박스를 그리십시오.",
      );
      await expect(confirm).toHaveText('불량 없음으로 확인 완료 C');
      await expect(confirm).toBeInViewport({ ratio: 1 });
      await look(page, 'refused');
      // 모두 정한 사진을 다시 열어도 확인 단추가 창 안에 있다.
      await page.keyboard.press(']');
      await expect(rows(page)).toHaveCount(0);
      await page.keyboard.press('[');
      await expect(rows(page)).toHaveCount(4);
      await expect(confirm).toBeInViewport({ ratio: 1 });
      await look(page, 'refused-again');
      expect((await stored(id, photo.id)).photo.reviewed).toBe(false);
      await seen(page);
      await confirmNone(page, 1, () => page.keyboard.press('c'));
      // 확인하면 다음 사진이 열린다. 답은 돌아와서도 옆 칸에 있다.
      await expect(page.getByText('2 / 2', { exact: true })).toBeVisible();
      await page.keyboard.press('[');
      await expect(side(page).getByText('불량 없음으로 확인했습니다.')).toBeVisible();
      const after = await stored(id, photo.id);
      expect(after.photo).toMatchObject({ reviewed: true, boxes: [] });
      expect(after.batch.confirmedAt).not.toBeNull();
      // 확인한 뒤에는 이 칸이 더는 불량 없음을 누르라고 하지 않는다.
      await expect(confirm).toHaveCount(0);
      await expect(side(page)).not.toContainText('불량이 없으면');
      await look(page, 'refused-confirmed');
      // 박스를 그리면 다시 확인 전이고, 이번에는 박스 수를 말한다.
      await page.getByRole('button', { name: '+ 박스 추가', exact: true }).click();
      await page.keyboard.press('Enter');
      await expect(confirm).toHaveText('사진 확인 완료 C');
      await seen(page);
      await confirm.click();
      await expect(page.locator('.toast')).toHaveText('1번 사진을 박스 1개로 확인했습니다.');
      await expect(page.getByText('2 / 2', { exact: true })).toBeVisible();
      await page.keyboard.press('[');
      await expect(side(page)).toContainText('확인을 완료했습니다. 저장된 박스는 1개입니다.');
      expect((await stored(id, photo.id)).photo).toMatchObject({ reviewed: true });
      expect((await stored(id, photo.id)).photo.boxes).toHaveLength(1);
    });

    test('하나를 채택해도 아래 단추는 그 자리에 있고, 다음 사진은 맨 위에서 시작한다', async ({
      page,
    }) => {
      const files = ['a', 'b', 'c'].map((n, i) => ({
        name: `${n}.png`,
        buffer: scratchPhoto(i),
      }));
      const { id, photos } = await project(`단추 자리 ${size.width}`, '긁힘', files);
      const two = [0, 1].map((i) => ({
        cls: '긁힘',
        x: 100 + 260 * i,
        y: 120 + 120 * i,
        w: 150,
        h: 110,
        score: 0.81 - i * 0.3,
        certainty: (i ? 'ambiguous' : 'certain') as Proposed['certainty'],
      }));
      const twelve = Array.from({ length: 12 }, (_, i) => ({
        ...two[0]!,
        x: 40 + 60 * i,
        score: 0.8 - i * 0.05,
      }));
      await propose(id, {
        [photos[0]!.id]: two,
        [photos[1]!.id]: two,
        [photos[2]!.id]: twelve,
      });
      await withModel(page, id);
      await page.goto(`/p/${id}/data`);
      await expect(rows(page)).toHaveCount(2, { timeout: 20_000 });
      const first = rows(page).first();
      const buttons = (n: number) =>
        [/^채택/, /^제외/].map((name) => rows(page).nth(n).getByRole('button', { name }));
      for (const b of buttons(0)) await expect(b).toBeInViewport({ ratio: 1 });
      await look(page, 'two');
      const tools = page.locator('.detside .keyhelp-line');
      const toolPosition = () => tools.evaluate((el) => el.getBoundingClientRect().top);
      const top = await toolPosition();
      const before = await placesBelow(page);
      expect(before.some((b) => b.startsWith('채택 · 사전 박스 2'))).toBe(true);
      expect(before.some((b) => b.startsWith('+ 박스 추가'))).toBe(true);
      await buttons(0)[0]!.click();
      await expect(first).toContainText('채택함');
      for (const b of buttons(0)) await expect(b).toBeDisabled();
      await expect(rows(page).nth(1)).toHaveClass(/\bon\b/);
      for (const b of buttons(1)) await expect(b).toBeEnabled();
      expect(await placesBelow(page)).toEqual(before);
      expect(await toolPosition()).toBe(top);
      expect((await stored(id, photos[0]!.id)).photo.boxes).toHaveLength(1);
      await look(page, 'accepted-one');
      // 마지막 하나를 제외해도 목록의 단추는 그 자리에 있다.
      await buttons(1)[1]!.click();
      await expect(rows(page).nth(1)).toContainText('제외함');
      await expect(side(page).getByRole('button', { name: /확인 완료/ })).toHaveText(
        '사진 확인 완료 C',
      );
      expect((await placesBelow(page)).filter((b) => !b.includes('확인 완료'))).toEqual(before);
      await look(page, 'accepted');

      for (const n of [1, 2]) {
        await page.locator('.detside').evaluate((e) => (e.scrollTop = e.scrollHeight));
        await page.keyboard.press(']');
        await expect(page.locator('.box.proposal')).toHaveCount(n === 1 ? 2 : 12);
        await expect(rows(page).first()).toHaveClass(/\bon\b/);
        expect(await page.locator('.detside').evaluate((e) => e.scrollTop)).toBe(0);
        for (const b of buttons(0)) await expect(b).toBeInViewport({ ratio: 1 });
      }
      // 긴 목록에서도 사진에서 고른 사전 박스의 단추가 창 안에 있다.
      for (let i = 1; i < 12; i++) {
        await page.keyboard.press('n');
        await expect(rows(page).nth(i)).toHaveClass(/\bon\b/);
        for (const b of buttons(i)) await expect(b).toBeInViewport({ ratio: 1 });
      }
      await look(page, 'many');
    });

    test('편집 칸을 접으면 C는 불량 없음을 저장하지 않고 이유를 말하며, 박스가 있으면 저장하고 박스 수를 말한다', async ({
      page,
    }) => {
      const { id, photos } = await project(`접은 칸 ${size.width}`, '긁힘', [
        { name: 'a.png', buffer: scratchPhoto(1) },
        { name: 'b.png', buffer: scratchPhoto(2) },
        { name: 'c.png', buffer: scratchPhoto(3) },
      ]);
      const three = [0, 1, 2].map((i) => ({
        cls: '긁힘',
        x: 60 + 200 * i,
        y: 70 + 80 * i,
        w: 120,
        h: 80,
        score: 0.8 - i * 0.1,
        certainty: 'certain' as const,
      }));
      await propose(id, {
        [photos[0]!.id]: three,
        [photos[1]!.id]: three,
        [photos[2]!.id]: [],
      });
      await withModel(page, id);
      await page.goto(`/p/${id}/data`);
      await expect(rows(page)).toHaveCount(3, { timeout: 20_000 });
      await page.getByRole('button', { name: '편집 칸 접기' }).click();
      await expect(side(page)).toHaveCount(0);
      const boxes = page.locator('.box.proposal');
      const toast = page.locator('.toast');
      await expect(boxes.locator('.bl')).toHaveText('사전 박스 1 · 우선');
      for (let left = 2; left >= 0; left--) {
        await page.keyboard.press('r');
        await expect(boxes).toHaveCount(left);
        if (left === 2) {
          await expect(boxes.locator('.bl')).toHaveText('사전 박스 2 · 우선');
          await look(page, 'folded-next');
        }
      }
      await seen(page);
      await page.keyboard.press('c');
      await expect(toast).toHaveText(
        '불량 없음으로 저장하지 않았습니다. 이 사진의 사전 박스를 모두 제외했습니다. 불량이 없으면 편집 칸을 펼쳐 확인하거나 Shift+N을 누르십시오.',
      );
      await look(page, 'folded-none');
      expect((await stored(id, photos[0]!.id)).batch.confirmedAt).toBeNull();
      expect((await stored(id, photos[0]!.id)).photo.reviewed).toBe(false);
      await page.getByRole('button', { name: '편집 칸 펼치기' }).click();
      await expect(side(page).getByRole('button', { name: /확인 완료/ })).toHaveText(
        '불량 없음으로 확인 완료 C',
      );
      await confirmNone(page, 1, () => page.keyboard.press('c'));
      expect((await stored(id, photos[0]!.id)).photo).toMatchObject({ reviewed: true, boxes: [] });

      // 박스를 채택한 사진은 접은 채로도 저장하고, 답은 알림으로 온다.
      await expect(page.getByText('2 / 3', { exact: true })).toBeVisible();
      await page.getByRole('button', { name: '편집 칸 접기' }).click();
      await expect(boxes).toHaveCount(3);
      for (const [n, key] of ['a', 'a', 'r'].entries()) {
        await page.keyboard.press(key);
        await expect(boxes).toHaveCount(2 - n);
      }
      await seen(page);
      await page.keyboard.press('c');
      await expect(toast).toHaveText('2번 사진을 박스 2개로 확인했습니다.');
      await look(page, 'folded-boxes');
      const second = (await stored(id, photos[1]!.id)).photo;
      expect(second.reviewed).toBe(true);
      expect(second.boxes).toHaveLength(2);

      // 사전 박스가 처음부터 없던 사진. Shift+N은 스스로 불량 없음이라고 말하므로 접은 채로도 저장한다.
      await expect(page.getByText('3 / 3', { exact: true })).toBeVisible();
      await expect(async () => {
        await page.keyboard.press('c');
        await expect(toast).toContainText('이 사진에는 저장된 박스가 없습니다.', { timeout: 1000 });
      }).toPass();
      expect((await stored(id, photos[2]!.id)).photo.reviewed).toBe(false);
      await confirmNone(page, 3, () => page.keyboard.press('Shift+N'));
      await expect.poll(async () => (await stored(id, photos[2]!.id)).photo.reviewed).toBe(true);
      // 이미 확인한 사진의 C는 다시 저장하지 않고 상태를 말한다.
      const { revision } = (await stored(id, photos[2]!.id)).photo;
      await expect(toast).toHaveCount(0, { timeout: 10_000 });
      await page.keyboard.press('c');
      await expect(toast).toHaveText('3번 사진을 불량 없음으로 표시했습니다.');
      expect((await stored(id, photos[2]!.id)).photo).toMatchObject({ reviewed: true, revision });
    });

    test('고르지 않은 줄의 제외는 그 사전 박스를 고르기만 하고, 한 번 더 눌러야 저장한다', async ({
      page,
    }) => {
      const { id, photos } = await project(`고른 줄 ${size.width}`, '긁힘', [
        { name: 'a.png', buffer: scratchPhoto(1) },
      ]);
      const photo = photos[0]!;
      await propose(id, {
        [photo.id]: [0, 1, 2, 3].map((i) => ({
          cls: '긁힘',
          x: 60 + 170 * i,
          y: 70 + 90 * i,
          w: 120,
          h: 80,
          score: 0.8 - i * 0.1,
          certainty: 'certain' as const,
        })),
      });
      await withModel(page, id);
      await page.goto(`/p/${id}/data`);
      await expect(rows(page)).toHaveCount(4, { timeout: 20_000 });
      await page.getByRole('button', { name: '선택한 사전 박스만 표시' }).click();
      const drawn = page.locator('.box.proposal');
      await expect(drawn).toHaveCount(1);
      const statuses = async () =>
        (await stored(id, photo.id)).batch.proposals.map((p) => p.status).join(' ');
      const second = rows(page).nth(1);
      const target = (await second.getAttribute('data-proposal-row'))!;
      await expect(drawn).not.toHaveAttribute('data-proposal-id', target);
      const refuse = second.getByRole('button', { name: /^제외/ });
      await second.scrollIntoViewIfNeeded();
      const place = await box(refuse);
      await refuse.click();
      await expect(second).toHaveClass(/\bon\b/);
      await expect(drawn).toHaveCount(1);
      await expect(drawn).toHaveAttribute('data-proposal-id', target);
      await expect(drawn.locator('.bl')).toHaveText('사전 박스 2 · 우선');
      expect(await box(refuse)).toEqual(place);
      await page.waitForTimeout(500);
      expect(await statuses()).toBe('pending pending pending pending');
      await look(page, 'marked-by-press');
      await refuse.click();
      await expect(second).toContainText('제외함');
      expect(await statuses()).toBe('pending rejected pending pending');
      // 다음은 처음이 아니라 정한 줄의 다음 줄이다. 마지막 줄을 정하면 남은 첫 줄로 간다.
      await expect(rows(page).nth(2)).toHaveClass(/\bon\b/);
      await expect(drawn.locator('.bl')).toHaveText('사전 박스 3 · 우선');
      const last = rows(page).nth(3).getByRole('button', { name: /^채택/ });
      await last.click();
      await expect(rows(page).nth(3)).toHaveClass(/\bon\b/);
      expect(await statuses()).toBe('pending rejected pending pending');
      await last.click();
      await expect(rows(page).nth(3)).toContainText('채택함');
      expect(await statuses()).toBe('pending rejected pending accepted');
      await expect(rows(page).first()).toHaveClass(/\bon\b/);
    });

    test('사전 박스와 초안이 함께 있으면 이름과 순서를 말하고, 모두 채택은 강조하지 않는다', async ({
      page,
    }) => {
      const { id, photo } = await bothKinds(`이름과 순서 ${size.width}`);
      await withModel(page, id);
      await page.goto(`/p/${id}/data`);
      await expect(rows(page)).toHaveCount(1, { timeout: 20_000 });
      await expect(side(page)).toContainText(
        '모델이 만든 사전 박스를 먼저 모두 확인한 뒤, 비슷한 곳으로 만든 초안을 열어 확인하십시오.',
      );
      await expect(page.locator('.box.proposal .bl')).toHaveText('사전 박스 1 · 우선');
      await expect(side(page)).toContainText('사전 박스 · 확인 대기 1개 / 전체 1개');
      await expect(page.locator('.detside')).not.toContainText('제안');
      // 초안은 접혀 있다.
      await expect(page.locator('.draft-bar')).toHaveCount(0);
      await expect(page.locator('.draft-layer')).toHaveCount(0);
      await look(page, 'both');
      await page.keyboard.press('r');
      await expect(rows(page).first()).toContainText('제외함');
      await page.getByRole('button', { name: '별도 초안 3개 보기' }).click();
      const bar = page.getByRole('region', { name: '라벨링 보조' });
      const all = bar.getByRole('button', { name: /^모두 채택/ });
      await expect(all).toBeVisible();
      await expect(all).not.toHaveClass(/\bprimary\b/);
      await expect(page.locator('.draft-layer .draft-tag')).toHaveText([
        '초안 1',
        '초안 2',
        '초안 3',
      ]);
      await expect(page.locator('.detside')).not.toContainText('제안');
      await look(page, 'both-drafts');
      const { drafts } = await draftsOf(id, photo.id);
      const before = (await stored(id, photo.id)).photo.boxes;
      await all.click();
      await expect(bar.getByText('이 사진에는 초안이 없습니다.')).toBeVisible();
      expect(pixels((await stored(id, photo.id)).photo.boxes)).toEqual(
        pixels([...before, ...drafts]),
      );
    });
  });
}

for (const size of SIZES)
  test(`${size.width}x${size.height} › 찾은 불량보다 잘못된 박스가 많은 기준은 만들기 단추 옆에서 말한다`, async ({
    page,
  }) => {
    await page.setViewportSize(size);
    const { id, photos } = await project(`약한 모델 ${size.width}`, '긁힘', [
      { name: 'a.png', buffer: scratchPhoto(5) },
    ]);
    await withModel(page, id);
    await page.goto(`/p/${id}/data`);
    await expect(page.getByRole('button', { name: /^사전 박스 만들기 \(/ })).toBeInViewport({
      ratio: 1,
      timeout: 20_000,
    });
    // 검증 사진 40장에서 사진당 평균 3개가 틀렸고, 불량 20개 중 절반을 찾았다.
    const sentence = page.getByText(
      '이 기준으로 검증 사진에서 잘못된 박스가 120개, 위치를 찾은 불량이 10개였습니다.',
    );
    await expect(sentence).toBeInViewport({ ratio: 1 });
    await expect(sentence).toContainText('사진 전체를 보며 불량을 직접 표시하고');
    await look(page, 'weak');
    // 만든 뒤에는 `다시 만들기` 안에 있다.
    await propose(id, { [photos[0]!.id]: [] });
    await page.reload();
    await expect(page.getByText(/사진 1장을 처리했습니다/)).toBeVisible({ timeout: 20_000 });
    await expect(sentence).toBeHidden();
    await page.getByText('다시 만들기', { exact: true }).click();
    await expect(sentence).toBeInViewport({ ratio: 1 });
    await look(page, 'weak-remake');
  });

for (const size of SIZES)
  test(`${size.width}x${size.height} › 목록을 읽은 뒤 다른 사람이 박스를 지운 사진은 불량 없음이라고 말하기 전에는 확인되지 않는다`, async ({
    page,
  }) => {
    await page.setViewportSize(size);
    const { id, photos } = await project(`다른 곳에서 지운 박스 ${size.width}`, '긁힘', [
      { name: 'a.png', buffer: scratchPhoto(3) },
      { name: 'b.png', buffer: scratchPhoto(4) },
    ]);
    const photo = photos[1]!;
    const save = (revision: number, boxes: Box[]) =>
      api(
        `/projects/${id}/photos/${photo.id}/annotation`,
        { revision, reviewed: false, boxes },
        'PUT',
      );
    await save(photo.revision, [{ id: 'mine', cls: '긁힘', x: 600, y: 460, w: 50, h: 30 }]);
    // 모델이 이 사진에서 아무것도 찾지 못했다.
    await propose(id, { [photos[0]!.id]: [], [photo.id]: [] });
    await withModel(page, id);
    await page.goto(`/p/${id}/data`);
    const confirm = side(page).getByRole('button', { name: /확인 완료/ });
    await expect(confirm).toHaveText('불량 없음으로 확인 완료 C', { timeout: 20_000 });
    await save((await stored(id, photo.id)).photo.revision, []);
    await page.keyboard.press(']');
    await expect(confirm).toHaveText('사진 확인 완료 C');
    await expect(page.locator('.boxlist li')).toContainText('긁힘');
    await seen(page);
    await page.keyboard.press('c');
    await expect(page.getByText(/화면의 박스와 저장된 박스가 달라/).first()).toBeVisible();
    await look(page, 'boxes-differ');
    expect((await stored(id, photo.id)).photo.reviewed).toBe(false);
    await expect(confirm).toHaveText('불량 없음으로 확인 완료 C');
    await seen(page);
    await confirmNone(page, 2, () => confirm.click());
    await expect(side(page).getByText('불량 없음으로 확인했습니다.')).toBeVisible();
    expect((await stored(id, photo.id)).photo).toMatchObject({ reviewed: true, boxes: [] });
  });

/** 화면에 그려진 박스의 왼쪽 위 (사진 픽셀) */
async function drawnAt(page: Page) {
  const [s, b] = [
    await box(page.locator('.det-main .stage')),
    await box(page.locator('.det-main .stage button.box:not(.proposal)')),
  ];
  return { x: ((b.x - s.x) * W) / s.width, y: ((b.y - s.y) * H) / s.height };
}
const near = (at: { x: number; y: number }, x: number, y: number) =>
  Math.abs(at.x - x) < 8 && Math.abs(at.y - y) < 8;
const differ = (page: Page) => page.getByText(/화면의 박스와 저장된 박스가 달라/).first();

/** 목록을 읽은 뒤 다른 사람이 2번 사진의 하나뿐인 박스를 바꿨다. 화면에는 앞의 박스가 있다. 박스의 수는 같다. */
async function changedByAnother(
  page: Page,
  name: string,
  now: { cls: string; x: number; y: number },
) {
  await page.setViewportSize({ width: 1366, height: 768 });
  const { id, photos } = await project(name, '긁힘', [
    { name: 'a.png', buffer: scratchPhoto(3) },
    { name: 'b.png', buffer: scratchPhoto(4) },
  ]);
  await api(`/projects/${id}/labels`, { name: '찍힘' });
  const photo = photos[1]!;
  const save = async (at: typeof now) =>
    api(
      `/projects/${id}/photos/${photo.id}/annotation`,
      {
        revision: (await photosOf(id))[1]!.revision,
        reviewed: false,
        boxes: [{ id: 'mine', w: 50, h: 30, ...at }],
      },
      'PUT',
    );
  await save({ cls: '긁힘', x: 600, y: 460 });
  await propose(id, { [photos[0]!.id]: [], [photo.id]: [] });
  await withModel(page, id);
  await page.goto(`/p/${id}/data`);
  const confirm = side(page).getByRole('button', { name: /확인 완료/ });
  await expect(confirm).toHaveText('불량 없음으로 확인 완료 C', { timeout: 20_000 });
  await save(now);
  await page.keyboard.press(']');
  await expect(confirm).toHaveText('사진 확인 완료 C');
  await seen(page);
  await expect(page.locator('.boxlist li')).toContainText('긁힘');
  expect(near(await drawnAt(page), 600, 460)).toBe(true);
  return async () => (await stored(id, photo.id)).photo;
}

// 확인은 사람이 본 것의 기록이므로, 보지 않은 자리나 종류의 박스를 확인하지 않는다.
for (const [change, moved] of [
  ['박스를 옮긴', { cls: '긁힘', x: 200, y: 160 }],
  ['박스의 종류를 바꾼', { cls: '찍힘', x: 600, y: 460 }],
] as const)
  test(`목록을 읽은 뒤 다른 사람이 ${change} 사진은 확인되지 않고 바뀐 박스를 보인다`, async ({
    page,
  }) => {
    const now = await changedByAnother(page, `다른 곳에서 ${change} 사진`, moved);
    await page.keyboard.press('c');
    await expect(differ(page)).toBeVisible();
    await expect(page.locator('.boxlist li')).toContainText(moved.cls);
    await expect.poll(async () => near(await drawnAt(page), moved.x, moved.y)).toBe(true);
    await look(page, `boxes-moved-${moved.cls}`);
    expect((await now()).reviewed).toBe(false);
    // 바뀐 박스를 본 뒤의 확인은 저장한다.
    await seen(page);
    await page.keyboard.press('c');
    await expect.poll(async () => (await now()).reviewed).toBe(true);
    expect((await now()).boxes).toMatchObject([moved]);
  });

test('바뀐 박스를 다시 불러온 직후에 이어 누른 C는 그 박스를 확인하지 않고, 볼 시간이 지난 뒤의 C만 저장한다', async ({
  page,
}) => {
  const moved = { cls: '긁힘', x: 200, y: 160 };
  const now = await changedByAnother(page, '이어 누른 C', moved);
  let sent = 0;
  page.on('request', (r) => {
    if (r.method() === 'POST' && r.url().endsWith('/review')) sent++;
  });
  // 거절하는 알림이 나온 순간부터 0.25초 동안 C를 이어 누른다. 시험의 왕복 시간에 기대지 않으려고 화면 안에서 누른다.
  await page.evaluate(() => {
    const press = (type: string) =>
      window.dispatchEvent(
        new KeyboardEvent(type, { key: 'c', code: 'KeyC', bubbles: true, cancelable: true }),
      );
    let from = 0;
    const step = () => {
      const t = performance.now();
      if (!from && document.querySelector('.toast')?.textContent?.includes('저장된 박스가 달라'))
        from = t;
      if (from && t - from > 250) {
        document.body.dataset.pressed = 'done';
        return;
      }
      if (from) {
        press('keydown');
        press('keyup');
      }
      requestAnimationFrame(step);
    };
    step();
  });
  await page.keyboard.press('c');
  await expect(page.locator('body[data-pressed=done]')).toBeAttached();
  await page.waitForTimeout(1000);
  expect(sent).toBe(0);
  expect((await now()).reviewed).toBe(false);
  await expect(
    page.getByText('박스가 방금 바뀌어 이 누름은 세지 않았습니다. 박스를 본 뒤 다시 누르십시오.'),
  ).toBeVisible();
  expect(near(await drawnAt(page), moved.x, moved.y)).toBe(true);
  await page.keyboard.press('c');
  await expect.poll(async () => (await now()).reviewed).toBe(true);
  expect((await now()).boxes).toMatchObject([moved]);
  expect(sent).toBe(1);
});

test('내 저장의 답이 다른 사람의 저장보다 늦게 와 지난 박스가 보이는 사진은 확인되지 않고 바뀐 박스를 보인다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const { id, photos } = await project('늦게 온 저장의 답', '긁힘', [
    { name: 'a.png', buffer: scratchPhoto(5) },
    { name: 'b.png', buffer: scratchPhoto(6) },
  ]);
  const photo = photos[0]!;
  const url = `/projects/${id}/photos/${photo.id}/annotation`;
  await api(
    url,
    {
      revision: photo.revision,
      reviewed: false,
      boxes: [{ id: 'mine', cls: '긁힘', x: 300, y: 200, w: 160, h: 120 }],
    },
    'PUT',
  );
  await propose(id, { [photo.id]: [], [photos[1]!.id]: [] });
  await withModel(page, id);
  let release = () => {};
  const held = new Promise<void>((resolve) => (release = resolve));
  let answered = false;
  await page.route(`**${url}`, async (route) => {
    const response = await route.fetch();
    answered = true;
    await held;
    await route.fulfill({ response });
  });
  await page.goto(`/p/${id}/data`);
  await expect(side(page).getByRole('button', { name: /확인 완료/ })).toBeVisible({
    timeout: 20_000,
  });
  await seen(page);
  try {
    const s = await box(page.locator('.det-main .stage'));
    // 저장된 박스를 끌어 옮긴다.
    await page.mouse.move(s.x + s.width * 0.45, s.y + s.height * 0.4);
    await page.mouse.down();
    await page.mouse.move(s.x + s.width * 0.6, s.y + s.height * 0.6, { steps: 4 });
    await page.mouse.up();
    await expect.poll(() => answered).toBe(true);
    const mine = (await stored(id, photo.id)).photo;
    expect(mine.boxes).toHaveLength(1);
    await api(
      url,
      {
        revision: mine.revision,
        reviewed: false,
        boxes: [{ ...mine.boxes[0]!, x: 80, y: 90 }],
      },
      'PUT',
    );
    // 그 사이 사진 목록을 다시 읽는다 (연결이 끊겼다 이어진 때와 같다).
    const list = page.waitForResponse(
      (r) =>
        r.request().method() === 'GET' && new RegExp(`/projects/${id}/photos(\\?|$)`).test(r.url()),
    );
    await page.evaluate(() => {
      window.dispatchEvent(new Event('offline'));
      window.dispatchEvent(new Event('online'));
    });
    await (await list).finished();
    await page.waitForTimeout(300);
    const again = page.waitForResponse((r) => r.url().endsWith(`${photo.id}/prelabel`));
    release();
    await (await again).finished();
  } finally {
    release();
  }
  await seen(page);
  // 화면에는 내가 옮긴 자리의 박스가 있다: 서버에는 더 새로운 것이 있다.
  expect(near(await drawnAt(page), 420, 320)).toBe(true);
  await page.keyboard.press('c');
  await expect(differ(page)).toBeVisible();
  await expect.poll(async () => near(await drawnAt(page), 80, 90)).toBe(true);
  expect((await stored(id, photo.id)).photo.reviewed).toBe(false);
});

for (const size of SIZES)
  test(`${size.width}x${size.height} › 편집 칸을 접은 채 끈 박스를 받지 않으면 이유를 알림으로 말한다: 사전 박스를 수정하는 중, 사전 박스를 불러오지 못한 때`, async ({
    page,
  }) => {
    await page.setViewportSize(size);
    const { id, photos } = await project(`접은 칸의 끌기 ${size.width}`, '긁힘', [
      { name: 'a.png', buffer: scratchPhoto(1) },
      { name: 'b.png', buffer: scratchPhoto(2) },
    ]);
    const one = { cls: '긁힘', x: 60, y: 70, w: 120, h: 80, score: 0.8 };
    await propose(id, {
      [photos[0]!.id]: [{ ...one, certainty: 'certain' }],
      [photos[1]!.id]: [],
    });
    await withModel(page, id);
    let failing = true;
    await page.route(`**/photos/${photos[1]!.id}/prelabel`, (route) =>
      failing ? route.fulfill({ status: 500, json: { message: '' } }) : route.fallback(),
    );
    const drag = async () => {
      const s = await box(page.locator('.det-main .stage'));
      await page.mouse.move(s.x + s.width * 0.5, s.y + s.height * 0.4);
      await page.mouse.down();
      await page.mouse.move(s.x + s.width * 0.6, s.y + s.height * 0.5, { steps: 4 });
      await page.mouse.up();
    };
    const boxes = page.locator('.det-main .stage button.box:not(.proposal)');
    const editing = page.locator('.toast', { hasText: '사전 박스를 수정하는 중에는' });
    const failed = page.locator('.toast', { hasText: '사전 박스를 불러오지 못해' });
    await page.goto(`/p/${id}/data`);
    await expect(rows(page)).toHaveCount(1, { timeout: 20_000 });
    await seen(page);
    // 펼친 칸에는 이유가 있으므로 알림이 따로 없다.
    await page.keyboard.press('e');
    await expect(page.locator('.box.proposal.editing')).toBeVisible();
    await drag();
    await expect(side(page).getByText(/사전 박스를 수정 중입니다/)).toBeVisible();
    await page.waitForTimeout(300);
    await expect(editing).toHaveCount(0);
    await look(page, 'open-editing');
    await page.getByRole('button', { name: '편집 칸 접기' }).click();
    await expect(page.locator('.box.proposal.editing')).toBeVisible();
    await drag();
    await expect(editing).toHaveText(
      '사전 박스를 수정하는 중에는 다른 박스를 그리거나 옮길 수 없습니다. Enter로 채택하거나 Esc로 취소한 뒤 하십시오.',
    );
    await look(page, 'folded-editing');
    await expect(boxes).toHaveCount(0);
    await page.keyboard.press('Escape');
    await expect(page.locator('.box.proposal.editing')).toHaveCount(0);
    await page.keyboard.press(']');
    await seen(page);
    await drag();
    await expect(failed).toHaveText(
      '사전 박스를 불러오지 못해 박스를 그리거나 옮길 수 없습니다. 편집 칸을 펼쳐 다시 불러오십시오.',
    );
    await look(page, 'folded-failed');
    await expect(boxes).toHaveCount(0);
    // 알림이 말한 대로 하면 그릴 수 있다.
    failing = false;
    await page.getByRole('button', { name: '편집 칸 펼치기' }).click();
    await look(page, 'open-failed');
    await page.getByRole('button', { name: '사전 박스 다시 불러오기' }).click();
    await expect(side(page).getByRole('button', { name: /확인 완료/ })).toBeVisible();
    await drag();
    await expect(boxes).toHaveCount(1);
    await expect.poll(async () => (await stored(id, photos[1]!.id)).photo.boxes.length).toBe(1);
    expect((await stored(id, photos[0]!.id)).photo.boxes).toEqual([]);
  });

/**
 * 버린 변경의 문장은 옆 칸의 아래쪽에 붙어 있다. 그 뒤에 확인 단추가 가려 있으면, 문장의 확인을 이어서 두 번 누를 때 둘째
 * 누름이 보지 않은 사진을 불량 없음으로 확인한다.
 */
for (const count of [2, 4])
  test(`1366x768 › 사전 박스 ${count}개를 제외한 사진에서 버린 변경의 확인을 두 번 눌러도 사진은 확인되지 않는다`, async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1366, height: 768 });
    const { id, photos } = await project(`문장 아래의 단추 ${count}`, '긁힘', [
      { name: 'a.png', buffer: scratchPhoto(1) },
      { name: 'b.png', buffer: scratchPhoto(2) },
    ]);
    const photo = photos[0]!;
    await propose(id, {
      [photo.id]: Array.from({ length: count }, (_, i) => ({
        cls: '긁힘',
        x: 60 + 130 * i,
        y: 70 + 60 * i,
        w: 90,
        h: 60,
        score: 0.031 - i * 0.006,
        certainty: 'ambiguous' as const,
      })),
    });
    await withModel(page, id);
    await page.goto(`/p/${id}/data`);
    await expect(rows(page)).toHaveCount(count, { timeout: 20_000 });
    for (let left = count; left > 0; left--) {
      await page.keyboard.press('r');
      await expect(page.locator('.box.proposal')).toHaveCount(left - 1);
    }
    const { revision } = (await stored(id, photo.id)).photo;
    await page.evaluate(
      ([key, value]) => localStorage.setItem(key!, value!),
      [
        `mv-box-keep:${id}/${photo.id}`,
        JSON.stringify({ boxes: [], stored: [], reviewed: false, revision, lost: true }),
      ],
    );
    await page.reload();
    const line = page.locator('.stored-dropped');
    const confirm = side(page).getByRole('button', { name: /확인 완료/ });
    await expect(line).toBeVisible();
    await expect(confirm).toHaveText('불량 없음으로 확인 완료 C');
    await expect(line).toBeInViewport({ ratio: 1 });
    // 단추와, 무엇으로 저장되는지 말하는 문장이 모두 문장의 위에 있다.
    const above = async (target: Locator) => {
      const [t, l, d] = [await box(target), await box(line), await box(page.locator('.detside'))];
      expect(t.y).toBeGreaterThanOrEqual(d.y);
      expect(t.y + t.height).toBeLessThanOrEqual(l.y);
    };
    await seen(page);
    await above(confirm);
    await above(side(page).getByText('이 사진에는 채택한 사전 박스가 없습니다.'));
    await look(page, `dropped-over-${count}`);
    const sent: string[] = [];
    page.on('request', (r) => {
      if (r.method() !== 'GET' && r.url().includes(photo.id)) sent.push(r.url());
    });
    const ok = await box(line.getByRole('button', { name: '확인', exact: true }));
    const at = [ok.x + ok.width / 2, ok.y + ok.height / 2] as const;
    await page.mouse.click(...at);
    await page.waitForTimeout(150);
    await page.mouse.click(...at);
    await expect(line).toHaveCount(0);
    await page.waitForTimeout(1000);
    expect(sent).toEqual([]);
    await expect(page.locator('.reduced-photo')).toHaveCount(0);
    expect((await stored(id, photo.id)).photo.reviewed).toBe(false);
    // C는 한 번 누를 때 한 번만 저장한다.
    await confirmNone(page, 1, () => page.keyboard.press('c'));
    await expect(page.getByText('2 / 2', { exact: true })).toBeVisible();
    expect(sent).toHaveLength(1);
    expect((await stored(id, photo.id)).photo).toMatchObject({ reviewed: true, boxes: [] });
  });

test('줄여 본 사진에서는 옆 칸의 단추도 한 번 더 눌러야 불량 없음으로 저장하고, 그리는 중에는 저장하지 않는다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const { id, photos } = await project('줄여 본 사진의 단추', '긁힘', [
    { name: 'a.png', buffer: scratchPhoto(1) },
  ]);
  const photo = photos[0]!;
  await propose(id, { [photo.id]: [] });
  await withModel(page, id);
  await page.goto(`/p/${id}/data`);
  const confirm = side(page).getByRole('button', { name: /확인 완료/ });
  await expect(confirm).toHaveText('불량 없음으로 확인 완료 C', { timeout: 20_000 });
  await seen(page);
  const reviewed = async () => (await stored(id, photo.id)).photo.reviewed;
  // 그리는 중
  const stage = await box(page.locator('.det-main .stage'));
  await page.mouse.move(stage.x + stage.width * 0.2, stage.y + stage.height * 0.2);
  await page.mouse.down();
  await page.mouse.move(stage.x + stage.width * 0.4, stage.y + stage.height * 0.4, { steps: 4 });
  await page.keyboard.press('c');
  await expect(page.locator('.toast')).toContainText('그리');
  await expect(page.locator('.reduced-photo')).toHaveCount(0);
  await page.mouse.move(stage.x + stage.width * 0.2, stage.y + stage.height * 0.2);
  await page.mouse.up();
  // 두 번 클릭은 한 번 누른 것이다.
  await confirm.dblclick();
  await expect(page.locator('.reduced-photo')).toBeVisible();
  await page.waitForTimeout(1100);
  expect(await reviewed()).toBe(false);
  await confirm.click();
  await expect(side(page).getByText('불량 없음으로 확인했습니다.')).toBeVisible();
  expect(await reviewed()).toBe(true);
});

test('1366x768 › 사전 박스의 결정을 저장하는 동안 끈 박스는 받지 않았다고 말하고, 그 문장이 확인 단추를 가리지 않는다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const { id, photos } = await project('결정을 저장하는 동안', '긁힘', [
    { name: 'a.png', buffer: scratchPhoto(1) },
  ]);
  const photo = photos[0]!;
  await propose(id, {
    [photo.id]: Array.from({ length: 4 }, (_, i) => ({
      cls: '긁힘',
      x: 60 + 130 * i,
      y: 70 + 60 * i,
      w: 90,
      h: 60,
      score: 0.031 - i * 0.006,
      certainty: 'ambiguous' as const,
    })),
  });
  await withModel(page, id);
  let release = () => {};
  const held = new Promise<void>((resolve) => (release = resolve));
  let decided = 0;
  await page.route('**/prelabel/*/review', async (route) => {
    if (route.request().postDataJSON().action === 'reject' && ++decided === 4) await held;
    await route.continue();
  });
  await page.goto(`/p/${id}/data`);
  await expect(rows(page)).toHaveCount(4, { timeout: 20_000 });
  const stage = page.locator('.det-main .stage');
  const line = page.locator('.stored-dropped');
  try {
    for (let left = 4; left > 1; left--) {
      await page.keyboard.press('r');
      await expect(page.locator('.box.proposal')).toHaveCount(left - 1);
    }
    await seen(page);
    await page.keyboard.press('r');
    await expect.poll(() => decided).toBe(4);
    await expect(stage).toHaveCSS('cursor', 'not-allowed');
    const s = await box(stage);
    await page.mouse.move(s.x + s.width * 0.1, s.y + s.height * 0.6);
    await page.mouse.down();
    await page.mouse.move(s.x + s.width * 0.3, s.y + s.height * 0.8, { steps: 4 });
    await page.mouse.up();
    await expect(line).toContainText(
      '1번 사진에서 앞 작업을 저장하는 동안 그리거나 옮긴 박스는 반영하지 않았습니다.',
    );
  } finally {
    release();
  }
  const confirm = side(page).getByRole('button', { name: /확인 완료/ });
  await expect(confirm).toHaveText('불량 없음으로 확인 완료 C');
  await expect(line).toBeInViewport({ ratio: 1 });
  await expect(async () => {
    const [c, l] = [await box(confirm), await box(line)];
    expect(c.y + c.height).toBeLessThanOrEqual(l.y);
  }).toPass({ timeout: 5000 });
  await look(page, 'early-over-4');
  expect((await stored(id, photo.id)).photo).toMatchObject({ reviewed: false, boxes: [] });
});
