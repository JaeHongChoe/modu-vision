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
  batch: { confirmedAt: string | null; proposals: { status: string }[] };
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

test('목록에 보이던 초안을 다른 곳에서 먼저 처리했으면 아무것도 저장하지 않고 이유를 말한다', async ({
  page,
}) => {
  const { id, photo } = await bothKinds('먼저 처리한 초안');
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
  expect(pixels((await stored(id, photo.id)).photo.boxes)).toEqual(pixels(boxes));
  await bar.getByRole('button', { name: /^모두 채택/ }).click();
  await expect(bar.getByText('이 사진에는 초안이 없습니다.')).toBeVisible();
  expect(pixels((await stored(id, photo.id)).photo.boxes)).toEqual(
    pixels([...boxes, ...drafts.slice(1)]),
  );
});

test('초안 한꺼번에 확인: 점선 박스의 번호가 목록의 번호와 같다', async ({ page }) => {
  const { id, photo } = await bothKinds('초안 번호');
  await page.addInitScript((p) => localStorage.setItem(`mv.drafts.auto.${p}`, 'off'), id);
  await page.setViewportSize(SIZES[0]!);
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
      expect((await stored(id, photo.id)).photo.reviewed).toBe(false);
      await page.keyboard.press('c');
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
      await expect(confirm).toHaveText('사진 확인 완료 C');
      await confirm.click();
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
      const before = await placesBelow(page);
      expect(before.some((b) => b.startsWith('채택 · 사전 박스 2'))).toBe(true);
      expect(before.some((b) => b.startsWith('+ 박스 추가'))).toBe(true);
      await buttons(0)[0]!.click();
      await expect(first).toContainText('채택함');
      for (const b of buttons(0)) await expect(b).toBeDisabled();
      await expect(rows(page).nth(1)).toHaveClass(/\bon\b/);
      for (const b of buttons(1)) await expect(b).toBeEnabled();
      expect(await placesBelow(page)).toEqual(before);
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
    const { id } = await project(`약한 모델 ${size.width}`, '긁힘', [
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
  });

test('목록을 읽은 뒤 다른 사람이 박스를 지운 사진은 불량 없음이라고 말하기 전에는 확인되지 않는다', async ({
  page,
}) => {
  const { id, photos } = await project('다른 곳에서 지운 박스', '긁힘', [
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
  await page.keyboard.press('c');
  await expect(page.getByText(/화면의 박스와 저장된 박스가 달라/).first()).toBeVisible();
  expect((await stored(id, photo.id)).photo.reviewed).toBe(false);
  await expect(confirm).toHaveText('불량 없음으로 확인 완료 C');
  await confirm.click();
  await expect(side(page).getByText('불량 없음으로 확인했습니다.')).toBeVisible();
  expect((await stored(id, photo.id)).photo).toMatchObject({ reviewed: true, boxes: [] });
});
