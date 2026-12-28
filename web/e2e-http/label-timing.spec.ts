import { expect, test, type Locator, type Page } from '@playwright/test';
import { api, upload } from './site-helpers';
import { H, SIDE, W, blobPhoto, iou, padPhoto, photosOf, type Ellipse } from './label-photos';

/**
 * 라벨링 시간 측정 (실제 서버). 사진 30장을 방법마다 새 프로젝트에서 끝까지 라벨링하고 확인한다.
 *   MV_LABEL_TIMING=pads-hand,pads-assist,seg-hand,seg-assist   (기준 커밋에도 있는 방법)
 *   MV_LABEL_TIMING=pads-similar,pads-examples,seg-convert       (이 작업에서 더한 방법)
 * 사람의 손 대신 스크립트가 누르므로, 사람이 하는 동작 수(끌기·누르기·키)와 기계를 기다린 시간을 따로 센다.
 * 사람이 걸릴 시간은 KLM 상수(끌기 2.4초, 누르기 1.3초, 키 0.28초, 판단 1.35초)로 어림한다.
 * 정답과 맞춰 본 품질(패드: 박스 IoU ≥ 0.7, 영역: 마스크 IoU)도 함께 적는다.
 */
const METHODS = (process.env.MV_LABEL_TIMING ?? '').split(',').filter(Boolean);
const N = Number(process.env.MV_LABEL_TIMING_PHOTOS ?? 30);
test.skip(!METHODS.length, '측정은 MV_LABEL_TIMING=<방법,...>일 때만 돈다');

class Tally {
  drags = 0;
  clicks = 0;
  keys = 0;
  decisions = 0;
  retries = 0;
  started = performance.now();
  report(method: string, quality: string) {
    const ms = performance.now() - this.started;
    const klm = this.drags * 2.4 + this.clicks * 1.3 + this.keys * 0.28 + this.decisions * 1.35;
    console.log(
      `LABEL-TIMING ${method} photos=${N} wall=${(ms / 1000).toFixed(1)}s drags=${this.drags} clicks=${this.clicks} keys=${this.keys} decisions=${this.decisions} redraws=${this.retries} klm=${klm.toFixed(0)}s ${quality}`,
    );
  }
}

const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

async function open(page: Page, t: Tally, file: string) {
  await page
    .getByRole('list', { name: '사진 목록' })
    .getByRole('button', { name: new RegExp('^' + esc(file)) })
    .click();
  t.clicks++;
  await appeared(page, file);
}

/**
 * 고른 사진이 화면에 나올 때까지 기다린다. 편집기는 사진을 불러오는 동안 끌기와 누르기를 받지 않는다. 스크립트는 사진이
 * 나오기 전에 끌 수 있어 그 박스가 생기지 않았다(R132). 사람처럼 '사진을 불러오는 중…'이 사라진 뒤에 그린다.
 */
async function appeared(page: Page, file: string) {
  const main = page.locator('.det-main');
  await expect(main.locator('img.zs-photo').first()).toHaveAttribute('alt', file);
  await expect(main.getByText('사진을 불러오는 중…')).toHaveCount(0, { timeout: 30_000 });
  await expect(main.locator('[aria-busy="true"]')).toHaveCount(0, { timeout: 30_000 });
}

/** 원본 픽셀 사각형을 사진 위에서 끈다 */
async function drag(page: Page, t: Tally, stage: Locator, r: readonly number[], pad = 0) {
  await stage.evaluate((el) => el.scrollIntoView({ block: 'center' }));
  const a = (await stage.boundingBox())!;
  const sx = a.width / W;
  const sy = a.height / H;
  await page.mouse.move(a.x + (r[0]! - pad) * sx, a.y + (r[1]! - pad) * sy);
  await page.mouse.down();
  await page.mouse.move(a.x + (r[0]! + r[2]! + pad) * sx, a.y + (r[1]! + r[3]! + pad) * sy, {
    steps: 4,
  });
  await page.mouse.up();
  t.drags++;
}

async function reviewed(projectId: string, photoId: string) {
  return (await photosOf(projectId)).find((p) => p.id === photoId)?.reviewed ?? false;
}

async function project(task: 'detection' | 'segmentation', name: string, label: string) {
  const { id } = await api<{ id: string }>('/projects', { task, name });
  await api(`/projects/${id}/labels`, { name: label });
  return id;
}

/* ---------------- 패드 (검출, 사진마다 같은 패드 4개) ---------------- */

async function padsProject(page: Page, method: string, auto: boolean) {
  const id = await project('detection', '시간 ' + method, '패드');
  const files = Array.from({ length: N }, (_, i) => ({
    name: `pad-${String(i).padStart(2, '0')}.png`,
    ...padPhoto(i),
  }));
  await upload(id, files);
  const ids = (await photosOf(id)).map((p) => p.id);
  await page.addInitScript(
    ([p, on]) => localStorage.setItem(`mv.drafts.auto.${p}`, on ? 'on' : 'off'),
    [id, auto] as const,
  );
  await page.goto(`/p/${id}/data`);
  await expect(page.locator('.det-main .stage')).toBeVisible({ timeout: 30_000 });
  return { id, files, ids, stage: page.locator('.det-main .stage') };
}

async function padsQuality(id: string, files: { pads: readonly (readonly [number, number])[] }[]) {
  const photos = await photosOf(id);
  let found = 0;
  let extra = 0;
  for (const [i, p] of photos.entries()) {
    const truth = files[i]!.pads.map(([x, y]) => [x, y, SIDE, SIDE]);
    const boxes = (p.boxes ?? []).map((b) => [b.x, b.y, b.w, b.h]);
    found += truth.filter((t) => boxes.some((b) => iou(b, t) >= 0.7)).length;
    extra += boxes.filter((b) => !truth.some((t) => iou(b, t) >= 0.5)).length;
  }
  return `pads=${found}/${N * 4} extra=${extra} confirmed=${photos.filter((p) => p.reviewed).length}/${N}`;
}

/** 이 사진에서 아직 박스가 없는 패드를 손으로 그린다 */
async function drawMissing(
  page: Page,
  t: Tally,
  stage: Locator,
  id: string,
  i: number,
  pads: readonly (readonly [number, number])[],
) {
  const photo = (await photosOf(id))[i]!;
  const boxes = (photo.boxes ?? []).map((b) => [b.x, b.y, b.w, b.h]);
  for (const [x, y] of pads)
    if (!boxes.some((b) => iou(b, [x, y, SIDE, SIDE]) >= 0.5)) {
      t.decisions++;
      await drag(page, t, stage, [x, y, SIDE, SIDE]);
      await expect(page.locator('.save-line')).toContainText('저장됨');
    }
}

async function confirmDetection(page: Page, t: Tally, id: string, photoId: string) {
  if (await reviewed(id, photoId)) return;
  await page.waitForTimeout(500); // 사진이 나온 뒤 0.4초가 지나 시작한 누름만 센다
  await page.keyboard.press('c');
  t.keys++;
  await expect.poll(() => reviewed(id, photoId), { intervals: [50] }).toBe(true);
}

async function padsHand(page: Page) {
  const { id, files, ids, stage } = await padsProject(page, 'pads-hand', false);
  const t = new Tally();
  for (const [i, f] of files.entries()) {
    await open(page, t, f.name);
    for (const [x, y] of f.pads) {
      t.decisions++;
      await drag(page, t, stage, [x, y, SIDE, SIDE]);
      await expect(page.locator('.save-line')).toContainText('저장됨');
    }
    await confirmDetection(page, t, id, ids[i]!);
  }
  t.report('pads-hand', await padsQuality(id, files));
}

async function padsAssist(page: Page) {
  const { id, files, ids } = await padsProject(page, 'pads-assist', false);
  const t = new Tally();
  const toggle = page.getByRole('button', { name: '보조 도구' });
  const accept = page.getByRole('button', { name: '채택 A', exact: true });
  for (const [i, f] of files.entries()) {
    await open(page, t, f.name);
    await toggle.click();
    t.clicks++;
    const proposals = page.getByRole('group', { name: '불량 제안 영역' });
    await expect(page.getByRole('status').filter({ hasText: '첫 제안은' })).toBeVisible();
    for (const [k, [x, y]] of f.pads.entries()) {
      t.decisions++;
      // 앞 박스를 저장하는 동안 그린 박스는 받지 않는다 (기준 커밋과 같다). 사람처럼 다시 그리고, 다시 그린 것도 센다.
      for (let attempt = 0; ; attempt++) {
        await drag(page, t, proposals, [x, y, SIDE, SIDE], 2);
        const ok = await expect(accept)
          .toBeEnabled({ timeout: attempt < 3 ? 5_000 : 60_000 })
          .then(() => true)
          .catch(() => false);
        if (ok) break;
        if (attempt >= 3) throw new Error('보조 도구가 제안을 만들지 않았습니다');
        t.retries++;
      }
      await accept.click();
      t.clicks++;
      await expect(accept).toBeDisabled();
      // 채택한 박스가 저장되는 동안 보조 도구는 잠시 입력을 받지 않는다 (사람도 저장을 본 뒤 다음을 그린다)
      await expect
        .poll(async () => (await photosOf(id))[i]!.boxes?.length ?? 0, { intervals: [50] })
        .toBe(k + 1);
    }
    await toggle.click();
    t.clicks++;
    await confirmDetection(page, t, id, ids[i]!);
  }
  t.report('pads-assist', await padsQuality(id, files));
}

async function padsSimilar(page: Page) {
  const { id, files, ids, stage } = await padsProject(page, 'pads-similar', false);
  const bar = page.getByRole('region', { name: '라벨링 보조' });
  const t = new Tally();
  let scoped = false;
  for (let anchor = 0; anchor < N; anchor += 11) {
    const f = files[anchor]!;
    await open(page, t, f.name);
    const [x, y] = f.pads[0]!;
    t.decisions++;
    await drag(page, t, stage, [x, y, SIDE, SIDE]);
    await expect(page.locator('.save-line')).toContainText('저장됨');
    await stage.locator('button.box:not(.proposal)').first().click();
    t.clicks++;
    if (!scoped) {
      await bar.locator('summary', { hasText: '찾을 범위' }).click();
      await bar.getByRole('radio', { name: '이 사진과 다음 10장' }).check();
      await bar.locator('summary', { hasText: '찾을 범위' }).click();
      t.clicks += 3;
      scoped = true;
    }
    await page.keyboard.press('f');
    t.keys++;
    await expect(bar.getByText(/사진 \d+장에서 초안 \d+개를 만들었습니다./)).toBeVisible({
      timeout: 120_000,
    });
    // 한꺼번에 확인: 틀린 초안만 선택을 풀고 채택한다
    await bar.getByRole('button', { name: /초안 한꺼번에 확인/ }).click();
    t.clicks++;
    const drawer = page.getByRole('dialog', { name: '초안 한꺼번에 확인' });
    await expect(drawer.locator('.draft-card').first()).toBeVisible();
    const listing = await api<{
      photos: { photoId: string; drafts: { x: number; y: number; w: number; h: number }[] }[];
    }>(`/projects/${id}/label-drafts?limit=100`);
    for (const view of listing.photos) {
      const i = ids.indexOf(view.photoId);
      const card = drawer.locator('.draft-card').filter({ hasText: files[i]!.name });
      for (const [k, d] of view.drafts.entries()) {
        t.decisions++;
        const right = files[i]!.pads.some(
          ([px, py]) => iou([d.x, d.y, d.w, d.h], [px, py, SIDE, SIDE]) >= 0.5,
        );
        if (!right) {
          await card.locator('.draft-card-list input[type=checkbox]').nth(k).uncheck();
          t.clicks++;
        }
      }
    }
    await drawer.getByRole('button', { name: '선택한 초안 채택' }).click();
    t.clicks++;
    await expect(drawer.getByText(/초안 \d+개를 채택하고/)).toBeVisible({ timeout: 30_000 });
    await page.keyboard.press('Escape');
    t.keys++;
    // 사진마다 열어 빠진 패드를 그리고 확인한다
    for (let i = anchor; i < Math.min(N, anchor + 11); i++) {
      if (i !== anchor) await open(page, t, files[i]!.name);
      await drawMissing(page, t, stage, id, i, files[i]!.pads);
      await confirmDetection(page, t, id, ids[i]!);
    }
  }
  t.report('pads-similar', await padsQuality(id, files));
}

async function padsExamples(page: Page) {
  const { id, files, ids, stage } = await padsProject(page, 'pads-examples', true);
  const bar = page.getByRole('region', { name: '라벨링 보조' });
  const t = new Tally();
  let drafted = 0;
  for (const [i, f] of files.entries()) {
    await open(page, t, f.name);
    if (i >= 3) {
      // 확인한 사진으로 만든 초안을 기다린다 (자동). 시험에서 꺼지면 손으로 그린다.
      const ready = await Promise.race([
        bar
          .locator('.draft-count', { hasText: /초안 [1-9]/ })
          .waitFor({ timeout: 180_000 })
          .then(() => 'drafts'),
        bar
          .getByText(/자동 초안을 켜지 않았습니다/)
          .waitFor({ timeout: 180_000 })
          .then(() => 'off'),
      ]).catch(() => 'none');
      if (ready === 'drafts') {
        drafted++;
        const view = await api<{
          drafts: { id: string; x: number; y: number; w: number; h: number }[];
        }>(`/projects/${id}/photos/${ids[i]}/label-drafts`);
        const chips = bar.getByRole('list', { name: /이 사진의 초안/ }).getByRole('listitem');
        const wrong = view.drafts
          .map((d, k) => ({
            k,
            right: f.pads.some(
              ([px, py]) => iou([d.x, d.y, d.w, d.h], [px, py, SIDE, SIDE]) >= 0.5,
            ),
          }))
          .filter((d) => !d.right)
          .map((d) => d.k)
          .reverse();
        t.decisions += view.drafts.length;
        for (const k of wrong) {
          await chips.nth(k).getByRole('button', { name: '제외' }).click();
          t.clicks++;
          await expect(chips).toHaveCount(view.drafts.length - wrong.indexOf(k) - 1);
        }
        if (view.drafts.length > wrong.length) {
          await page.keyboard.press('Shift+A');
          t.keys++;
          await expect(bar.getByText('이 사진에는 초안이 없습니다.')).toBeVisible({
            timeout: 30_000,
          });
        }
      }
    }
    await drawMissing(page, t, stage, id, i, f.pads);
    await confirmDetection(page, t, id, ids[i]!);
  }
  t.report('pads-examples', `${await padsQuality(id, files)} draftedPhotos=${drafted}`);
}

/* ---------------- 영역 (분할, 사진마다 타원 하나) ---------------- */

async function segProject(page: Page, method: string) {
  const id = await project('segmentation', '시간 ' + method, '얼룩');
  const files = Array.from({ length: N }, (_, i) => ({
    name: `blob-${String(i).padStart(2, '0')}.png`,
    ...blobPhoto(i + 1),
  }));
  await upload(id, files);
  const ids = (await photosOf(id)).map((p) => p.id);
  await page.addInitScript((p) => localStorage.setItem(`mv.drafts.auto.${p}`, 'off'), id);
  await page.goto(`/p/${id}/data`);
  const stage = page.getByRole('application', { name: /마스크 편집 영역/ });
  await expect(stage).toHaveAttribute('aria-busy', 'false', { timeout: 30_000 });
  // 편집기의 키(종류·도구)는 편집 영역에 초점이 있을 때 받는다
  await stage.focus();
  await page.keyboard.press('1');
  return { id, files, ids, stage };
}

type LabelMe = { shapes: { label: string; points: number[][]; shape_type?: string }[] };
const insidePolygon = (pts: number[][], x: number, y: number) => {
  let inside = false;
  for (let i = 0, j = pts.length - 1; i < pts.length; j = i++) {
    const [xi, yi] = pts[i]!;
    const [xj, yj] = pts[j]!;
    if (yi! > y !== yj! > y && x < ((xj! - xi!) * (y - yi!)) / (yj! - yi!) + xi!) inside = !inside;
  }
  return inside;
};

async function segQuality(
  id: string,
  files: { ellipse: Ellipse; inside: (x: number, y: number) => boolean }[],
) {
  const photos = await photosOf(id);
  const ious: number[] = [];
  for (const [i, p] of photos.entries()) {
    const doc = await api<LabelMe>(`/projects/${id}/photos/${p.id}/mask/labelme`);
    let inter = 0;
    let union = 0;
    for (let y = 0; y < H; y++)
      for (let x = 0; x < W; x++) {
        const a = doc.shapes.some((s) =>
          s.shape_type === 'rectangle'
            ? x + 0.5 >= Math.min(s.points[0]![0]!, s.points[1]![0]!) &&
              x + 0.5 <= Math.max(s.points[0]![0]!, s.points[1]![0]!) &&
              y + 0.5 >= Math.min(s.points[0]![1]!, s.points[1]![1]!) &&
              y + 0.5 <= Math.max(s.points[0]![1]!, s.points[1]![1]!)
            : insidePolygon(s.points, x + 0.5, y + 0.5),
        );
        const b = files[i]!.inside(x + 0.5, y + 0.5);
        if (a && b) inter++;
        if (a || b) union++;
      }
    ious.push(union ? inter / union : 0);
  }
  const mean = ious.reduce((s, v) => s + v, 0) / ious.length;
  return `meanIoU=${mean.toFixed(3)} iou>=0.8=${ious.filter((v) => v >= 0.8).length}/${N} confirmed=${photos.filter((p) => p.reviewed).length}/${N}`;
}

async function saveMask(page: Page, t: Tally, id: string, photoId: string) {
  await page.waitForTimeout(500); // 사진이 나온 뒤 0.4초가 지나 시작한 누름만 센다
  await page.keyboard.press('c');
  t.keys++;
  await expect.poll(() => reviewed(id, photoId), { intervals: [50] }).toBe(true);
}

async function segHand(page: Page) {
  const { id, files, ids, stage } = await segProject(page, 'seg-hand');
  const t = new Tally();
  t.keys++;
  for (const [i, f] of files.entries()) {
    if (i) await open(page, t, f.name);
    // 도구는 사진을 넘겨도 남지만, 기준 커밋과 같은 수로 재려고 사진마다 다각형을 누른다
    await stage.focus();
    await page.keyboard.press('p');
    t.keys++;
    await stage.evaluate((el) => el.scrollIntoView({ block: 'center' }));
    const a = (await stage.boundingBox())!;
    const { x, y, rx, ry } = f.ellipse;
    t.decisions++;
    for (let k = 0; k < 12; k++) {
      const th = (k / 12) * 2 * Math.PI;
      await page.mouse.click(
        a.x + ((x + rx * Math.cos(th)) / W) * a.width,
        a.y + ((y + ry * Math.sin(th)) / H) * a.height,
      );
      t.clicks++;
    }
    await page.keyboard.press('Enter');
    t.keys++;
    await saveMask(page, t, id, ids[i]!);
  }
  t.report('seg-hand', await segQuality(id, files));
}

async function segAssist(page: Page) {
  const { id, files, ids } = await segProject(page, 'seg-assist');
  const t = new Tally();
  const toggle = page.getByRole('button', { name: '보조 도구' });
  const accept = page.getByRole('button', { name: '채택 A', exact: true });
  for (const [i, f] of files.entries()) {
    if (i) await open(page, t, f.name);
    await toggle.click();
    t.clicks++;
    const proposals = page.getByRole('group', { name: '불량 제안 영역' });
    await expect(page.getByRole('status').filter({ hasText: '첫 제안은' })).toBeVisible();
    t.decisions++;
    await drag(page, t, proposals, f.box, 3);
    await expect(accept).toBeEnabled({ timeout: 60_000 });
    await accept.click();
    t.clicks++;
    await expect(accept).toBeDisabled();
    await toggle.click();
    t.clicks++;
    await page.getByRole('button', { name: '사진 확인 완료' }).click();
    t.clicks++;
    await expect.poll(() => reviewed(id, ids[i]!), { intervals: [50] }).toBe(true);
  }
  t.report('seg-assist', await segQuality(id, files));
}

async function segConvert(page: Page) {
  const { id, files, ids, stage } = await segProject(page, 'seg-convert');
  const bar = page.getByRole('region', { name: '라벨링 보조' });
  const t = new Tally();
  t.keys++;
  for (const [i, f] of files.entries()) {
    if (i) await open(page, t, f.name);
    await page.keyboard.press('g');
    t.keys++;
    t.decisions++;
    await drag(page, t, stage, f.box, 4);
    await expect(bar.getByText('이 사진의 초안 1개')).toBeVisible({ timeout: 60_000 });
    await page.keyboard.press('a');
    t.keys++;
    await expect(bar.getByText('이 사진에는 초안이 없습니다.')).toBeVisible({ timeout: 30_000 });
    await saveMask(page, t, id, ids[i]!);
  }
  t.report('seg-convert', await segQuality(id, files));
}

const RUN: Record<string, (page: Page) => Promise<void>> = {
  'pads-hand': padsHand,
  'pads-assist': padsAssist,
  'pads-similar': padsSimilar,
  'pads-examples': padsExamples,
  'seg-hand': segHand,
  'seg-assist': segAssist,
  'seg-convert': segConvert,
};

for (const method of METHODS)
  test(`라벨링 시간 ${method}`, async ({ page }) => {
    test.setTimeout(1_800_000);
    await page.setViewportSize({ width: 1366, height: 768 });
    await RUN[method]!(page);
  });
