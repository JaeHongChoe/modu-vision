import { expect, test, type Page } from '@playwright/test';
import { blobPhoto } from './label-photos';
import { api, upload } from './site-helpers';

type Row = { id: string; name: string; revision: number; duplicateOf?: string; reviewed: boolean };
type Task = 'detection' | 'segmentation';
const listed = (id: string) =>
  api<{ duplicateCount: number; items: Row[] }>(`/projects/${id}/photos`);

/** 같은 사진 copies장과 다른 사진 한 장 */
async function open(page: Page, task: Task, copies = 2) {
  const { id } = await api<{ id: string }>('/projects', { task, name: '중복 대조' });
  await api(`/projects/${id}/labels`, { name: '흠' });
  for (let i = 0; i < copies; i++)
    await upload(id, [{ name: 'part.png', buffer: blobPhoto(7).buffer }]);
  await upload(id, [{ name: 'other.png', buffer: blobPhoto(8).buffer }]);
  await page.addInitScript((p) => localStorage.setItem(`mv.drafts.auto.${p}`, 'off'), id);
  await page.goto(`/p/${id}/data`);
  await expect(page.locator('.strip button.thumb')).toHaveCount(copies + 1);
  return id;
}
const pairs = (page: Page, n: number) =>
  page.getByRole('button', { name: `중복 확인 · ${n}쌍`, exact: true });
const left = (page: Page) => page.getByRole('status').filter({ hasText: /장이 남았습니다/ });
const exclude = (page: Page, name: string) =>
  page.getByRole('dialog', { name: '중복 확인' }).getByRole('button', { name: `‘${name}’ 제외` });

for (const task of ['detection', 'segmentation'] as const)
  test(`${task}: 단추를 누르기 전에는 중복을 따로 읽지 않고, 1366x768에서 편집 칸이 접히지 않는다`, async ({
    page,
  }) => {
    await page.setViewportSize({ width: 1366, height: 768 });
    const reads: string[] = [];
    page.on('request', (r) => {
      if (/duplicate=true|photoId=|\/summary/.test(r.url())) reads.push(r.url());
    });
    await open(page, task);
    await expect(pairs(page, 1)).toBeVisible();
    await expect(page.getByRole('button', { name: '편집 칸 펼치기' })).toHaveCount(0);
    expect(reads.filter((u) => u.includes('duplicate=true'))).toEqual([]);
    await pairs(page, 1).click();
    await expect(exclude(page, 'part-2.png')).toBeEnabled();
    await exclude(page, 'part-2.png').click();
    await expect(left(page)).toContainText('2장 중 1장이 남았습니다');
    // 남은 장수 줄이 한 줄 더 있어도 편집 칸은 펼쳐져 있고 쪽은 아래로 넘치지 않는다.
    await expect(page.getByRole('button', { name: '편집 칸 펼치기' })).toHaveCount(0);
    const over = await page.evaluate(
      () => document.documentElement.scrollHeight - window.innerHeight,
    );
    expect(over).toBeLessThanOrEqual(0);
  });

test('세 장이 같으면 먼저 넣은 사진을 빼도 남은 둘이 한 쌍이고, 되돌리면 센 수도 다시 읽는다', async ({
  page,
}) => {
  const id = await open(page, 'detection', 3);
  await pairs(page, 2).click();
  await exclude(page, 'part.png').click();
  await expect(left(page)).toContainText('3장 중 2장이 남았습니다');
  await expect(pairs(page, 1)).toBeVisible();
  const [first, second] = (await listed(id)).items.filter((p) => /^part/.test(p.name));
  expect(first!.duplicateOf).toBeFalsy();
  expect(second!.duplicateOf).toBe(first!.id);
  await page.locator('.toast').getByRole('button', { name: '되돌리기' }).click();
  await expect(left(page)).toContainText('3장 중 3장이 남았습니다');
  await expect(pairs(page, 2)).toBeVisible();
});

test('대조 창을 연 사이 다른 사람이 박스를 그린 사진은 옛 판으로 제외되지 않는다', async ({
  page,
}) => {
  const id = await open(page, 'detection');
  await pairs(page, 1).click();
  const button = exclude(page, 'part-2.png');
  await expect(button).toBeEnabled();
  const copy = (await listed(id)).items.find((p) => p.duplicateOf)!;
  await api(
    `/projects/${id}/photos/${copy.id}/annotation`,
    {
      boxes: [{ id: 'b', cls: '흠', x: 60, y: 55, w: 40, h: 30 }],
      reviewed: true,
      revision: copy.revision,
    },
    'PUT',
  );
  const answer = page.waitForResponse('**/photos/exclude');
  await button.click();
  expect((await answer).status()).toBe(409);
  await expect(page.locator('body')).not.toContainText('제외했습니다');
  expect((await listed(id)).items.map((p) => p.id)).toContain(copy.id);
});

test('남은 장수를 읽지 못하면 그렇게 말하고, 다시 읽으면 장수를 말한다', async ({ page }) => {
  await open(page, 'segmentation');
  await pairs(page, 1).click();
  let cut = true;
  await page.route('**/photo-organize/summary', (r) =>
    cut ? r.abort('connectionreset') : r.continue(),
  );
  await exclude(page, 'part-2.png').click();
  const said = page.getByRole('status').filter({ hasText: '남은 사진 수를 확인하지 못했습니다' });
  await expect(said).toBeVisible({ timeout: 30_000 });
  cut = false;
  await said.getByRole('button').first().click();
  await expect(left(page)).toContainText('2장 중 1장이 남았습니다');
});

test('DM1 제외의 답을 잃은 사이 다른 사람이 반대쪽을 제외했으면 한 장도 남지 않았다고 알린다', async ({
  page,
}) => {
  const id = await open(page, 'detection');
  const [first] = (await listed(id)).items;
  await pairs(page, 1).click();
  await expect(exclude(page, 'part-2.png')).toBeEnabled();
  await api(`/projects/${id}/photos/exclude`, {
    ids: [first!.id],
    revisions: { [first!.id]: first!.revision },
  });
  let done = false;
  await page.route('**/photos/exclude', async (route) => {
    done = (await route.fetch()).ok();
    await route.abort('connectionreset');
  });
  await exclude(page, 'part-2.png').click();
  await expect.poll(() => done).toBe(true);
  await expect(page.locator('.strip button.thumb')).toHaveCount(1);
  await page.waitForTimeout(3000);
  expect((await listed(id)).items.map((p) => p.name)).toEqual(['other.png']);
  const text = await page.locator('body').innerText();
  expect(text).toMatch(/남은 사진이 0장입니다|남은 사진 수를 확인하지 못했습니다/);
});

test('DM1 제외의 답이 끊겨 남은 수가 0이면 제외한 사진에서 사본을 직접 되돌린다', async ({
  page,
}) => {
  const id = await open(page, 'segmentation');
  const { items } = await listed(id);
  const copy = items.find((p) => p.duplicateOf)!;
  const first = items.find((p) => p.id === copy.duplicateOf)!;
  await pairs(page, 1).click();
  const remove = exclude(page, 'part-2.png');
  await expect(remove).toBeEnabled();
  await api(`/projects/${id}/photos/exclude`, {
    ids: [first.id],
    revisions: { [first.id]: first.revision },
  });
  await page.route('**/photos/exclude', async (route) => {
    expect((await route.fetch()).ok()).toBe(true);
    await route.abort('connectionreset');
  });
  await remove.click();
  const line = page.getByRole('status').filter({ hasText: '남은 사진이 0장입니다' });
  await line.getByRole('button', { name: '제외한 사진' }).click();
  const dialog = page.getByRole('dialog', { name: '제외한 사진' });
  await dialog.getByRole('checkbox', { name: /part-2\.png/ }).check();
  await dialog.getByRole('button', { name: '되돌리기' }).click();
  await expect.poll(async () => (await listed(id)).items.map((p) => p.id)).toContain(copy.id);
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
  await expect(left(page)).toContainText('2장 중 1장이 남았습니다');
});
