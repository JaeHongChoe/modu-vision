import { expect, test, type Page } from '@playwright/test';
import { openFind } from '../e2e/label-page';
import { api, detectionImage, seedDetection, upload } from './site-helpers';
import { blobPhoto } from './label-photos';

// 자료 정리를 진짜 백엔드와 함께: 가져온 묶음 조건, 태그·촬영 정보 지정, CSV 불러오기, 저장한 시점 비교,
// 그리고 정리해도 학습에 쓰는 사진과 이름표가 바뀌지 않는지.

const bar = (page: Page) => page.getByRole('region', { name: '자료 정리' });
const status = (page: Page) => bar(page).getByRole('status');
const thumbs = (page: Page) => page.locator('[id^="bin-"] button.thumb');
const drawer = (page: Page) => page.getByRole('dialog');
const pick = (page: Page, name: string) => bar(page).getByRole('combobox', { name, exact: true });

async function openTool(page: Page, tool: string) {
  await page.locator('#main').getByRole('button', { name: '도구', exact: true }).click();
  await page.getByRole('menuitem', { name: tool }).click();
}

type Listed = { items: { id: string; name: string; label: string | null }[] };

test('사진 칸은 첫 두 줄을 가리지 않고 더 보기와 검색에서도 파일 이름순을 유지한다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '사진 순서',
    task: 'classification',
    variant: 'goodbad',
  });
  const names = Array.from({ length: 70 }, (_, i) => `외관-${String(i).padStart(2, '0')}.png`);
  await upload(id, [
    ...names
      .map((name, i) => ({ name, path: `양품/${name}`, buffer: blobPhoto(i).buffer }))
      .reverse(),
    ...Array.from({ length: 30 }, (_, i) => ({
      name: `흠집-${i}.png`,
      path: `불량/흠집-${i}.png`,
      buffer: blobPhoto(i + 70).buffer,
    })),
  ]);
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto(`/p/${id}/data`);
  const photos = thumbs(page).and(page.locator('[title^="외관-"]'));
  const shown = () => photos.evaluateAll((cells) => cells.map((c) => c.getAttribute('title')));
  await expect(photos).toHaveCount(60);
  expect(await shown()).toEqual(names.slice(0, 60));
  await expect(page.getByRole('group', { name: /^어느 이름표가 양품입니까/ })).toBeVisible();
  // 칸 순서와 관계없이 화면 맨 위 칸에서 한 장을 선택한다.
  const topPhoto = thumbs(page).first();
  await topPhoto.click();
  await expect(topPhoto).toHaveAttribute('aria-pressed', 'true');
  await expect(page.locator('.selbar')).toBeVisible();
  for (const colorScheme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme });
    await page.evaluate(() => window.scrollTo(0, 0));
    const rows = await thumbs(page).evaluateAll((cells) => {
      const top = document.querySelector('.footdock')!.getBoundingClientRect().top;
      const visible = cells
        .map((cell) => cell.getBoundingClientRect())
        .filter((box) => box.top > 0 && box.bottom <= Math.min(innerHeight, top));
      return new Set(visible.map((box) => box.top)).size;
    });
    expect(rows).toBeGreaterThanOrEqual(2);
  }
  await topPhoto.click();
  await page.getByRole('button', { name: '10장 더 보기', exact: true }).click();
  await expect(photos).toHaveCount(names.length);
  expect(await shown()).toEqual(names);
  await openFind(page);
  await bar(page).getByLabel('사진 이름 검색').fill('외관-6');
  await expect(photos).toHaveCount(10);
  expect(await shown()).toEqual(names.slice(60));
});

test('사진 일괄 작업은 새 목록을 받기까지 진행 상태를 알리고 다른 변경을 막는다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '정리 작업 표시',
    task: 'classification',
  });
  await upload(
    id,
    [1, 2, 3].map((i) => ({ name: `외관-${i}.png`, buffer: blobPhoto(i).buffer })),
  );
  await upload(id, [{ name: '예비.png', buffer: blobPhoto(4).buffer }]);
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto(`/p/${id}/data?q=외관`);
  const region = bar(page);
  const edit = region.getByRole('button', { name: '맞는 사진 3장에 태그·정보 지정…' });
  const exclude = region.getByRole('button', { name: '맞는 사진 3장 제외…' });
  const during = async (
    path: string,
    start: () => Promise<unknown>,
    inspect: () => Promise<void>,
  ) => {
    const url = '**/' + path;
    let resume!: () => void;
    const ready = new Promise<void>((resolve) => {
      resume = resolve;
    });
    await page.route(
      url,
      async (route) => {
        await ready;
        await route.continue();
      },
      { times: 1 },
    );
    try {
      await Promise.all([page.waitForRequest(url), start()]);
      await inspect();
    } finally {
      resume();
    }
  };
  await expect(thumbs(page)).toHaveCount(3);
  await exclude.click();
  await during(
    'photos/exclude',
    () => page.getByRole('alertdialog').getByRole('button', { name: '제외', exact: true }).click(),
    async () => {
      await expect(status(page)).toContainText('사진 3장을 제외하고 있습니다.');
      await expect(status(page)).toBeInViewport({ ratio: 1 });
      await expect(edit).toBeDisabled();
      await expect(exclude).toBeDisabled();
      await expect(
        page.getByRole('button', { name: '폴더 선택', exact: true }).first(),
      ).toBeDisabled();
    },
  );
  const toast = page.locator('.toast');
  await expect(toast).toContainText('사진 3장을 제외했습니다.');
  await expect(thumbs(page)).toHaveCount(0);
  await during(
    'photos/restore',
    () => toast.getByRole('button', { name: '되돌리기' }).click(),
    async () => {
      await expect(
        page.getByRole('status').filter({ hasText: '사진 3장을 되돌리고 있습니다.' }).first(),
      ).toBeInViewport();
    },
  );
  await expect(toast).toContainText('사진 3장을 되돌렸습니다.');
  await expect(thumbs(page)).toHaveCount(3);
  await expect(edit).toBeEnabled();
  await edit.click();
  const info = drawer(page);
  await info.getByLabel('붙일 태그').fill('모서리');
  await info.getByRole('button', { name: '추가', exact: true }).click();
  await during(
    'photo-organize/apply',
    () => info.getByRole('button', { name: '적용', exact: true }).click(),
    async () => {
      await expect(info.getByRole('status')).toContainText('사진 3장의 정보를 저장하고 있습니다.');
      await expect(info.getByRole('button', { name: '적용', exact: true })).toBeDisabled();
      await expect(info.getByLabel('붙일 태그')).toBeDisabled();
    },
  );
  await expect(toast).toContainText('사진 3장의 태그와 촬영 정보를 바꿨습니다.');
  await expect(exclude).toBeEnabled();
  await expect(pick(page, '태그').locator('option').last()).toHaveText('모서리 (3)');
});

test('확인 창을 연 뒤 대상 사진이 달라지면 제외와 태그 지정을 멈추고 목록을 다시 읽는다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '교대 작업',
    task: 'classification',
  });
  const add = (i: number) => upload(id, [{ name: `외관-${i}.png`, buffer: blobPhoto(i).buffer }]);
  await page.setViewportSize({ width: 1366, height: 768 });
  await add(1);
  await page.goto(`/p/${id}/data?q=외관`);
  const region = bar(page);
  const alert = '선택한 사진이 달라져 변경하지 않았습니다.';
  await region.getByRole('button', { name: '맞는 사진 1장 제외…' }).click();
  const confirm = page.getByRole('alertdialog');
  await expect(confirm).toContainText('사진 1장을 제외');
  await add(2);
  await confirm.getByRole('button', { name: '제외', exact: true }).click();
  await expect(page.locator('.toast')).toContainText(alert);
  await expect(thumbs(page)).toHaveCount(2);
  await expect(status(page)).toHaveText('조건에 맞는 사진 2장 · 전체 2장');
  await region.getByRole('button', { name: '맞는 사진 2장에 태그·정보 지정…' }).click();
  const info = drawer(page);
  const enterTag = async () => {
    await info.getByLabel('붙일 태그').fill('다시 검사');
    await info.getByRole('button', { name: '추가', exact: true }).click();
  };
  await enterTag();
  const taken = info.getByRole('radiogroup', { name: '촬영 일시' });
  await expect(taken).toBeInViewport({ ratio: 1 });
  await add(3);
  const submit = info.getByRole('button', { name: '적용' });
  await submit.click();
  await expect(info.getByRole('alert')).toContainText(alert);
  await expect(info).toContainText('다시 검사');
  await expect(submit).toBeDisabled();
  await expect(submit).toBeInViewport({ ratio: 1 });
  await expect(info.locator('form').getByRole('button', { name: '취소' })).toBeInViewport({
    ratio: 1,
  });
  await expect(info.getByRole('alert')).toBeInViewport({ ratio: 1 });
  await expect(info.getByRole('heading').first()).toBeInViewport({ ratio: 1 });
  await page.keyboard.press('Escape');
  await expect(thumbs(page)).toHaveCount(3);
  // 멈춘 지정은 태그를 남기지 않는다. 태그가 하나도 없는 프로젝트에는 태그 조건이 없다.
  await expect(
    region.getByRole('button', { name: '맞는 사진 3장에 태그·정보 지정…' }),
  ).toBeEnabled();
  await expect(pick(page, '태그')).toHaveCount(0);
  await region.getByRole('button', { name: '맞는 사진 3장에 태그·정보 지정…' }).click();
  await enterTag();
  await submit.click();
  await expect(page.locator('.toast')).toContainText('사진 3장의 태그와 촬영 정보를 바꿨습니다.');
  await expect(pick(page, '태그').locator('option').last()).toHaveText('다시 검사 (3)');
  await region.getByRole('button', { name: '맞는 사진 3장 제외…' }).click();
  await confirm.getByRole('button', { name: '제외', exact: true }).click();
  await expect(page.locator('.toast')).toContainText('사진 3장을 제외했습니다.');
  await expect(thumbs(page)).toHaveCount(0);
});

test('태그와 촬영 정보 조회가 끊기면 실패를 알리고 같은 창에서 다시 읽는다', async ({ page }) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '사진 정보 조회',
    task: 'classification',
  });
  await upload(id, [{ name: '외관.png', buffer: blobPhoto(1).buffer }]);
  await page.goto(`/p/${id}/data?q=외관`);
  const endpoint = '**/photo-organize/summary';
  await page.route(endpoint, (route) => route.abort('connectionfailed'));
  await bar(page).getByRole('button', { name: '맞는 사진 1장에 태그·정보 지정…' }).click();
  const info = drawer(page);
  await expect(info.getByRole('alert')).toContainText('태그와 촬영 정보를 불러오지 못했습니다.');
  await expect(info).not.toContainText('불러오는 중');
  await page.unroute(endpoint);
  await info.getByRole('button', { name: '다시 시도' }).click();
  await expect(info).toContainText('조건에 맞는 사진 1장');
  await expect(info.getByRole('alert')).toHaveCount(0);
  await expect(info.getByLabel('붙일 태그')).toBeEditable();
});

test('저장한 시점을 다시 비교하다 연결이 끊기면 지난 수를 숨기고 같은 자리에서 다시 센다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '저장한 시점 다시 읽기',
    task: 'classification',
  });
  const root = `/projects/${id}`;
  await upload(id, [{ name: '한장.png', buffer: blobPhoto(1).buffer }]);
  const snap = await api<{ id: string }>(`${root}/snapshots`, { name: '작업 전' });
  await page.goto(`/p/${id}/data`);
  await expect(thumbs(page)).toHaveCount(1);
  await page.route('**/snapshots', (route) => route.abort('connectionfailed'));
  await openTool(page, '자료 시점 저장');
  const panel = drawer(page);
  await expect(panel.getByRole('alert')).toHaveText('저장한 시점 목록을 불러오지 못했습니다.');
  await page.unroute('**/snapshots');
  await panel.getByRole('button', { name: '다시 시도' }).click();
  const compare = panel.getByRole('button', { name: '지금과 비교' });
  const count = panel.locator('.snapshot-counts div', { hasText: '추가된 사진' });
  await compare.click();
  await expect(count).toContainText('0장');
  await panel.getByRole('button', { name: '비교 닫기' }).click();
  await upload(id, [{ name: '두번째.png', buffer: blobPhoto(2).buffer }]);
  const endpoint = `**/snapshots/${snap.id}`;
  let release!: () => void;
  const hold = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route(endpoint, async (route) => {
    await hold;
    await route.abort('connectionfailed');
  });
  try {
    await compare.click();
    await expect(panel.getByRole('status')).toHaveText('비교하는 중…');
    await expect(count).toHaveCount(0);
  } finally {
    release();
  }
  await expect(panel.getByRole('alert')).toHaveText('지금 사진과 비교하지 못했습니다.');
  await expect(count).toHaveCount(0);
  await expect(panel.getByRole('button', { name: '추가된 사진 보기' })).toHaveCount(0);
  await page.unrouteAll({ behavior: 'wait' });
  await panel.getByRole('button', { name: '다시 시도' }).click();
  await expect(count).toContainText('1장');
  await panel.getByRole('button', { name: '추가된 사진 보기' }).click();
  await expect(thumbs(page)).toHaveAccessibleName('두번째.png');
});

test('다음 이름을 입력하는 순간부터 이전 사진에 일괄 작업을 할 수 없다', async ({ page }) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '사진 찾기',
    task: 'classification',
  });
  await upload(id, [
    { name: '외관-일.png', buffer: blobPhoto(1).buffer },
    { name: '외관-이.png', buffer: blobPhoto(2).buffer },
  ]);
  await page.clock.install();
  await page.goto(`/p/${id}/data?q=외관`);
  const bulk = bar(page).getByRole('button', { name: /맞는 사진/ });
  await expect(status(page)).toHaveText('조건에 맞는 사진 2장 · 전체 2장');
  await expect(bulk.first()).toBeVisible();
  await expect(thumbs(page)).toHaveCount(2);
  // 입력 지연이 끝나기 전의 상태를 고정한다.
  await page.clock.pauseAt(new Date((await page.evaluate(() => Date.now())) + 1000));
  const input = bar(page).getByLabel('사진 이름 검색');
  await input.fill('없는 사진');
  expect(await bulk.count()).toBe(0);
  expect(await thumbs(page).count()).toBe(0);
  await expect(status(page)).toHaveText('찾는 중…');
  await page.clock.resume();
  await expect(status(page)).toHaveText('조건에 맞는 사진 0장 · 전체 2장');
  await input.fill('외관-이');
  await expect(status(page)).toHaveText('조건에 맞는 사진 1장 · 전체 2장');
  await expect(thumbs(page)).toHaveAccessibleName('외관-이.png');
  await expect(bar(page).getByRole('button', { name: '맞는 사진 1장 제외…' })).toBeVisible();
});

test('날짜 일부를 지우거나 기간을 거꾸로 넣어도 일괄 변경 대상이 넓어지지 않는다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '사진 날짜 조건',
    task: 'classification',
  });
  await upload(
    id,
    [1, 2].map((i) => ({ name: `표면-${i}.png`, buffer: blobPhoto(i).buffer })),
  );
  // 촬영일 칸은 촬영일이 있는 사진이 있을 때만 나온다
  const { items } = await api<Listed>(`/projects/${id}/photos`);
  await api(`/projects/${id}/photo-organize/apply`, {
    selection: { ids: [items[0]!.id] },
    taken: { mode: 'set', value: '1999-01-01' },
  });
  await page.goto(`/p/${id}/data`);
  await expect(thumbs(page)).toHaveCount(2);
  await openFind(page);
  const region = bar(page);
  await region.getByRole('button', { name: '조건 더 보기' }).click();
  const from = region.getByLabel('가져온 날짜 시작');
  const to = region.getByLabel('가져온 날짜 끝');
  const alert = region.getByRole('alert');
  const bulk = region.getByRole('button', { name: /맞는 사진/ });
  await from.fill('2001-01-01');
  await expect(status(page)).toHaveText('조건에 맞는 사진 2장 · 전체 2장');
  await expect(bulk.first()).toBeVisible();
  await to.fill('2001-01-02');
  await expect(status(page)).toHaveText('조건에 맞는 사진 0장 · 전체 2장');
  const applied = page.url();
  await to.press('Backspace');
  await expect(alert).toContainText('가져온 날짜 끝');
  await expect(to).toHaveAttribute('aria-invalid', 'true');
  await expect(status(page)).toHaveCount(0);
  await expect(bulk).toHaveCount(0);
  await expect(thumbs(page)).toHaveCount(0);
  await expect(page).toHaveURL(applied);
  await to.fill('2001-02-29');
  await expect(alert).toContainText('yyyy-mm-dd');
  await expect(bulk).toHaveCount(0);
  await to.fill('2000-12-31');
  await expect(alert).toContainText('가져온 날짜의 시작일');
  await expect(thumbs(page)).toHaveCount(0);
  await expect(status(page)).toHaveCount(0);
  await to.fill('2001-01-01');
  await expect(alert).toHaveCount(0);
  await expect(status(page)).toHaveText('조건에 맞는 사진 0장 · 전체 2장');
  await to.clear();
  await expect(status(page)).toHaveText('조건에 맞는 사진 2장 · 전체 2장');
  const taken = region.getByLabel('촬영일 시작');
  await expect(taken).toHaveAttribute('placeholder', 'yyyy-mm-dd');
  await taken.pressSequentially('2000-02-29');
  await expect(taken).toBeFocused();
  await expect(status(page)).toHaveText('조건에 맞는 사진 0장 · 전체 2장');
  await region.getByLabel('촬영일 끝').fill('2000-02-28');
  await expect(alert).toContainText('촬영일의 시작일');
  await expect(status(page)).toHaveCount(0);
  await region.getByLabel('촬영일 끝').fill('2000-02-29');
  await region.getByRole('button', { name: '촬영일 끝 달력 열기' }).click();
  await page.keyboard.press('ArrowRight');
  await page.keyboard.press('Enter');
  await expect(region.getByLabel('촬영일 끝')).toHaveValue('2000-03-01');
  await expect(page).toHaveURL(/to=2000-03-01/);
  await page.goto(`/p/${id}/data?added-from=2001-01-01&added-to=2001--02`);
  await expect(alert).toContainText('가져온 날짜 끝');
  await expect(to).toHaveValue('2001--02');
  await expect(bulk).toHaveCount(0);
  await expect(thumbs(page)).toHaveCount(0);
  await region.getByRole('button', { name: '조건 지우기' }).click();
  await expect(alert).toHaveCount(0);
  await expect(taken).toHaveValue('');
  await expect(to).toHaveValue('');
  await expect(thumbs(page)).toHaveCount(2);
});

for (const task of ['classification', 'anomaly', 'detection', 'segmentation']) {
  test(`사진 바로 열기 · ${task}에서 다른 사진을 대신 열거나 다른 사진의 이름표를 바꾸지 않는다`, async ({
    page,
  }) => {
    const { id } = await api<{ id: string }>('/projects', { name: '사진 바로 열기', task });
    const board = task === 'classification' || task === 'anomaly';
    const size = board ? 68 : 4;
    await upload(
      id,
      Array.from({ length: size }, (_, i) => {
        const name = !board && i === size - 2 ? '표면'.repeat(33) + '-02.png' : `표면-${i}.png`;
        const path = (i === 0 ? '불량/' : '양품/') + name;
        return {
          name,
          ...(task === 'classification' ? { path } : {}),
          buffer: blobPhoto(i + 1).buffer,
        };
      }),
    );
    const photos = () => api<Listed>(`/projects/${id}/photos`);
    const { items } = await photos();
    expect(items).toHaveLength(size);
    const photo = items.at(-2)!;
    const link = `/p/${id}/data?photo=`;
    await page.goto(link + photo.id);
    if (board) {
      await expect(drawer(page).locator('.lb-title')).toContainText(photo.name);
      if (task === 'classification') {
        await drawer(page).getByRole('button', { name: '불량으로 이동' }).click();
        await expect
          .poll(async () =>
            (await photos()).items.filter((row) => row.label === '불량').map((row) => row.id),
          )
          .toEqual([items[0]!.id, photo.id]);
      }
      await page.keyboard.press('Escape');
      await expect(drawer(page)).toHaveCount(0);
      await expect(thumbs(page).first()).toBeVisible();
      if (task === 'anomaly') {
        await expect(thumbs(page).first()).toHaveAccessibleName(photo.name);
        await page.getByRole('button', { name: /^\d+장 더 보기/ }).click();
        await expect(thumbs(page)).toHaveCount(size);
        await expect(thumbs(page).first()).toHaveAccessibleName(photo.name);
      }
    } else {
      const current = page.locator('.strip .thumb[aria-current="true"]');
      await expect(current).toHaveAccessibleName(photo.name);
      const file = page.locator('.editor-file');
      await expect(file).toHaveText(photo.name);
      await expect(file).toHaveAttribute('title', photo.name);
      for (const width of [1366, 820]) {
        await page.setViewportSize({ width, height: 768 });
        await expect(file).toBeInViewport({ ratio: 1 });
        const heading = (await page.getByRole('heading', { level: 1 }).boundingBox())!;
        const bounds = (await file.boundingBox())!;
        expect(bounds.width).toBeGreaterThan(120);
        expect(bounds.y + bounds.height / 2).toBeGreaterThan(heading.y);
        expect(bounds.y + bounds.height / 2).toBeLessThan(heading.y + heading.height);
        expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
          width,
        );
      }
      await page.setViewportSize({ width: 1366, height: 768 });
      await page.locator('.strip .thumb').first().click();
      await expect(current).toHaveAccessibleName(items[0]!.name);
      await expect(file).toHaveText(items[0]!.name);
    }
    await page.goto(link + 'p_' + '0'.repeat(32));
    await expect(page.getByRole('alert')).toContainText('요청한 사진을 찾을 수 없습니다.');
    await expect(page.locator('.strip .thumb,.lightbox')).toHaveCount(0);
    await page.getByRole('alert').getByRole('link', { name: '프로젝트 사진 전체 보기' }).click();
    await expect(page.getByRole('alert')).toHaveCount(0);
    await expect((board ? thumbs(page) : page.locator('.strip .thumb')).first()).toBeVisible();
  });
}

test('분류 프로젝트: 묶음·이름·태그로 찾고, CSV와 저장한 시점을 거쳐도 학습 자료는 그대로다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '자료 정리',
    task: 'classification',
    variant: 'goodbad',
  });
  const root = `/projects/${id}`;
  await upload(id, [
    { name: 'part-a1.png', path: '양품/part-a1.png', buffer: detectionImage(1, false).buffer },
    {
      name: 'part-a2-표면.png',
      path: '양품/part-a2-표면.png',
      buffer: detectionImage(2, false).buffer,
    },
    { name: 'part-b1.png', path: '불량/part-b1.png', buffer: detectionImage(3, true).buffer },
  ]);
  await upload(id, [
    { name: 'line2-c1.png', path: '양품/line2-c1.png', buffer: detectionImage(4, false).buffer },
    { name: 'line2-c2.png', path: '불량/line2-c2.png', buffer: detectionImage(5, true).buffer },
  ]);
  const before = await api<Listed>(`${root}/photos`);

  await page.goto(`/p/${id}/data`);
  await expect(thumbs(page)).toHaveCount(5);

  // 사진 추가 한 번에 들어온 사진들을 고른다
  await openFind(page);
  await bar(page).getByRole('button', { name: '조건 더 보기' }).click();
  const batch = pick(page, '가져온 묶음');
  await expect(batch.locator('option')).toHaveCount(3);
  await batch.selectOption({ index: 2 });
  await expect(status(page)).toHaveText(/^조건에 맞는 사진 [23]장 · 전체 5장$/);
  await bar(page).getByRole('button', { name: '조건 지우기' }).click();

  // PNG에는 촬영 정보가 없다 (더 본 조건은 조건을 지워도 펼쳐져 있다)
  await expect(bar(page).getByRole('button', { name: '조건 접기' })).toBeVisible();
  await pick(page, '촬영 정보 없음').selectOption('camera');
  await expect(status(page)).toHaveText('조건에 맞는 사진 5장 · 전체 5장');
  await bar(page).getByRole('button', { name: '조건 지우기' }).click();

  // 이름 검색 → 맞는 사진 전체에 태그와 LOT
  await bar(page).getByLabel('사진 이름 검색').fill('표면'.normalize('NFD'));
  await expect(status(page)).toHaveText('조건에 맞는 사진 1장 · 전체 5장');
  await expect(thumbs(page)).toHaveCount(1);
  await bar(page).getByLabel('사진 이름 검색').fill('line2');
  await expect(status(page)).toHaveText('조건에 맞는 사진 2장 · 전체 5장');
  await expect(thumbs(page)).toHaveCount(2);
  await expect(
    page.getByText(
      '조건에 맞는 사진만 보입니다. 검색 조건은 학습·검증·시험에 사용할 사진을 바꾸지 않습니다.',
      { exact: true },
    ),
  ).toBeVisible();
  // 조건은 주소에 남아 다시 열어도 같다
  await expect(page).toHaveURL(/[?&]q=line2/);
  await page.reload();
  await expect(bar(page).getByLabel('사진 이름 검색')).toHaveValue('line2');
  await expect(status(page)).toHaveText('조건에 맞는 사진 2장 · 전체 5장');
  await bar(page).getByRole('button', { name: '맞는 사진 2장에 태그·정보 지정…' }).click();
  await drawer(page).getByLabel('붙일 태그').fill('2번 라인');
  await drawer(page).getByRole('button', { name: '추가', exact: true }).click();
  await drawer(page).getByRole('radiogroup', { name: 'LOT' }).getByLabel('지정').check();
  await drawer(page).getByLabel('LOT 값').fill('시험-2');
  await drawer(page).getByRole('button', { name: '적용' }).click();
  await expect(page.getByText('사진 2장의 태그와 촬영 정보를 바꿨습니다.')).toBeVisible();
  await bar(page).getByRole('button', { name: '조건 지우기' }).click();
  await pick(page, '태그').selectOption('2번 라인');
  await expect(status(page)).toHaveText('조건에 맞는 사진 2장 · 전체 5장');
  await bar(page).getByRole('button', { name: '조건 지우기' }).click();

  // 자료 시점을 저장한다
  await openTool(page, '자료 시점 저장');
  await drawer(page).getByLabel('시점 이름').fill('검토 전');
  await drawer(page).getByRole('button', { name: '자료 시점 저장' }).click();
  await expect(page.getByText('자료 시점 ‘검토 전’을 저장했습니다.')).toBeVisible();
  await page.keyboard.press('Escape');

  // CSV로 촬영 정보를 불러온다 (태그·정보만 바뀐다)
  await openTool(page, '촬영 정보 불러오기(CSV)');
  const csv =
    '파일,카메라,촬영일\npart-a1.png,시험 카메라,2026-12-01 10:00\nnone.png,시험 카메라,\n';
  await drawer(page)
    .locator('input[type="file"]')
    .setInputFiles({ name: 'info.csv', mimeType: 'text/csv', buffer: Buffer.from(csv, 'utf8') });
  await drawer(page).getByRole('button', { name: '미리 보기' }).click();
  await expect(drawer(page)).toContainText('2줄 중 1줄이 사진과 맞습니다.');
  await expect(drawer(page)).toContainText('이 이름의 사진이 없습니다');
  await drawer(page).getByRole('button', { name: '1장에 적용' }).click();
  await expect(page.getByText('사진 1장에 촬영 정보를 적용했습니다.')).toBeVisible();
  await page.keyboard.press('Escape');

  // 기존 태그 조건에 맞지 않는 사진 한 장도 저장한 시점의 전체 비교에 들어 있다.
  await pick(page, '태그').selectOption('2번 라인');
  await expect(status(page)).toHaveText('조건에 맞는 사진 2장 · 전체 5장');
  await openTool(page, '자료 시점 저장');
  await drawer(page).getByRole('button', { name: '지금과 비교' }).click();
  await expect(drawer(page).getByRole('button', { name: '이름표 수정 보기' })).toBeDisabled();
  await drawer(page).getByRole('button', { name: '태그·촬영 정보 변경 보기' }).click();
  await expect(status(page)).toHaveText('조건에 맞는 사진 1장 · 전체 5장');
  await expect(thumbs(page)).toHaveAccessibleName('part-a1.png');
  await expect(page).toHaveURL(/[?&]scope=infoChanged/);
  await page.reload();
  await expect(thumbs(page)).toHaveAccessibleName('part-a1.png');
  await expect(pick(page, '태그')).toHaveValue('');
  await bar(page).getByRole('button', { name: '조건 지우기' }).click();
  await expect(thumbs(page)).toHaveCount(5);

  // 촬영 정보만 변경한 사진과 다른 사진을 옮긴다.
  await page
    .locator('[id="bin-l:양품"]')
    .getByRole('button', { name: 'line2-c1.png', exact: true })
    .click();
  await page.getByRole('button', { name: '→ 불량' }).click();
  await expect(page.getByText('이름표 변경 완료 · 불량 · 사진 1장')).toBeVisible();

  await openTool(page, '자료 시점 저장');
  await drawer(page).getByRole('button', { name: '지금과 비교' }).click();
  const counts = drawer(page).locator('.snapshot-counts');
  await expect(counts.locator('div', { hasText: '이름표를 수정한 사진' })).toContainText('1장');
  await expect(counts.locator('div', { hasText: '태그·촬영 정보만 바뀐 사진' })).toContainText(
    '1장',
  );
  await drawer(page).getByRole('button', { name: '이름표 수정 보기' }).click();
  await expect(status(page)).toHaveText('조건에 맞는 사진 1장 · 전체 5장');

  await expect(thumbs(page)).toHaveAccessibleName('line2-c1.png');

  // 정리는 사진 목록과 이름표에 손대지 않는다 (옮긴 1장만 다르다)
  const after = await api<Listed>(`${root}/photos`);
  expect(after.items.map((p) => p.id).sort()).toEqual(before.items.map((p) => p.id).sort());
  const moved = after.items.filter(
    (p) => before.items.find((b) => b.id === p.id)?.label !== p.label,
  );
  expect(moved).toHaveLength(1);

  // 검색 응답에도 같은 숫자
  const found = await api<{ matched: number; total: number }>(`${root}/photo-search`, {
    filter: { tags: ['2번 라인'], lot: '시험-2' },
    limit: 0,
  });
  expect(found).toMatchObject({ matched: 2, total: 5 });
});

test('위치 프로젝트: 편집기 옆에서 지금 사진의 태그와 촬영 정보를 보고 바꾼다', async ({
  page,
}) => {
  const { id } = await seedDetection('자료 정리 위치', 12, 6);
  await page.goto(`/p/${id}/data`);
  const strip = page.getByRole('group', { name: '지금 사진의 태그와 촬영 정보' });
  await expect(strip).toContainText('태그와 촬영 정보가 없습니다.');
  await strip.getByRole('button', { name: '태그·정보…' }).click();
  await expect(drawer(page)).toContainText('지금 사진 1장');
  await drawer(page).getByLabel('붙일 태그').fill('재검토');
  await drawer(page).getByRole('button', { name: '추가', exact: true }).click();
  await drawer(page).getByRole('button', { name: '적용' }).click();
  await expect(page.getByText('사진 1장의 태그와 촬영 정보를 바꿨습니다.')).toBeVisible();
  await expect(strip).toContainText('태그 재검토');

  // 박스 편집기에서는 조건이 없는 동안 막대가 `사진 찾기` 단추 뒤에 접혀 있다
  await expect(bar(page)).toHaveCount(0);
  await page.getByRole('button', { name: '사진 찾기' }).click();
  await pick(page, '태그').selectOption('재검토');
  await expect(status(page)).toHaveText('조건에 맞는 사진 1장 · 전체 12장');
  const note = page.locator('.strip-organize');
  await expect(note).toContainText('조건에 맞는 사진 1장만 보입니다.');
  await note.getByRole('button', { name: '조건 지우기' }).click();
  await expect(bar(page).getByRole('status')).toHaveCount(0);
});

test('접수를 확인하는 동안 앞에서 저장한 시점의 완료 알림과 겹치지 않는다', async ({ page }) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '접수 확인',
    task: 'classification',
  });
  await upload(id, [{ name: '한장.png', buffer: blobPhoto(1).buffer }]);
  await page.goto(`/p/${id}/data`);
  await expect(thumbs(page)).toHaveCount(1);
  await openTool(page, '자료 시점 저장');
  const save = async (name: string) => {
    await drawer(page).getByLabel('시점 이름').fill(name);
    await drawer(page).getByRole('button', { name: '자료 시점 저장' }).click();
  };
  await save('검토 전');
  const tray = page.locator('.toasts');
  await expect(tray).toContainText('자료 시점 ‘검토 전’을 저장했습니다.');
  await page.route('**/snapshots', (route) =>
    route.request().method() === 'POST' ? route.abort('connectionreset') : route.continue(),
  );
  await save('검토 후');
  const messages = tray.locator('.toast[data-over-photo]');
  await expect(messages).toHaveCount(2);
  await expect(tray).toContainText('시작되었는지 확인하고 있습니다.');
  const [upper, lower] = await messages.evaluateAll((nodes) =>
    nodes.map((node) => node.getBoundingClientRect().toJSON()),
  );
  expect(upper.bottom).toBeLessThanOrEqual(lower.top);
  const edge = await drawer(page).evaluate((el) => el.getBoundingClientRect().left);
  expect(Math.max(upper.right, lower.right)).toBeLessThanOrEqual(edge);
});
