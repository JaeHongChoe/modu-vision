import { request as send } from 'node:http';
import { expect, test, type Locator, type Page, type Request } from '@playwright/test';
import { png } from './images';
import {
  api,
  backend,
  seedDetection,
  sleep,
  token,
  trainFast,
  until,
  upload,
} from './site-helpers';

/**
 * 진짜 백엔드의 공통 사진 뷰어 (1차 1-A): 20 MP 합성 사진으로 박스 편집기와 한 장씩 확인을 연다.
 * - 처음에는 줄인 미리 보기(긴 변 2048)만 받고, 확대하면 편집기는 원본 해상도(full.jpg),
 *   한 장씩 확인은 원본 해상도 조각(view/L/c/r.jpg)을 받는다.
 * - 확대한 채 그린 박스의 서버 좌표가 화면 좌표 표시와 1 px 안에서 같다.
 * - 밝기·대비는 보기만 바꾼다: 서버에 쓰는 요청이 하나도 없다.
 * - 휠 확대·축소의 프레임 간격을 재어 시험 기록에 남긴다 (헤드리스·소프트웨어 그리기 기준).
 * 사진은 모두 시험이 만든 합성 PNG다.
 */

const W = 5472;
const H = 3648;
/** 어두운 사각형: 원본 (3000, 2000)부터 100 × 100 px */
const MARK = { x: 3000, y: 2000, size: 100 };

function largePhoto(): Buffer {
  return png(
    W,
    (x, y) => {
      if (x >= MARK.x && x < MARK.x + MARK.size && y >= MARK.y && y < MARK.y + MARK.size)
        return [20, 20, 24];
      if (x % 256 === 0 || y % 256 === 0) return [120, 124, 130];
      const n = (x * 7 + y * 13) % 8;
      const ring = Math.hypot(x - W / 2, y - H / 2) < 1500;
      return ring ? [150 + n, 154 + n, 158 + n] : [214 + n, 216 + n, 212 + n];
    },
    H,
  );
}

/**
 * 사진을 만드는 몇 초 동안 Node가 멈춘다. 서버는 5초 쉰 연결을 닫는데, 멈춘 동안에는 그것을 알 수 없어
 * 바로 다음 fetch가 닫힌 연결로 나가 'fetch failed (write EPIPE)'로 실패한다. 한 번 쉬어 닫힌 연결을 버리게 한다.
 */
async function largePhotoFile(): Promise<Buffer> {
  const start = Date.now();
  const photo = largePhoto();
  console.log(`[viewer] 20 MP 사진을 만든 시간 ms: ${Date.now() - start}`);
  await sleep(100);
  return photo;
}

/**
 * 사진을 이 요청만의 새 연결로 올린다. fetch는 앞 요청의 연결을 다시 쓰는데, 서버는 5초 쉰 연결을 닫는다. 학습 직후처럼
 * 서버나 이 시험이 잠시 멈추면 닫히는 연결로 큰 사진을 보내게 되어 'write EPIPE'로 실패할 수 있다.
 */
async function uploadAlone(path: string, form: FormData) {
  const packed = new Response(form);
  const body = Buffer.from(await packed.arrayBuffer());
  return new Promise<{ status: number; text: string }>((resolve, reject) => {
    const headers = {
      'X-Vision-Token': token(),
      'Content-Type': packed.headers.get('content-type')!,
      'Content-Length': body.length,
    };
    send(`${backend()}/api/v2${path}`, { method: 'POST', agent: false, headers }, (answer) => {
      const parts: Buffer[] = [];
      answer.on('data', (part: Buffer) => parts.push(part));
      answer.on('error', reject);
      answer.on('end', () =>
        resolve({ status: answer.statusCode!, text: Buffer.concat(parts).toString() }),
      );
    })
      .on('error', reject)
      .end(body);
  });
}

const viewport = (scope: Page | Locator) =>
  scope.getByRole('group', { name: /사진 보기\. 휠로 확대·축소/ });
const toolbar = (scope: Page | Locator) => scope.getByRole('toolbar', { name: '사진 보기 도구' });
const zoomOf = async (v: Locator) => Number(await v.getAttribute('data-zoom'));

async function readout(scope: Page | Locator) {
  const text = await toolbar(scope).locator('.zs-coord').innerText();
  const m = /X ([\d,]+) · Y ([\d,]+)/.exec(text);
  if (!m) throw new Error(`좌표 표시가 없습니다: ${text}`);
  return { x: Number(m[1]!.replace(/,/g, '')), y: Number(m[2]!.replace(/,/g, '')) };
}

type Frames = { frames: number; p50: number; p95: number; max: number; over50: number };

/**
 * 휠 이벤트를 매 프레임 하나씩 보내며 확대했다가 축소하고, 그 사이의 프레임 간격을 잰다.
 * Playwright 왕복 지연이 끼지 않도록 페이지 안에서 직접 보낸다.
 */
async function measureWheel(v: Locator, steps: number): Promise<Frames> {
  return v.evaluate(async (el, n) => {
    const r = el.getBoundingClientRect();
    const at = { clientX: r.left + r.width * 0.55, clientY: r.top + r.height * 0.55 };
    const gaps: number[] = [];
    let last = performance.now();
    for (let i = 0; i < n * 2; i++) {
      const deltaY = i < n ? -100 : 100;
      el.dispatchEvent(new WheelEvent('wheel', { ...at, deltaY, bubbles: true, cancelable: true }));
      const t = await new Promise<number>((done) => requestAnimationFrame(done));
      gaps.push(t - last);
      last = t;
    }
    gaps.shift();
    const sorted = [...gaps].sort((a, b) => a - b);
    const q = (p: number) => sorted[Math.min(sorted.length - 1, Math.floor(p * sorted.length))]!;
    return {
      frames: gaps.length,
      p50: Math.round(q(0.5) * 10) / 10,
      p95: Math.round(q(0.95) * 10) / 10,
      max: Math.round(sorted[sorted.length - 1]! * 10) / 10,
      over50: gaps.filter((g) => g > 50).length,
    };
  }, steps);
}

function record(page: Page) {
  const all: Request[] = [];
  page.on('request', (r) => all.push(r));
  return all;
}

test('20 MP 사진: 박스 편집기는 미리 보기로 열고, 확대하면 원본 해상도로 바꾸며, 800%에서 그린 박스가 원본 좌표와 같다', async ({
  page,
}, info) => {
  test.setTimeout(300_000);
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const { id } = await api<{ id: string }>('/projects', {
    name: 'e2e 큰 사진 뷰어',
    task: 'detection',
  });
  await api(`/projects/${id}/labels`, { name: '긁힘' });
  await upload(id, [{ name: 'large-20mp.png', buffer: await largePhotoFile() }]);
  const photos = await api<{ items: { id: string; revision: number }[] }>(
    `/projects/${id}/photos?limit=10`,
  );
  const photo = photos.items[0]!;

  const requests = record(page);
  await page.goto(`/p/${id}/data`);
  const v = viewport(page);
  await expect(v).toBeVisible({ timeout: 30_000 });
  await expect.poll(() => zoomOf(v)).toBeGreaterThan(0);
  // 원본 크기를 알고, 처음에는 긴 변 2048의 미리 보기만 받는다
  await expect(toolbar(page).locator('.zs-coord')).toHaveAttribute(
    'title',
    /원본 5,472 × 3,648 px/,
  );
  const base = v.locator('img.zs-photo').first();
  await expect
    .poll(() => base.evaluate((i: HTMLImageElement) => i.complete && i.naturalWidth))
    .toBe(2048);
  expect(requests.some((r) => /\/photos\/[^/]+\/preview\?size=2048/.test(r.url()))).toBe(true);
  expect(requests.some((r) => /\/photos\/[^/]+\/full\.jpg/.test(r.url()))).toBe(false);
  expect(requests.some((r) => /\/photos\/[^/]+\/original/.test(r.url()))).toBe(false);
  const fit = await zoomOf(v);
  expect(fit).toBeLessThan(0.3);

  // 휠 확대·축소의 프레임 간격 (맞춤 ↔ 약 3200%)
  const atFit = await measureWheel(v, 40);
  info.annotations.push({ type: 'frames-editor-20mp', description: JSON.stringify(atFit) });
  console.log(`[viewer] 편집기 20 MP 휠 확대·축소 프레임 간격 ms: ${JSON.stringify(atFit)}`);
  expect(atFit.p50).toBeLessThan(50);

  // 100%: 원본 해상도 사진(full.jpg)을 받아 미리 보기 위에 겹친다
  // (휠로 크게 키우는 동안 이미 받기 시작했을 수 있다. 받는 데 걸린 시간은 브라우저 기록으로 잰다)
  await page.keyboard.press('Shift+0');
  await expect.poll(() => zoomOf(v)).toBeCloseTo(1, 3);
  const detail = v.locator('img.zs-detail');
  await expect(detail).toHaveClass(/ready/, { timeout: 60_000 });
  expect(await detail.evaluate((i: HTMLImageElement) => i.naturalWidth)).toBe(W);
  const fetched = await page.evaluate(() => {
    const e = performance.getEntriesByType('resource').find((r) => r.name.includes('/full.jpg')) as
      PerformanceResourceTiming | undefined;
    return e ? { ms: Math.round(e.duration), bytes: e.encodedBodySize } : null;
  });
  info.annotations.push({ type: 'detail-fetch', description: JSON.stringify(fetched) });
  console.log(`[viewer] 원본 해상도 사진(full.jpg) 받기: ${JSON.stringify(fetched)}`);
  const atFull = await measureWheel(v, 20);
  info.annotations.push({ type: 'frames-editor-detail', description: JSON.stringify(atFull) });
  console.log(`[viewer] 원본 해상도를 띄운 뒤 휠 프레임 간격 ms: ${JSON.stringify(atFull)}`);

  // 800%에서 박스를 그린다: 서버가 저장한 원본 좌표가 좌표 표시와 1 px 안에서 같다
  await page.keyboard.press('Shift+0');
  for (let i = 0; i < 6; i++) await page.keyboard.press('+');
  await expect.poll(() => zoomOf(v)).toBeCloseTo(8, 3);
  const scale = await zoomOf(v);
  const vb = (await v.boundingBox())!;
  const a = { x: vb.x + vb.width * 0.35, y: vb.y + vb.height * 0.35 };
  const b = { x: a.x + 240, y: a.y + 160 };
  await page.mouse.move(a.x, a.y);
  const pa = await readout(page);
  await page.mouse.move(b.x, b.y);
  const pb = await readout(page);
  expect(Math.abs(pb.x - pa.x - 240 / scale)).toBeLessThanOrEqual(1);
  await page.mouse.move(a.x, a.y);
  await page.mouse.down();
  await page.mouse.move(a.x + 120, a.y + 80, { steps: 4 });
  await page.mouse.move(b.x, b.y, { steps: 4 });
  await page.mouse.up();
  await expect(page.locator('.save-line')).toContainText('저장됨', { timeout: 20_000 });
  const saved = await until(
    '박스 저장',
    () =>
      api<{ items: { id: string; boxes: { x: number; y: number; w: number; h: number }[] }[] }>(
        `/projects/${id}/photos?limit=10`,
      ),
    (r) => (r.items[0]?.boxes.length ?? 0) > 0,
  );
  const box = saved.items[0]!.boxes[0]!;
  expect(Math.abs(box.x - pa.x)).toBeLessThanOrEqual(1);
  expect(Math.abs(box.y - pa.y)).toBeLessThanOrEqual(1);
  expect(Math.abs(box.x + box.w - pb.x)).toBeLessThanOrEqual(1);
  expect(Math.abs(box.y + box.h - pb.y)).toBeLessThanOrEqual(1);

  // 밝기·대비는 보기만 바꾼다: 쓰는 요청이 없고, 사진 기록 번호도 그대로다
  const revision = (await api<{ items: { revision: number }[] }>(`/projects/${id}/photos?limit=10`))
    .items[0]!.revision;
  const before = requests.length;
  await toolbar(page).getByRole('button', { name: '밝기·대비' }).click();
  await page.getByRole('slider', { name: /^밝기/ }).fill('160');
  await page.getByRole('slider', { name: /^대비/ }).fill('140');
  await expect
    .poll(() => base.evaluate((i) => getComputedStyle(i).filter))
    .toBe('brightness(1.6) contrast(1.4)');
  await page.waitForTimeout(1500);
  const writes = requests.slice(before).filter((r) => r.method() !== 'GET');
  expect(writes.map((r) => `${r.method()} ${r.url()}`)).toEqual([]);
  expect(
    (await api<{ items: { revision: number }[] }>(`/projects/${id}/photos?limit=10`)).items[0]!
      .revision,
  ).toBe(revision);
  await page.getByRole('button', { name: '원래대로' }).click();
  await expect.poll(() => base.evaluate((i) => getComputedStyle(i).filter)).toBe('none');
  expect(photo.id).toBeTruthy();
  expect(errors).toEqual([]);
});

test('20 MP 검사 사진: 한 장씩 확인은 원본 해상도 조각을 받아 확대하고, 찾은 박스는 원본 좌표에 그린다', async ({
  page,
}, info) => {
  test.setTimeout(900_000);
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const { id } = await seedDetection('e2e 큰 사진 검사', 40, 28);
  const model = await trainFast(id);
  const form = new FormData();
  form.append('files', new Blob([new Uint8Array(await largePhotoFile())]), 'large-20mp.png');
  const started = await uploadAlone(`/projects/${id}/models/${model}/inspections/upload`, form);
  expect(started.status, started.text).toBe(202);
  const run = JSON.parse(started.text) as { id: string };
  await until(
    '검사',
    () => api<{ state: string }>(`/projects/${id}/inspections/${run.id}`),
    (r) => ['completed', 'aborted', 'failed', 'needs_review'].includes(r.state),
    300_000,
  );
  const rows = (
    await api<{ items: { id: number; name: string; verdict: string | null }[] }>(
      `/projects/${id}/inspections/${run.id}/photos?limit=10`,
    )
  ).items;
  expect(rows).toHaveLength(1);
  const view = await api<{ width: number; height: number; tileSize: number; maxLevel: number }>(
    `/projects/${id}/inspections/${run.id}/photos/${rows[0]!.id}/view`,
  );
  expect(view).toMatchObject({ width: W, height: H, tileSize: 1024 });
  expect(view.maxLevel).toBeGreaterThanOrEqual(3);

  const requests = record(page);
  await page.goto(`/p/${id}/operate/inspect/${run.id}`);
  await page.getByRole('radio', { name: /^전체/ }).check({ force: true });
  await page.locator('table.run-table tbody tr').first().getByRole('button').first().click();
  const review = page.getByLabel('한 장씩 확인');
  await expect(review).toBeVisible();
  const v = viewport(review);
  await expect.poll(() => zoomOf(v)).toBeGreaterThan(0);
  const base = v.locator('img.zs-photo').first();
  await expect
    .poll(() => base.evaluate((i: HTMLImageElement) => i.complete && i.naturalWidth), {
      timeout: 30_000,
    })
    .toBe(2048);
  expect(requests.some((r) => /\/view\/base\.jpg/.test(r.url()))).toBe(true);

  const atFit = await measureWheel(v, 40);
  info.annotations.push({ type: 'frames-review-20mp', description: JSON.stringify(atFit) });
  console.log(`[viewer] 한 장씩 확인 20 MP 휠 확대·축소 프레임 간격 ms: ${JSON.stringify(atFit)}`);
  expect(atFit.p50).toBeLessThan(50);

  // 100%: 보이는 자리의 0단계(원본 해상도) 조각만 받는다
  await v.focus();
  await page.keyboard.press('Shift+0');
  await expect.poll(() => zoomOf(v)).toBeCloseTo(1, 3);
  const tiles = v.locator('img.zs-tile.ready');
  await expect.poll(() => tiles.count(), { timeout: 60_000 }).toBeGreaterThan(0);
  const level0 = requests.filter((r) => /\/view\/0\/\d+\/\d+\.jpg/.test(r.url()));
  expect(level0.length).toBeGreaterThan(0);
  // 화면 하나에 필요한 만큼만: 전체 조각(6 × 4 = 24)보다 적다
  expect(level0.length).toBeLessThan(24);
  const sizes = await tiles.evaluateAll((els) =>
    (els as HTMLImageElement[]).map((i) => [i.naturalWidth, i.naturalHeight]),
  );
  for (const [w, h] of sizes) {
    expect(w).toBeLessThanOrEqual(1024);
    expect(h).toBeLessThanOrEqual(1024);
  }
  // 조각은 원본 좌표 자리에 놓인다: 조각의 화면 위치 = (열·행 × 1024) × 배율
  const placed = await v.evaluate((el) => {
    const content = el.querySelector('.zs-content')!.getBoundingClientRect();
    const tile = el.querySelector('img.zs-tile.ready') as HTMLImageElement;
    const m = /\/view\/0\/(\d+)\/(\d+)\.jpg/.exec(tile.src)!;
    const r = tile.getBoundingClientRect();
    return {
      col: Number(m[1]),
      row: Number(m[2]),
      dx: r.left - content.left,
      dy: r.top - content.top,
    };
  });
  expect(Math.abs(placed.dx - placed.col * 1024)).toBeLessThanOrEqual(1);
  expect(Math.abs(placed.dy - placed.row * 1024)).toBeLessThanOrEqual(1);

  const atTiles = await measureWheel(v, 20);
  info.annotations.push({ type: 'frames-review-tiles', description: JSON.stringify(atTiles) });
  console.log(`[viewer] 조각을 띄운 뒤 휠 프레임 간격 ms: ${JSON.stringify(atTiles)}`);

  // 표시를 켠 상태의 박스 테두리는 원본 좌표 그대로다 (모델이 박스를 찾았을 때만)
  const outline = v.locator('.zs-outlines .line rect').first();
  if ((await outline.count()) > 0) {
    const r = await outline.evaluate((e) => {
      const el = e as SVGRectElement;
      return { x: el.x.baseVal.value, w: el.width.baseVal.value };
    });
    const scale = await zoomOf(v);
    const bb = (await outline.boundingBox())!;
    expect(Math.abs(bb.width - r.w * scale)).toBeLessThanOrEqual(3);
  }
  expect(errors).toEqual([]);
});
