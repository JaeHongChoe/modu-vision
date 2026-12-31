import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { expect, test, type Page } from '@playwright/test';
import { openFind } from '../e2e/label-page';
import { api, detectionImage, upload } from './site-helpers';
import { grayTiff, png, twoPageTiff } from './images';

// 사진 화면을 진짜 백엔드와 함께: 하위 폴더 없는 폴더 가져오기, 건너뛴 파일의 상대 경로, 검출의 폴더 가져오기,
// 크게 보기의 쪽 넘김(조건이 있을 때와 없을 때), 이름표 상태 조건, 제외·되돌리기·영구 삭제.

const bar = (page: Page) => page.getByRole('region', { name: '자료 정리' });
const status = (page: Page) => bar(page).getByRole('status');
const thumbs = (page: Page) => page.locator('[id^="bin-"] button.thumb');
const selbar = (page: Page) => page.getByRole('region', { name: '선택한 사진' });
const pick = (page: Page, name: string) => bar(page).getByRole('combobox', { name, exact: true });
const toast = (page: Page) => page.locator('.toast');

type Listed = { items: { id: string; name: string; label: string | null }[] };
type Counts = { counts: { total: number; labels?: Record<string, number>; unlabeled?: number } };
const counts = (id: string) => api<Counts>(`/projects/${id}/photos/counts`).then((r) => r.counts);

async function openTool(page: Page, tool: string) {
  await page.locator('#main').getByRole('button', { name: '도구', exact: true }).click();
  await page.getByRole('menuitem', { name: tool }).click();
}

async function goodbad(name: string) {
  return api<{ id: string }>('/projects', { name, task: 'classification', variant: 'goodbad' });
}

test('양품/불량: 하위 폴더 없는 폴더는 이름표 없이 가져오고 그렇게 알리며, 건너뛴 파일은 상대 경로로 보인다', async ({
  page,
}) => {
  const { id } = await goodbad('폴더 하나');
  await upload(id, [
    { name: 'seed-ok.png', path: '양품/seed-ok.png', buffer: detectionImage(1, false).buffer },
    { name: 'seed-ng.png', path: '불량/seed-ng.png', buffer: detectionImage(2, true).buffer },
  ]);
  const work = mkdtempSync(join(tmpdir(), 'lone-folder-'));
  const folder = join(work, '현장사진');
  mkdirSync(folder);
  try {
    for (let i = 0; i < 3; i++)
      writeFileSync(join(folder, `part-${i}.png`), detectionImage(10 + i, i === 0).buffer);
    writeFileSync(join(folder, 'memo.txt'), '메모');
    // 사진 확장자이지만 읽을 수 없는 파일: 서버가 건너뛴다
    writeFileSync(join(folder, 'broken.png'), 'not an image');

    await page.goto(`/p/${id}/data`);
    await expect(thumbs(page)).toHaveCount(2);
    const chooser = page.waitForEvent('filechooser');
    await page.getByRole('button', { name: '폴더 선택' }).first().click();
    await (await chooser).setFiles(folder);
    const panel = page.locator('.upload.warn');
    await expect(panel).toContainText(
      "'현장사진' 폴더에 하위 폴더가 없어 사진 3장을 이름표 없이 가져왔습니다.",
      { timeout: 60_000 },
    );
    // 브라우저가 건너뛴 파일과 서버가 건너뛴 파일이 같은 모양(넣은 폴더부터의 경로)으로 보인다
    await expect(panel).toContainText('현장사진/memo.txt');
    await expect(panel).toContainText('현장사진/broken.png');

    expect(Object.keys((await counts(id)).labels ?? {}).sort()).toEqual(['양품', '불량'].sort());
    const { items } = await api<Listed>(`/projects/${id}/photos`);
    expect(items.filter((p) => p.name.startsWith('part-')).map((p) => p.label)).toEqual([
      null,
      null,
      null,
    ]);
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
});

test('자동 점검의 양품 추가에서도 불량 폴더를 양품으로 바꾸지 않고 먼저 확인한다', async ({
  page,
}) => {
  const { id } = await goodbad('이름표별 추가');
  await upload(id, [
    { name: 'seed-ok.png', path: '양품/seed-ok.png', buffer: detectionImage(1, false).buffer },
    { name: 'seed-ng.png', path: '불량/seed-ng.png', buffer: detectionImage(2, true).buffer },
  ]);
  const work = mkdtempSync(join(tmpdir(), 'check-labels-'));
  const mixed = join(work, '입고');
  const flat = join(work, '일반 사진');
  const open = async (folder: string) => {
    const chooser = page.waitForEvent('filechooser');
    await page.getByRole('button', { name: "'양품' 사진 추가" }).first().click();
    await (await chooser).setFiles(folder);
  };
  try {
    for (const name of ['양품', '불량']) {
      mkdirSync(join(mixed, name), { recursive: true });
      writeFileSync(join(mixed, name, name + '.png'), detectionImage(7, name === '불량').buffer);
    }
    mkdirSync(flat);
    writeFileSync(join(flat, '일반.png'), detectionImage(9, false).buffer);
    await page.goto(`/p/${id}/data`);
    await open(mixed);
    const dialog = page.getByRole('dialog', { name: '추가할 사진의 이름표 확인' });
    await expect(dialog).toContainText('사진 전체에 ‘양품’ 이름표를 붙일 수 없습니다');
    await expect(dialog.getByRole('button', { name: /‘양품’에 추가/ })).toHaveCount(0);
    await dialog.getByText('다른 이름표가 있는 경로 보기').click();
    await expect(dialog).toContainText('입고/불량/불량.png');
    await page.keyboard.press('Escape');
    await expect(dialog).toBeHidden();
    expect((await counts(id)).total).toBe(2);
    await open(mixed);
    await dialog.getByRole('button', { name: '폴더별로 나누어 추가' }).click();
    await expect.poll(async () => (await counts(id)).labels).toMatchObject({ 양품: 2, 불량: 2 });
    const photos = await api<Listed>(`/projects/${id}/photos`);
    expect(photos.items.find((row) => row.name === '불량.png')?.label).toBe('불량');
    await open(flat);
    await dialog.getByRole('button', { name: '1장을 ‘양품’에 추가' }).click();
    await expect.poll(async () => (await counts(id)).labels).toMatchObject({ 양품: 3, 불량: 2 });
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
});

test('한글 이름표는 자모로 나뉜 폴더를 추가해도 처음 두 칸과 정상 기준을 보존한다', async ({
  page,
}) => {
  const { id } = await goodbad('다른 장치의 폴더');
  await upload(id, [
    { name: 'ok.png', path: '양품/ok.png', buffer: detectionImage(1, false).buffer },
    { name: 'ng.png', path: '불량/ng.png', buffer: detectionImage(2, true).buffer },
  ]);
  const work = mkdtempSync(join(tmpdir(), 'composed-'));
  try {
    const both = join(work, '두 종류');
    for (const name of ['양품', '불량']) {
      const sub = join(both, name.normalize('NFD'));
      mkdirSync(sub, { recursive: true });
      writeFileSync(join(sub, name + '.png'), detectionImage(8, name === '불량').buffer);
    }
    await page.goto(`/p/${id}/data`);
    const normal = page.getByRole('combobox', { name: '양품 이름표', exact: true });
    await normal.selectOption({ label: '양품' });
    await expect(normal.locator('option:checked')).toHaveText('양품');
    for (const folder of [both, join(both, '불량'.normalize('NFD'))]) {
      const chooser = page.waitForEvent('filechooser');
      await page.getByRole('button', { name: '폴더 선택', exact: true }).click();
      await (await chooser).setFiles(folder);
      const defect = folder === both ? 2 : 3;
      await expect.poll(async () => (await counts(id)).labels).toEqual({ 양품: 2, 불량: defect });
      await expect(normal.locator('option:checked')).toHaveText('양품');
      await expect(thumbs(page)).toHaveCount(2 + defect);
    }
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
});

test('일반 가져오기는 양품 폴더 안 불량 사진을 미리 알리고 그 사진만 이름표 없이 둔다', async ({
  page,
}) => {
  const { id } = await goodbad('여러 깊이의 사진');
  const work = mkdtempSync(join(tmpdir(), 'mixed-depth-'));
  const dir = join(work, '양품');
  try {
    mkdirSync(join(dir, '불량'), { recursive: true });
    writeFileSync(join(dir, '외관.png'), detectionImage(1, false).buffer);
    writeFileSync(join(dir, '불량', '흠집.png'), detectionImage(2, true).buffer);
    await page.goto(`/p/${id}/data`);
    for (const confirm of [false, true]) {
      const chooser = page.waitForEvent('filechooser');
      await page.getByRole('button', { name: '폴더 선택', exact: true }).click();
      await (await chooser).setFiles(dir);
      const drawer = page.getByRole('dialog', { name: '폴더 이름 확인' });
      await expect(drawer).toContainText('양품/불량/흠집.png');
      await expect(drawer).toContainText('사진 2장 중 1장');
      expect((await counts(id)).total).toBe(0);
      if (confirm) await drawer.getByRole('button', { name: '2장 가져오기', exact: true }).click();
      else await page.keyboard.press('Escape');
      await expect(drawer).toBeHidden();
    }
    await expect.poll(async () => (await counts(id)).total).toBe(2);
    const { items } = await api<Listed>(`/projects/${id}/photos`);
    expect(items.find((row) => row.name === '흠집.png')?.label).toBeNull();
    expect(items.find((row) => row.name === '외관.png')?.label).toBe('양품');
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
});

test('검출: 빈 프로젝트와 사진이 있는 프로젝트 모두 폴더째 가져온다', async ({ page }) => {
  const { id } = await api<{ id: string }>('/projects', { name: '검출 폴더', task: 'detection' });
  const work = mkdtempSync(join(tmpdir(), 'detection-folder-'));
  try {
    const first = join(work, '라인1');
    const second = join(work, '라인2', '오전');
    mkdirSync(first);
    mkdirSync(second, { recursive: true });
    for (let i = 0; i < 2; i++)
      writeFileSync(join(first, `a-${i}.png`), detectionImage(i, true).buffer);
    writeFileSync(join(second, 'b-0.png'), detectionImage(5, true).buffer);

    await page.goto(`/p/${id}/data`);
    let chooser = page.waitForEvent('filechooser');
    await page.getByRole('button', { name: '폴더 선택' }).click();
    await (await chooser).setFiles(first);
    await expect
      .poll(async () => (await api<Listed>(`/projects/${id}/photos`)).items.length, {
        timeout: 60_000,
      })
      .toBe(2);

    chooser = page.waitForEvent('filechooser');
    await openTool(page, '폴더에서 사진 가져오기');
    await (await chooser).setFiles(join(work, '라인2'));
    await expect
      .poll(async () => (await api<Listed>(`/projects/${id}/photos`)).items.length, {
        timeout: 60_000,
      })
      .toBe(3);
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
});

test('이어하기 목록은 펼쳤다가 원래 목록으로 접는다', async ({ page }) => {
  for (let i = 0; i < 6; i++) await goodbad(`이어하기 검사 ${i + 1}`);
  let release!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route(
    (url) => url.pathname === '/api/v2/home',
    async (route) => {
      await held;
      await route.continue();
    },
    { times: 1 },
  );
  await page.goto('/');
  const resume = page.getByRole('region', { name: '이어하기' });
  try {
    await expect(resume).toHaveAttribute('aria-busy', 'true');
    await expect(resume.getByRole('status')).toContainText('다음 할 일');
    await expect(resume.locator('.recent-row')).toHaveCount(0);
    await expect(page.locator('.taskcards')).toHaveCount(0);
  } finally {
    release();
  }
  await expect(resume).toHaveAttribute('aria-busy', 'false');
  await expect(page.locator('.more-tasks > summary')).toBeVisible();
  const toggle = resume.getByRole('button', { name: /^프로젝트 모두 보기 \(\d+개\)$/ });
  await expect(toggle).toHaveAttribute('aria-expanded', 'false');
  const rows = resume.locator('.recent-row');
  await expect(rows).toHaveCount(5);
  const before = await rows.allTextContents();
  await toggle.click();
  const close = resume.getByRole('button', { name: '목록 접기' });
  await expect(close).toHaveAttribute('aria-expanded', 'true');
  expect(await rows.count()).toBeGreaterThan(before.length);
  await close.click();
  await expect(toggle).toHaveAttribute('aria-expanded', 'false');
  await expect(rows).toHaveText(before);
  const search = resume.getByRole('searchbox', { name: '이름으로 찾기' });
  await search.scrollIntoViewIfNeeded();
  await search.fill('  이어하기 검사 1  '.normalize('NFD'));
  await expect(rows).toHaveCount(1);
  await expect(rows).toContainText('이어하기 검사 1');
  await expect(toggle).toHaveCount(0);
  await search.fill('일치하지 않는 이름');
  await expect(resume.getByRole('status')).toContainText('일치하는 프로젝트가 없습니다');
  await search.press('Escape');
  await expect(rows).toHaveText(before);
  await search.fill('이어하기 검사 1');
  await rows.locator('.recent-open').click();
  await expect(page).toHaveURL(/\/data$/);
});

test('오늘의 요약보다 먼저 새 검사를 열어도 고른 유형과 이름, 위치를 지킨다', async ({ page }) => {
  await goodbad('요약을 기다리는 검사');
  let release!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route(
    (url) => url.pathname === '/api/v2/home',
    async (route) => {
      await held;
      await route.continue();
    },
    { times: 1 },
  );
  await page.goto('/');
  const resume = page.getByRole('region', { name: '이어하기' });
  const name = page.getByLabel('프로젝트 이름', { exact: true });
  let before: number;
  try {
    await expect(resume).toHaveAttribute('aria-busy', 'true');
    await page.getByRole('button', { name: '새 프로젝트', exact: true }).click();
    await expect(page.locator('#home-create')).toBeFocused();
    await page.locator('.taskcard').filter({ hasText: '양품/불량 분류' }).click();
    await name.fill('기다리지 않고 작성');
    before = (await name.boundingBox())!.y;
  } finally {
    release();
  }
  await expect(resume).toHaveAttribute('aria-busy', 'false');
  await expect(name).toBeFocused();
  await expect(name).toHaveValue('기다리지 않고 작성');
  expect((await name.boundingBox())!.y).toBe(before);
  await expect(page.locator('.taskcard input:checked')).toHaveCount(1);
  await expect(page.locator('#home-create')).toHaveCount(1);
});

for (const task of ['classification', 'anomaly']) {
  test(`${task}: 검색 전후에 큰 사진의 100% 배율과 색상을 같은 원본 위치에서 읽는다`, async ({
    page,
  }) => {
    const { id } = await api<{ id: string }>('/projects', { name: '큰 사진 좌표', task });
    const buffer = png(
      4096,
      (x, y) => (Math.abs(x - 2048) < 4 && Math.abs(y - 1024) < 4 ? [254, 0, 0] : [166, 166, 166]),
      2048,
    );
    await upload(id, [
      { name: 'center.png', path: '불량/center.png', buffer },
      { name: 'ok.png', path: '양품/ok.png', buffer: detectionImage(3, false).buffer },
    ]);
    await page.goto(`/p/${id}/data`);
    for (const filter of ['', 'center']) {
      if (filter) {
        await openFind(page);
        await page.getByLabel('사진 이름 검색').fill(filter);
        await expect(status(page)).toHaveText('조건에 맞는 사진 1장 · 전체 2장');
      }
      await page.getByRole('button', { name: 'center.png 크게 보기' }).click();
      const dialog = page.getByRole('dialog');
      const stage = dialog.locator('.zs-viewport');
      const coord = dialog.locator('.zs-coord');
      await expect(coord).toHaveAttribute('title', /원본 4,096 × 2,048 px/);
      await expect(stage.locator('img.zs-photo').first()).toHaveJSProperty('naturalWidth', 2048);
      await expect(stage.locator('.zs-detail')).toHaveCount(0);
      await dialog.getByRole('button', { name: '100%' }).click();
      await expect(stage.locator('.zs-detail.ready')).toHaveJSProperty('naturalWidth', 4096);
      const box = (await stage.locator('.zs-detail').boundingBox())!;
      expect(box.width).toBeCloseTo(4096);
      expect(box.height).toBeCloseTo(2048);
      await page.mouse.move(Math.ceil(box.x + 2048), Math.ceil(box.y + 1024));
      await expect(coord).toHaveText('X 2,048 · Y 1,024');
      await expect(dialog.locator('.zs-pixel')).toHaveText('R 254 G 0 B 0');
      await page.keyboard.press('Escape');
      await expect(dialog).toBeHidden();
    }
  });
}

async function blockedPhoto(page: Page, large: boolean) {
  const { id } = await goodbad('분류 사진 다시 불러오기');
  const buffer = large
    ? png(2250, (x, y) => [x % 256, y % 256, 90], 900)
    : detectionImage(1, true).buffer;
  await upload(id, [
    { name: 'ng.png', path: '불량/ng.png', buffer },
    { name: 'ok.png', path: '양품/ok.png', buffer: detectionImage(2, false).buffer },
  ]);
  // 양품 이름표를 저장하는 중에 원본이 먼저 열려도 잠긴 이유를 함께 표시한다.
  let finishSave!: () => void;
  const saving = new Promise<void>((resolve) => {
    finishSave = resolve;
  });
  if (!large)
    await page.route('**/projects/' + id, async (route) => {
      if (route.request().method() === 'PATCH') await saving;
      await route.continue();
    });
  await page.goto(`/p/${id}/data`);
  const preview = large ? '**/photos/*/preview*' : '**/photos/*/original*';
  await page.route(preview, (route) => route.abort('connectionreset'));
  if (!large) await page.getByLabel('양품 이름표', { exact: true }).selectOption({ label: '양품' });
  await page.getByRole('button', { name: 'ng.png 크게 보기' }).click();
  const dialog = page.getByRole('dialog');
  const move = dialog.getByRole('button', { name: '양품으로 이동' });
  const retry = dialog.getByRole('button', { name: '사진 다시 불러오기' });
  await expect(retry).toBeVisible();
  await expect(move).toBeDisabled();
  const digit = (await move.locator('kbd').innerText()).trim();
  await page.keyboard.press(digit);
  await expect(dialog.locator('.lb-title')).toHaveText('ng.png');
  expect((await counts(id)).labels).toMatchObject({ 양품: 1, 불량: 1 });
  await page.unroute(preview);
  await retry.click();
  if (!large) {
    try {
      await expect(dialog.locator('.zs-photo').first()).toHaveJSProperty('naturalWidth', 160);
      await expect(dialog.locator('.lb-photo')).toHaveAttribute('aria-busy', 'false');
      await expect(dialog).toContainText('양품 이름표를 저장하고 있습니다.');
      await expect(move).toBeDisabled();
    } finally {
      finishSave();
    }
  }
  await expect(move).toBeEnabled();
  await expect(dialog.locator('.lb-title')).toHaveText('ng.png');
  await expect(dialog.locator('.zs-photo').first()).toBeVisible();
  await expect(dialog.locator('.zs-photo').first()).toHaveJSProperty(
    'naturalWidth',
    large ? 2048 : 160,
  );
  const transfer = '**/projects/' + id + '/photos/move';
  await page.route(transfer, (route) => route.abort('connectionreset'));
  if (large) await page.keyboard.press(digit);
  else await move.click();
  const error = dialog.getByRole('alert');
  await expect(error).toContainText('ng.png');
  await expect(error).toContainText('응답이 끊겨 사진 목록을 다시 읽었습니다');
  await expect(error).toBeInViewport();
  await expect(move).toBeEnabled();
  expect((await counts(id)).labels).toMatchObject({ 양품: 1, 불량: 1 });
  await page.unroute(transfer);
  await page.keyboard.press(digit);
  await expect.poll(async () => (await counts(id)).labels?.['양품']).toBe(2);
  await expect(error).toHaveCount(0);
}

test('크게 보기의 사진이 열릴 때까지 단추와 숫자 키로 이름표를 바꿀 수 없다', async ({ page }) => {
  await blockedPhoto(page, true);
});

test('작은 분류 사진은 미리 보기 없이 원본을 읽고 실패하면 이름표 변경을 막는다', async ({
  page,
}) => {
  await blockedPhoto(page, false);
});

async function moveBoard(page: Page, title: string, total: number) {
  const { id } = await goodbad(title);
  await upload(id, [
    ...Array.from({ length: total }, (_, i) => ({
      name: `part-${i}.png`,
      path: `양품/part-${i}.png`,
      buffer: detectionImage(i, false).buffer,
    })),
    { name: 'ng.png', path: '불량/ng.png', buffer: detectionImage(99, true).buffer },
  ]);
  const good = page.locator('[id="bin-l:양품"]');
  const lightbox = page.locator('.lightbox');
  const move = lightbox.getByRole('button', { name: '불량으로 이동' });
  return { id, good, lightbox, move };
}

test('분류 사진 아래쪽을 두 번 눌러도 이동 단추가 사진 위로 튀어나오지 않는다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1280, height: 720 });
  const { id } = await goodbad('사진 둘러보기');
  await upload(
    id,
    Array.from({ length: 28 }, (_, i) => ({
      name: `piece-${i}.png`,
      path: `${i < 24 ? '불량' : '정상'}/piece-${i}.png`,
      buffer: detectionImage(i, i < 24).buffer,
    })),
  );
  await page.goto(`/p/${id}/data`);
  await expect(thumbs(page)).toHaveCount(28);
  const dock = page.locator('.footdock');
  const top = () => dock.evaluate((e) => e.getBoundingClientRect().top);
  const edge = await top();
  // 스크롤하기 전에 가운데가 목표보다 아래에 있는 첫 사진을 끌어올립니다. 위쪽 줄은 이미 목표를 지나 있습니다.
  const all = page.locator('[id="bin-l:불량"] button.thumb');
  const below = await all.evaluateAll(
    (cells, goal) =>
      cells.findIndex((cell) => {
        const { top, height } = cell.getBoundingClientRect();
        return top + height / 2 > goal + 1;
      }),
    edge - 29,
  );
  expect(below).toBeGreaterThan(0);
  const thumb = all.nth(below);
  const rect = (await thumb.boundingBox())!;
  const name = await thumb.getAttribute('aria-label');
  const x = rect.x + rect.width * 0.82;
  const y = edge - 29;
  await page.mouse.move(x, y);
  const distance = Math.round(rect.y + rect.height / 2 - y);
  expect(distance).toBeGreaterThan(0);
  await page.mouse.wheel(0, distance);
  await expect
    .poll(async () => Math.abs((await thumb.boundingBox())!.y + rect.height / 2 - y))
    .toBeLessThan(2);
  await page.mouse.click(x, y);
  await expect(selbar(page)).toContainText('1장 선택');
  expect(await top()).toBe(edge);
  await page.keyboard.press('Escape');
  await expect(selbar(page)).toHaveCount(0);
  await page.mouse.dblclick(x, y, { delay: 60 });
  await expect(page.locator('.lightbox .lb-title')).toHaveText(name!);
  await page.keyboard.press('Escape');
  await expect(page.locator('.lightbox')).toHaveCount(0);
  expect((await counts(id)).labels).toEqual({ 불량: 24, 정상: 4 });
});

test('긴 이름표가 많아도 마지막 이동 단추와 정리 동작에 닿고 취소하면 선택을 보존한다', async ({
  page,
}) => {
  const { id } = await goodbad('이름표 많은 사진');
  await upload(
    id,
    Array.from({ length: 9 }, (_, i) => ({
      name: `type-${i}.png`,
      path: `가장자리 변형 유형${i}/type-${i}.png`,
      buffer: detectionImage(i, true).buffer,
    })),
  );
  await page.goto(`/p/${id}/data`);
  await expect(thumbs(page)).toHaveCount(9);
  await page.getByRole('button', { name: 'type-0.png', exact: true }).click();
  const drawer = page.getByRole('dialog');
  const last = drawer.getByRole('button', { name: '→ 가장자리 변형 유형8' });
  for (const width of [1366, 390, 1920]) {
    await page.setViewportSize({ width, height: 768 });
    const open = selbar(page).getByRole('button', {
      name: width === 390 ? '선택한 1장 정리' : '이름표 9개 중 선택…',
    });
    await expect(open).toBeInViewport({ ratio: 1 });
    await expect(selbar(page).getByRole('button', { name: '선택 해제' })).toHaveCount(
      width === 390 ? 0 : 1,
    );
    expect(await selbar(page).evaluate((e) => e.scrollWidth)).toBe(
      await selbar(page).evaluate((e) => e.clientWidth),
    );
    await open.press('Enter');
    await expect(last).toBeEnabled();
    await expect(drawer.getByRole('button', { name: '→ 가장자리 변형 유형0' })).toBeDisabled();
    if (width === 390)
      await expect(drawer.getByRole('button', { name: '선택 해제' })).toBeVisible();
    await page.keyboard.press('Escape');
    await expect(drawer).toHaveCount(0);
    await expect(open).toBeFocused();
    expect((await counts(id)).labels?.['가장자리 변형 유형0']).toBe(1);
  }
  await page.keyboard.press('Enter');
  await last.click();
  await expect(drawer).toHaveCount(0);
  await expect.poll(async () => (await counts(id)).labels?.['가장자리 변형 유형8']).toBe(2);
  await page.setViewportSize({ width: 390, height: 768 });
  const moved = page
    .locator('[id="bin-l:가장자리 변형 유형8"]')
    .getByRole('button', { name: 'type-0.png', exact: true });
  await moved.click();
  await selbar(page).getByRole('button', { name: '선택한 1장 정리' }).press('Enter');
  await drawer.getByRole('button', { name: '→ 가장자리 변형 유형0' }).press('Enter');
  await expect(drawer).toHaveCount(0);
  await expect
    .poll(async () => (await counts(id)).labels)
    .toMatchObject({ '가장자리 변형 유형8': 1, '가장자리 변형 유형0': 1 });
});

test('크게 보기에서 이름표를 바꾸면 같은 칸의 다음 사진을 계속 확인한다', async ({ page }) => {
  const { id, good, lightbox, move } = await moveBoard(page, '이름표 연속 변경', 6);
  for (const [round, query] of ['', '?q=part'].entries()) {
    await page.goto(`/p/${id}/data${query}`);
    await good.getByRole('button', { name: 'part-0.png 크게 보기' }).click();
    await expect(lightbox.locator('.lb-pos')).toHaveText(`1 / ${6 - round * 2}`);
    const opened = await lightbox.elementHandle();
    await page.keyboard.press('ArrowRight');
    for (let i = 1 + round * 2; i < 3 + round * 2; i++) {
      await expect(lightbox.locator('.lb-title')).toHaveText(`part-${i}.png`);
      await expect(move).toBeEnabled();
      await page.keyboard.press('s');
      await expect(lightbox.getByRole('button', { name: /^선택/ })).toHaveAttribute(
        'aria-pressed',
        'true',
      );
      await page.keyboard.press(await move.locator('kbd').innerText());
      await expect.poll(async () => (await counts(id)).labels?.['불량']).toBe(i + 1);
      await expect(lightbox.locator('.lb-title')).toHaveText(`part-${i + 1}.png`);
      await expect(lightbox.locator('.lb-pos')).toHaveText(
        `${i + 2 - round * 2} / ${6 - round * 2}`,
      );
      expect(
        await opened.evaluate((el) => el.isConnected && el.contains(document.activeElement)),
      ).toBe(true);
      await expect(lightbox.getByRole('button', { name: /^선택/ })).toHaveAttribute(
        'aria-pressed',
        'false',
      );
    }
    await page.keyboard.press('Escape');
    await expect(lightbox).toHaveCount(0);
    await expect(selbar(page)).toHaveCount(0);
  }
});

test('이름표를 옮기는 동안 다른 사진을 열거나 창을 닫아도 완료 뒤에 되돌리지 않는다', async ({
  page,
}) => {
  const { id, good, lightbox, move } = await moveBoard(page, '변경 응답 대기', 5);
  await page.goto(`/p/${id}/data`);
  for (const i of [0, 1]) {
    await good.getByRole('button', { name: `part-${i}.png 크게 보기` }).click();
    await expect(move).toBeEnabled();
    let resume!: () => void;
    const pending = new Promise<void>((resolve) => {
      resume = resolve;
    });
    await page.route(
      '**/photos/move',
      async (route) => {
        await pending;
        await route.continue();
      },
      { times: 1 },
    );
    try {
      await move.click();
      await expect(move).toBeDisabled();
      // 이동 단추가 비활성화되는 순간 초점이 본문으로 빠지면 바로 누른 End가 사라진다.
      expect(await lightbox.evaluate((el) => el.contains(document.activeElement))).toBe(true);
      if (i === 0) {
        await page.keyboard.press('End');
        await expect(lightbox.locator('.lb-title')).toHaveText('part-4.png');
      } else {
        await page.keyboard.press('Escape');
        await expect(lightbox).toHaveCount(0);
      }
    } finally {
      resume();
    }
    await expect(good.locator('button.thumb')).toHaveCount(4 - i);
    if (i === 0) {
      await expect(lightbox.locator('.lb-title')).toHaveText('part-4.png');
      await expect(lightbox.locator('.lb-pos')).toHaveText('5 / 5');
      await page.keyboard.press('Escape');
    }
    await expect(lightbox).toHaveCount(0);
    expect((await counts(id)).labels).toMatchObject({ 양품: 4 - i, 불량: 2 + i });
  }
});

test('숫자 키를 누른 채 다음 사진이 열려도 처음 한 장만 옮기고 저장한 사진을 알린다', async ({
  page,
}) => {
  const { id, good, lightbox, move } = await moveBoard(page, '키 반복 방지', 4);
  await page.goto(`/p/${id}/data`);
  await good.getByRole('button', { name: 'part-0.png 크게 보기' }).click();
  await expect(move).toBeEnabled();
  const key = await move.locator('kbd').innerText();
  const select = lightbox.getByRole('button', { name: /^선택/ });
  await page.keyboard.down('s');
  await page.keyboard.down('s');
  await page.keyboard.up('s');
  await expect(select).toHaveAttribute('aria-pressed', 'true');
  const writes: string[] = [];
  page.on('request', (r) => {
    if (r.method() === 'POST' && r.url().endsWith('/photos/move')) writes.push(r.url());
  });
  await page.keyboard.down(key);
  try {
    await expect(lightbox.locator('.lb-title')).toHaveText('part-1.png');
    await expect(move).toBeEnabled();
    await page.keyboard.down(key);
  } finally {
    await page.keyboard.up(key);
  }
  await page.keyboard.down('ArrowRight');
  await page.keyboard.down('ArrowRight');
  await page.keyboard.up('ArrowRight');
  await expect(lightbox.locator('.lb-title')).toHaveText('part-3.png');
  expect(writes).toHaveLength(1);
  expect((await counts(id)).labels).toMatchObject({ 양품: 3, 불량: 2 });
  await expect(move).toBeEnabled();
  await page.keyboard.press(key);
  await expect(lightbox.locator('.lb-title')).toHaveText('part-3.png');
  await expect(lightbox.locator('.lb-feedback')).toContainText(
    'part-3.png · 이름표 변경 완료 · 불량 · 사진 1장',
  );
  await expect(lightbox.locator('.lb-pos')).toHaveText('4 / 4');
  expect(writes).toHaveLength(2);
  expect((await counts(id)).labels).toMatchObject({ 양품: 2, 불량: 3 });
});

test('단일 사용자도 오늘에서 전문가 확인 메모를 다시 열고 해당 사진의 확인을 끝낸다', async ({
  page,
}) => {
  const { id, good, lightbox } = await moveBoard(page, '메모 확인', 4);
  await page.goto(`/p/${id}/data`);
  const open = good.getByRole('button', { name: 'part-1.png 크게 보기' });
  await open.click();
  await lightbox.getByText('전문가 확인 메모').click();
  await expect(lightbox).toContainText('다른 사람에게 전송되지 않습니다.');
  const reason = lightbox.getByLabel('확인이 필요한 이유');
  await reason.fill('가장자리');
  await reason.press('End');
  await page.keyboard.type(' 12');
  await expect(reason).toHaveValue('가장자리 12');
  await expect(lightbox.locator('.lb-title')).toHaveText('part-1.png');
  await lightbox.getByRole('button', { name: '목록에 추가' }).click();
  await expect(lightbox).toContainText('오늘의 ‘전문가 확인’ 목록에 추가했습니다.');
  await page.keyboard.press('Escape');
  await page.goto('/');
  const start = page.getByRole('button', { name: /‘메모 확인’ 전문가 확인 시작/ });
  await start.click();
  const task = lightbox.locator('.claim-bar');
  await expect(task).toContainText('part-1.png');
  await expect(task).toContainText('가장자리 12');
  await expect(task).not.toContainText('맡기');
  const note = task.getByLabel('의견', { exact: true });
  await note.fill('밝기 조정 후 확인');
  await page.keyboard.press('Escape');
  await expect(lightbox).toHaveCount(0);
  await expect(page.locator('.claim-bar')).toContainText('part-1.png');
  await open.click();
  await expect(note).toHaveValue('밝기 조정 후 확인');
  await task.getByRole('button', { name: '확인 완료' }).click();
  await expect(page.getByRole('heading', { name: '오늘', exact: true })).toBeVisible();
  await expect(start).toHaveCount(0);
  const queue = await api<{ items: unknown[] }>(`/projects/${id}/review?kind=expert`);
  expect(queue.items).toEqual([]);
});

test('크게 보기는 받아 둔 쪽 끝에서 다음 쪽을 받아 칸의 참 전체 수까지 넘어간다 (조건이 있을 때도)', async ({
  page,
}) => {
  test.setTimeout(240_000);
  const { id } = await goodbad('크게 보기 쪽');
  const total = 75;
  for (let start = 0; start < total; start += 25)
    await upload(
      id,
      Array.from({ length: 25 }, (_, k) => {
        const i = start + k;
        const name = `part-${String(i).padStart(3, '0')}.png`;
        return { name, path: `양품/${name}`, buffer: detectionImage(i, false).buffer };
      }),
    );
  await upload(id, [
    { name: 'ng.png', path: '불량/ng.png', buffer: detectionImage(99, true).buffer },
  ]);

  const good = page.locator('[id="bin-l:양품"]');
  const lightbox = page.locator('.lightbox');
  const walk = async (filtered = false) => {
    // 돋보기로 연다 (두 번 누르기는 첫 누름에 나타나는 선택 막대가 화면 아래쪽 사진을 가릴 수 있다)
    await good.getByRole('button', { name: 'part-000.png 크게 보기' }).click();
    await expect(lightbox.locator('.lb-pos')).toHaveText(`1 / ${total}`);
    // 받아 둔 60장의 끝까지 가면 다음 쪽을 받아 이어 넘어간다
    let resume!: () => void;
    const ready = new Promise<void>((resolve) => {
      resume = resolve;
    });
    if (filtered)
      await page.route(
        '**/photo-search',
        async (route) => {
          await ready;
          await route.continue();
        },
        { times: 1 },
      );
    try {
      await page.keyboard.press('End');
      await expect(lightbox.locator('.lb-pos')).toHaveText(`60 / ${total}`);
      if (filtered) {
        await expect(lightbox.getByText('다음 사진을 불러오는 중…')).toBeVisible();
        await expect(lightbox.locator('.lb-title')).toHaveText('part-059.png');
        await expect(lightbox.getByRole('button', { name: '다음 사진' })).toBeDisabled();
        await expect(lightbox.getByRole('button', { name: '불량으로 이동' })).toBeDisabled();
      }
    } finally {
      resume();
    }
    await expect(lightbox.getByRole('button', { name: '다음 사진' })).toBeEnabled();
    await page.keyboard.press('ArrowRight');
    await expect(lightbox.locator('.lb-pos')).toHaveText(`61 / ${total}`);
    await page.keyboard.press('End');
    await expect(lightbox.locator('.lb-pos')).toHaveText(`${total} / ${total}`);
    // 칸과 같은 순서다
    await expect(lightbox.locator('.lb-title')).toHaveText(
      `part-${String(total - 1).padStart(3, '0')}.png`,
    );
    await page.keyboard.press('Escape');
  };

  await page.goto(`/p/${id}/data`);
  await expect(good.locator('button.thumb')).toHaveCount(60);
  await walk();

  // 조건이 있을 때: 칸 수는 서버가 세고, 칸 사진은 쪽마다 받는다
  await page.goto(`/p/${id}/data?q=part`);
  await expect(status(page)).toHaveText(`조건에 맞는 사진 ${total}장 · 전체 ${total + 1}장`);
  await expect(good.locator('button.thumb')).toHaveCount(60);
  await expect(good).toContainText(`${total}장 중 60장 표시`);
  await walk(true);
  // 조건이 있는 칸 전체 선택은 받지 않은 사진까지 고른다
  await good.getByRole('button', { name: "'양품' 칸 사진 전체 선택" }).click();
  await expect(selbar(page)).toContainText(`${total}장 선택`);
});

test('이름표 상태 조건, 고른 사진 제외와 되돌리기, 제외한 사진의 영구 삭제', async ({ page }) => {
  const { id } = await goodbad('제외');
  const root = `/projects/${id}`;
  await upload(id, [
    { name: 'a.png', path: '양품/a.png', buffer: detectionImage(1, false).buffer },
    { name: 'b.png', path: '양품/b.png', buffer: detectionImage(2, false).buffer },
    { name: 'c.png', path: '불량/c.png', buffer: detectionImage(3, true).buffer },
    { name: 'd.png', path: 'd.png', buffer: detectionImage(4, false).buffer },
  ]);

  await page.goto(`/p/${id}/data`);
  await expect(thumbs(page)).toHaveCount(4);
  await openFind(page);
  await pick(page, '이름표 상태').selectOption({ label: '이름표 없음 (1)' });
  await expect(status(page)).toHaveText('조건에 맞는 사진 1장 · 전체 4장');
  await bar(page).getByRole('button', { name: '조건 지우기' }).click();

  // 양품 둘을 제외하고 알림에서 되돌린다
  const good = page.locator('[id="bin-l:양품"]');
  await good.getByRole('button', { name: "'양품' 칸 사진 전체 선택" }).click();
  await selbar(page).getByRole('button', { name: '선택한 사진 2장 제외' }).click();
  await expect(toast(page)).toContainText('사진 2장을 제외했습니다.');
  await expect(thumbs(page)).toHaveCount(2);
  expect((await counts(id)).total).toBe(2);
  // 비어도 이름표는 남는다 (양품/불량 학습 준비가 무너지지 않게)
  await expect(good).toBeVisible();
  await toast(page).getByRole('button', { name: '되돌리기' }).click();
  await expect(toast(page)).toContainText('사진 2장을 되돌렸습니다.');
  await expect(thumbs(page)).toHaveCount(4);
  const back = await api<Listed>(`${root}/photos`);
  expect(
    back.items
      .filter((p) => p.label === '양품')
      .map((p) => p.name)
      .sort(),
  ).toEqual(['a.png', 'b.png']);

  // 하나를 제외하고 서랍에서 영구 삭제한다
  await page.locator('[id="bin-l:불량"] button.thumb').first().click();
  await selbar(page).getByRole('button', { name: '선택한 사진 1장 제외' }).click();
  await expect(thumbs(page)).toHaveCount(3);
  await openTool(page, '제외한 사진');
  const drawer = page.getByRole('dialog');
  await expect(drawer).toContainText('제외한 사진 1장');
  await expect(drawer).toContainText('c.png');
  await expect(drawer.locator('img').first()).toHaveJSProperty('complete', true);
  await drawer.getByRole('checkbox').first().check();
  await drawer.getByRole('button', { name: '영구 삭제…' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '영구 삭제' }).click();
  await expect(toast(page)).toContainText('사진 1장을 영구 삭제했습니다.');
  await expect(drawer).toContainText('제외한 사진이 없습니다.');
  const excluded = await api<{ total: number }>(`${root}/photos/excluded`);
  expect(excluded.total).toBe(0);
  expect((await counts(id)).total).toBe(3);
});

test('다른 폴더에 이름이 같은 파일이 있으면 건너뛴 사진의 폴더를 정확히 표시한다', async ({
  page,
}) => {
  const { id } = await goodbad('같은 파일 이름');
  const folder = mkdtempSync(join(tmpdir(), 'same-name-'));
  try {
    for (const label of ['양품', '불량']) mkdirSync(join(folder, label));
    await page.goto(`/p/${id}/data`);
    for (const [bad, good] of [
      ['양품', '불량'],
      ['불량', '양품'],
    ] as const) {
      writeFileSync(join(folder, bad, '사진.png'), 'broken');
      writeFileSync(join(folder, good, '사진.png'), detectionImage(11, good === '불량').buffer);
      const chooser = page.waitForEvent('filechooser');
      await page.getByRole('button', { name: '폴더 선택', exact: true }).click();
      await (await chooser).setFiles(folder);
      const panel = page.locator('.upload.warn');
      await expect(panel).toContainText(`${bad}/사진.png`);
      await expect(panel).not.toContainText(`${good}/사진.png`);
      await panel.getByRole('button', { name: '닫기' }).click();
      expect((await counts(id)).labels?.[good]).toBe(1);
    }
    expect((await counts(id)).total).toBe(2);
  } finally {
    rmSync(folder, { recursive: true, force: true });
  }
});

test('밝기나 장수를 잃는 사진만 있으면 파일마다 보완 방법을 보이고 나머지는 가져온다', async ({
  page,
}) => {
  const { id } = await goodbad('밝기와 장수');
  const folder = mkdtempSync(join(tmpdir(), 'frame-depth-'));
  try {
    writeFileSync(join(folder, '두쪽.tif'), twoPageTiff(128, 64));
    writeFileSync(join(folder, '단색.tif'), grayTiff(128, 64, 16));
    await page.goto(`/p/${id}/data`);
    const select = async () => {
      const chooser = page.waitForEvent('filechooser');
      await page.getByRole('button', { name: '폴더 선택', exact: true }).click();
      await (await chooser).setFiles(folder);
    };
    await select();
    const error = page.getByRole('alert').filter({ hasText: '사진을 한 장도' });
    await expect(error).toContainText(/두쪽\.tif.+한 장씩/);
    await expect(error).toContainText(/단색\.tif.+8비트/);
    expect((await counts(id)).total).toBe(0);
    writeFileSync(join(folder, '한쪽.tif'), grayTiff(128, 64));
    await page.reload();
    await select();
    const skipped = page.locator('.upload.warn');
    await expect(skipped).toContainText('가져오지 않은 파일 2개');
    await expect(skipped).toContainText(/두쪽\.tif.+한 장씩/);
    await expect(skipped).toContainText(/단색\.tif.+8비트/);
    await expect(thumbs(page)).toHaveCount(1);
    expect((await counts(id)).total).toBe(1);
  } finally {
    rmSync(folder, { recursive: true, force: true });
  }
});

test('분류의 첫 폴더에 이름표가 없으면 첫 이름표 만들기부터 안내하고 지원하지 않는 원본은 건너뛴다', async ({
  page,
}) => {
  const { id } = await goodbad('첫 이름표');
  const folder = mkdtempSync(join(tmpdir(), 'first-label-'));
  try {
    writeFileSync(join(folder, '사진.png'), detectionImage(11, false).buffer);
    // 확장자가 맞더라도 실제 내용이 허용된 형식이어야 한다.
    writeFileSync(
      join(folder, '다른 형식.png'),
      Buffer.from('R0lGODlhAQABAIAAAAAAAP///ywAAAAAAQABAAACAUwAOw==', 'base64'),
    );
    await page.goto(`/p/${id}/data`);
    await expect(page.getByText('PNG, JPEG, BMP, TIFF, WebP 형식을 지원합니다.')).toBeVisible();
    const chooser = page.waitForEvent('filechooser');
    await page.getByRole('button', { name: '폴더 선택' }).click();
    await (await chooser).setFiles(folder);
    const panel = page.locator('.upload.warn');
    await expect(panel).toContainText('다른 형식.png', { timeout: 60_000 });
    await expect(panel).toContainText('PNG, JPEG, BMP, TIFF, WebP 형식이 아닙니다');
    await expect(panel).not.toContainText('양품 또는 불량으로 옮기십시오');
    await expect(page.locator('.data-screen .eyebrow').first()).toHaveText('양품/불량 분류');
    const label = page.getByRole('combobox', { name: '양품 이름표', exact: true });
    await expect(label).toBeDisabled();
    await expect(page.locator('.data-screen .lead').first()).toContainText('이름표 추가');
    await expect(thumbs(page)).toHaveCount(1);
    await thumbs(page).first().click();
    await expect(selbar(page)).not.toContainText('옮길 이름표를 누르십시오.');
    await selbar(page).getByRole('button', { name: '첫 이름표 추가' }).click();
    const input = page.getByLabel('새 이름표 이름');
    await expect(input).toBeFocused();
    await expect(input).toBeInViewport();
    await input.fill('양품');
    await input.press('Enter');
    await expect(label).toBeEnabled();
    await expect(selbar(page)).toContainText('1장 선택');
    await selbar(page).getByRole('button', { name: '→ 양품' }).click();
    await expect.poll(async () => (await counts(id)).labels).toEqual({ 양품: 1 });
    expect((await counts(id)).total).toBe(1);
    await expect(selbar(page)).toHaveCount(0);
    await thumbs(page).first().click();
    await expect(selbar(page)).not.toContainText('옮길 이름표를 누르십시오.');
    await selbar(page).getByRole('button', { name: '두 번째 이름표 추가' }).click();
    await input.fill('불량');
    await input.press('Enter');
    await expect(selbar(page).getByRole('button', { name: '→ 불량' })).toBeEnabled();
    expect((await counts(id)).labels?.['양품']).toBe(1);
  } finally {
    rmSync(folder, { recursive: true, force: true });
  }
});
