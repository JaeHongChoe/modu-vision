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
