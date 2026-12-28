import { mkdirSync, readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { inflateSync } from 'node:zlib';
import { expect, test, type Locator, type Page } from '@playwright/test';
import { partImage, png, writeSegmentationSet } from './images';
import { api, backend, seedDetection, token, trainFast, until, upload } from './site-helpers';

// 작업 화면 배치 (w1b-layout), 진짜 백엔드: 사진 화면·박스 편집기·마스크 편집기·한 장씩 확인이 1920×1080에서
// 넓이와 높이를 쓰고 1366×768에서도 사진과 이전·다음 단추가 스크롤 없이 화면 안에 있다. 포인터 아래 픽셀 값은
// 올린 원본의 값과 정확히 같다. MV_CAPTURE_DIR가 있으면 밝은·어두운 화면을 저장소 밖에 저장한다.

const SIZES = [
  { width: 1920, height: 1080 },
  { width: 1366, height: 768 },
] as const;
const CAPTURES = process.env.MV_CAPTURE_DIR ?? '';

async function capture(page: Page, name: string) {
  if (!CAPTURES) return;
  mkdirSync(CAPTURES, { recursive: true });
  for (const scheme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.waitForTimeout(400); // 화면 밝기 전환 효과가 끝난 뒤
    await page.screenshot({ path: join(CAPTURES, `${name}-${scheme}.png`) });
  }
  await page.emulateMedia({ colorScheme: 'light' });
}

const stage = (scope: Page | Locator) =>
  scope.getByRole('group', { name: /사진 보기\. 휠로 확대·축소/ });

async function box(loc: Locator) {
  await loc.waitFor({ timeout: 30_000 });
  const b = await loc.boundingBox();
  if (!b) throw new Error('요소가 보이지 않습니다.');
  return b;
}

/** 요소 전체가 스크롤 없이 창 안에 있다 */
async function expectInWindow(page: Page, loc: Locator, what: string) {
  const b = await box(loc);
  const vp = page.viewportSize()!;
  expect(b.y, `${what} 위쪽`).toBeGreaterThanOrEqual(0);
  expect(b.y + b.height, `${what} 아래쪽`).toBeLessThanOrEqual(vp.height + 0.5);
  expect(b.x + b.width, `${what} 오른쪽`).toBeLessThanOrEqual(vp.width + 0.5);
}

async function expectWide(page: Page, size: { width: number }) {
  const main = await box(page.locator('main'));
  if (size.width === 1920) expect(main.width).toBeGreaterThan(1800);
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth),
  ).toBeLessThanOrEqual(0);
}

/** images.ts의 png()가 만든 RGB PNG를 그대로 풀어 (x, y)의 값을 돌려준다 (필터 0만 쓴다). */
function pixelOf(buffer: Buffer, x: number, y: number) {
  const width = buffer.readUInt32BE(16);
  let at = 33;
  const parts: Buffer[] = [];
  while (at < buffer.length) {
    const length = buffer.readUInt32BE(at);
    if (buffer.toString('latin1', at + 4, at + 8) === 'IDAT')
      parts.push(buffer.subarray(at + 8, at + 8 + length));
    at += 12 + length;
  }
  const raw = inflateSync(Buffer.concat(parts));
  const i = y * (width * 3 + 1) + 1 + x * 3;
  return [raw[i], raw[i + 1], raw[i + 2]] as const;
}

test('작업 화면이 1920×1080의 넓이·높이를 쓰고 1366×768에서도 사진과 이동 단추가 화면 안에 있다', async ({
  page,
}) => {
  test.setTimeout(900_000);
  const cls = await api<{ id: string }>('/projects', { name: '배치 분류', task: 'classification' });
  await upload(
    cls.id,
    Array.from({ length: 80 }, (_, i) => ({
      name: `${i}.png`,
      path: (i < 40 ? '정상' : '불량') + `/${i}.png`,
      buffer: partImage(i + 700, i >= 40),
    })),
  );
  const det = await seedDetection('배치 검출', 12, 8);
  const segDir = writeSegmentationSet(join(process.env.MV_E2E_TMP!, 'layout-seg'), 10);
  const seg = await api<{ id: string }>('/projects', { name: '배치 분할', task: 'segmentation' });
  await upload(
    seg.id,
    readdirSync(segDir).map((f) => ({ name: f, buffer: readFileSync(join(segDir, f)) })),
  );

  for (const size of SIZES) {
    await page.setViewportSize(size);
    const tag = `${size.width}x${size.height}`;

    // 사진 화면: 넓은 본문, 사진 크기 조절
    await page.goto(`/p/${cls.id}/data`);
    const thumb = page.locator('.bins .thumb').first();
    await expect(thumb).toBeVisible({ timeout: 30_000 });
    await expectWide(page, size);
    const sizes = page.getByRole('radiogroup', { name: '사진 크기' });
    await expect(sizes.getByRole('radio', { name: '보통' })).toHaveAttribute(
      'aria-checked',
      'true',
    );
    // 첫 화면에서 사진 맨 아래가 ‘다음: 학습’ 막대에 가려지지 않습니다.
    const first = await box(thumb);
    expect(first.y + first.height).toBeLessThanOrEqual((await box(page.locator('.footdock'))).y);
    const medium = first.width;
    await sizes.getByRole('radio', { name: '크게' }).click();
    await expect.poll(async () => (await box(thumb)).width).toBeGreaterThan(medium * 1.3);
    await capture(page, `board-large-${tag}`);
    await sizes.getByRole('radio', { name: '보통' }).click();
    await capture(page, `board-${tag}`);

    // 박스 편집기
    await page.goto(`/p/${det.id}/data`);
    const v = stage(page);
    await expect(v).toBeVisible({ timeout: 30_000 });
    await expect.poll(() => v.getAttribute('data-zoom')).not.toBeNull();
    const nav = page.locator('.det-main > .navrow:not(.det-add)');
    await expectInWindow(page, v, '박스 편집기 사진');
    await expectInWindow(page, nav.getByRole('button', { name: /이전/ }), '이전 사진');
    await expectInWindow(page, nav.getByRole('button', { name: /다음/ }), '다음 사진');
    await expect(page.locator('.footbar').getByRole('button').last()).toBeInViewport({ ratio: 1 });
    await expectWide(page, size);
    await capture(page, `boxes-${tag}`);
    const vb = await box(v);
    expect(vb.height).toBeGreaterThan(size.width === 1920 ? 620 : 360);
    if (size.width === 1920) expect(vb.width).toBeGreaterThan(1200);
    const at = Number((await nav.locator('.nav-pos').innerText()).split('/')[0]);
    await page.keyboard.press(at > 1 ? '[' : ']');
    await expect(nav.locator('.nav-pos')).toHaveText(new RegExp(`^${at > 1 ? at - 1 : at + 1} /`));
    expect(Math.abs((await box(v)).height - vb.height)).toBeLessThanOrEqual(1);

    // 마스크 편집기
    await page.goto(`/p/${seg.id}/data`);
    const view = page.locator('.det-main .mask-view');
    await expect(view).toBeVisible({ timeout: 30_000 });
    await page.waitForTimeout(500);
    await capture(page, `mask-${tag}`);
    const segNav = page.locator('.det-main > .navrow:not(.det-add)');
    await expectInWindow(page, view, '마스크 편집기 사진');
    await expectInWindow(page, segNav.getByRole('button', { name: /이전/ }), '마스크 이전 사진');
    await expectInWindow(page, segNav.getByRole('button', { name: /다음/ }), '마스크 다음 사진');
    // 1366×768: 도구 막대 두 줄과 안내 줄이 있어 사진은 300px 남짓이지만 이전·다음과 함께 한 화면에 든다
    expect((await box(view)).height).toBeGreaterThan(size.width === 1920 ? 620 : 300);
    await expectWide(page, size);
  }

  // 한 장씩 확인: 분류 모델로 사진 12장을 검사한 뒤
  const model = await trainFast(cls.id);
  const form = new FormData();
  for (let i = 0; i < 12; i++)
    form.append('files', new Blob([new Uint8Array(partImage(9100 + i, i % 3 === 0))]), `q${i}.png`);
  const started = await fetch(
    `${backend()}/api/v2/projects/${cls.id}/models/${model}/inspections/upload`,
    { method: 'POST', headers: { 'X-Vision-Token': token() }, body: form },
  );
  expect(started.ok).toBe(true);
  const run = (await started.json()) as { id: string };
  await until(
    '검사',
    () => api<{ state: string }>(`/projects/${cls.id}/inspections/${run.id}`),
    (r) => ['completed', 'aborted', 'failed', 'needs_review'].includes(r.state),
    300_000,
  );
  for (const size of SIZES) {
    await page.setViewportSize(size);
    const tag = `${size.width}x${size.height}`;
    await page.goto(`/p/${cls.id}/operate/inspect/${run.id}`);
    await page.getByRole('radio', { name: /^전체/ }).check({ force: true });
    await page.locator('table.run-table tbody tr').first().getByRole('button').first().click();
    const review = page.getByLabel('한 장씩 확인');
    await expect(review).toBeVisible();
    const v = stage(review);
    await expect.poll(() => v.getAttribute('data-zoom')).not.toBeNull();
    await capture(page, `review-${tag}`);
    const nav = review.getByRole('group', { name: '사진 넘기기' });
    await expectInWindow(page, v, '한 장씩 확인 사진');
    await expectInWindow(page, nav.getByRole('button', { name: '이전' }), '이전');
    await expectInWindow(page, nav.getByRole('button', { name: '다음' }), '다음');
    await expectInWindow(page, review.locator('.decide-buttons').first(), '확정 단추');
    await expectInWindow(
      page,
      review.getByText(/Z 방금 확정 되돌리기.*Esc 닫기/),
      '되돌리기와 닫기 키',
    );
    // 오른쪽 칸이 넘쳐도 파일 이름 줄이 접히지 않는다
    expect((await box(review.locator('.review-side .name'))).height).toBeGreaterThan(10);
    await expectWide(page, size);
    expect((await box(v)).height).toBeGreaterThan(size.width === 1920 ? 720 : 400);
    await expect(nav.getByText('목록 위치', { exact: true })).toBeVisible();
    const position = nav.locator('.muted[aria-live="polite"]');
    await expect(position).toHaveText(/^\d+ \/ \d+$/);
    const before = await position.textContent();
    await page.keyboard.press(']');
    await expect(position).not.toHaveText(before ?? '');
    await page.keyboard.press('[');
    await expect(position).toHaveText(before ?? '');
  }
});

test('포인터 아래 픽셀 값이 올린 원본의 값과 같고, 단축키 목록이 열린다', async ({ page }) => {
  test.setTimeout(240_000);
  await page.setViewportSize({ width: 1366, height: 768 });
  // 블록(256 px) 여러 개에 걸친 큰 사진: 값이 좌표에서 바로 계산된다
  const width = 1200;
  const height = 800;
  const buffer = png(width, (x, y) => [x % 256, y % 256, (x * 3 + y * 7) % 256], height);
  const project = await api<{ id: string }>('/projects', { name: '픽셀 값', task: 'detection' });
  await api(`/projects/${project.id}/labels`, { name: '긁힘' });
  await upload(project.id, [{ name: 'grid.png', buffer }]);
  const { items } = await api<{ items: { id: string }[] }>(`/projects/${project.id}/photos`);

  // 서버 블록은 원본 그대로다 (무손실 PNG)
  const blockRes = await fetch(
    `${backend()}/api/v2/projects/${project.id}/photos/${items[0]!.id}/pixels/2/1.png`,
    { headers: { 'X-Vision-Token': token() } },
  );
  expect(blockRes.status).toBe(200);
  expect(blockRes.headers.get('x-pixel-format')).toBe('rgb');
  expect(blockRes.headers.get('x-pixel-size')).toBe(`${width}x${height}`);

  await page.goto(`/p/${project.id}/data`);
  const v = stage(page);
  await expect(v).toBeVisible({ timeout: 30_000 });
  await expect.poll(() => v.getAttribute('data-zoom')).not.toBeNull();
  const b = await box(v);
  const readout = page.locator('.zs-pixel');
  const coord = page.locator('.zs-coord');
  const spots: [number, number][] = [
    [0.31, 0.42],
    [0.77, 0.63],
    [0.52, 0.18],
  ];
  for (const [fx, fy] of spots) {
    await page.mouse.move(b.x + b.width * fx, b.y + b.height * fy);
    await expect(readout).toHaveText(/^R \d+ G \d+ B \d+$/);
    // 좌표는 천 단위 구분 기호를 쓴다 (X 1,166 · Y 248)
    const [x = -1, y = -1] = ((await coord.textContent()) ?? '')
      .replace(/,/g, '')
      .match(/\d+/g)!
      .map(Number);
    const [r, g, bl] = pixelOf(buffer, x, y);
    await expect(readout).toHaveText(`R ${r} G ${g} B ${bl}`);
  }
  await capture(page, 'pixel-readout');

  // 단축키 목록: 머리글 단추와 ? 키
  await page.keyboard.press('?');
  const sheet = page.getByRole('dialog', { name: /단축키/ });
  await expect(sheet).toBeVisible();
  await expect(sheet.getByRole('region', { name: '이 화면 · 박스 편집기' })).toBeVisible();
  await expect(sheet.getByRole('region', { name: '사진 보기' })).toContainText('Shift+0');
  await capture(page, 'shortcut-sheet');
  await page.keyboard.press('Escape');
  await expect(sheet).toBeHidden();
});
