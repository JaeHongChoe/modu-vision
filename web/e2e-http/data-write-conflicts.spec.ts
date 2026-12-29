import { expect, test, type Page } from '@playwright/test';
import { api, backend, detectionImage, token, upload } from './site-helpers';

async function windows(page: Page) {
  const name = '자료 확인 ' + Date.now();
  const { id } = await api<{ id: string }>('/projects', { name, task: 'classification' });
  await upload(
    id,
    ['양품', '흠'].map((label, i) => ({
      name: i + '.png',
      path: label + '/' + i + '.png',
      buffer: detectionImage(i + 1, !!i).buffer,
    })),
  );
  const root = '/projects/' + id;
  await api(root, { normalLabel: '양품' }, 'PATCH');
  const other = await page.context().newPage();
  await other.goto('/p/' + id + '/data');
  await page.goto('/p/' + id + '/data');
  const thumb = page.locator('[id="bin-l:양품"] button.thumb');
  await expect(thumb).toBeVisible();
  const edit = async (path: string, data: object, method = 'POST') => {
    const url = backend() + '/api/v2' + root + path;
    const headers: Record<string, string> = { 'X-Vision-Token': token() };
    if ('normalLabel' in data)
      headers['If-Match'] = (await other.request.get(url, { headers })).headers().etag!;
    const result = await other.request.fetch(url, { method, headers, data });
    expect(result.ok(), await result.text()).toBeTruthy();
  };
  const { items } = await api<{ items: { id: string; label: string; revision: number }[] }>(
    root + '/photos',
  );
  const photo = items.find((p) => p.label === '양품')!;
  const selected = page.getByRole('region', { name: '선택한 사진' });
  return { id, name, root, edit, thumb, photo, selected };
}

test('삭제 확인 중 다른 창이 고친 사진은 남는다', async ({ page }) => {
  const { edit, thumb, photo, selected } = await windows(page);
  await thumb.click();
  await page.locator('[id="bin-l:흠"] button.thumb').click();
  await selected.getByRole('button', { name: '삭제', exact: true }).click();
  await edit('/photos/' + photo.id, { label: '흠', revision: photo.revision }, 'PATCH');
  await page.getByRole('alertdialog').getByRole('button', { name: '영구 삭제' }).click();
  await expect(page.getByText(/선택한 사진이 달라졌으니/).first()).toBeVisible();
  await expect(page.locator('[id="bin-l:흠"] button.thumb')).toHaveCount(2);
  await expect(selected).toContainText('1장 선택');
});

test('영구 삭제 확인 중 다른 창이 다시 제외한 사진은 남는다', async ({ page }) => {
  const { edit, thumb, photo, selected, root } = await windows(page);
  await thumb.click();
  await selected.getByRole('button', { name: '선택한 사진 1장 제외' }).click();
  await expect(thumb).toHaveCount(0);
  await page.locator('#main').getByRole('button', { name: '도구', exact: true }).click();
  await page.getByRole('menuitem', { name: '제외한 사진' }).click();
  const drawer = page.getByRole('dialog');
  await drawer.getByRole('checkbox').first().check();
  await drawer.getByRole('button', { name: '영구 삭제…' }).click();
  for (const op of ['restore', 'exclude']) await edit('/photos/' + op, { ids: [photo.id] });
  await page.getByRole('alertdialog').getByRole('button', { name: '영구 삭제' }).click();
  await expect(
    drawer.getByRole('alert').filter({ hasText: /제외한 사진이 달라졌으니/ }),
  ).toBeVisible();
  expect((await api<{ total: number }>(root + '/photos/excluded')).total).toBe(1);
});

test('이동 확인 중 목적지가 양품으로 바뀌면 옮기지 않는다', async ({ page }) => {
  const { id, edit, root, selected } = await windows(page);
  await upload(
    id,
    Array.from({ length: 10 }, (_, i) => ({
      name: '추가' + i + '.png',
      path: '양품/추가' + i + '.png',
      buffer: detectionImage(10 + i, false).buffer,
    })),
  );
  await page.reload();
  await page.getByRole('button', { name: "'양품' 칸 사진 전체 선택" }).click();
  await selected.getByRole('button', { name: '→ 흠' }).click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog).toBeVisible();
  await edit('', { normalLabel: '흠' }, 'PATCH');
  await dialog.getByRole('button', { name: '옮기기', exact: true }).click();
  await expect(page.getByText(/양품 지정이 바뀌었으니/).first()).toBeVisible();
  const { items } = await api<{ items: { label: string }[] }>(root + '/photos');
  expect(items.filter((p) => p.label === '흠')).toHaveLength(1);
});

test('삭제 확인 중 바뀐 프로젝트 이름과 수량을 다시 보여 준다', async ({ page }) => {
  const { name, edit } = await windows(page);
  await page.goto('/');
  await page.getByRole('button', { name: "'" + name + "' 더보기" }).click();
  await page.getByRole('menuitem', { name: '삭제' }).click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog).toContainText('사진 2장과 학습 모델 0개');
  await edit('', { name: name + ' 변경' }, 'PATCH');
  await dialog.getByRole('button', { name: '영구 삭제' }).click();
  await expect(dialog).toContainText(name + ' 변경');
});

test('크기를 적는 동안 다시 읽어도 입력을 시작한 값으로 비교하고 거절 뒤에만 새 값으로 보낸다', async ({
  page,
}) => {
  const { id, root, edit } = await windows(page);
  // While measurements are still being calculated, the page periodically refreshes this card.
  await page.route('**/smallest-defect', async (route) => {
    if (route.request().method() !== 'GET') return route.continue();
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...(await response.json()), complete: false } });
  });
  await page.goto('/p/' + id + '/settings');
  const card = page.locator('#smallest-defect');
  const input = card.getByLabel('크기(원본 사진의 픽셀)');
  await input.fill('16');
  await edit('/smallest-defect', { pixels: 8 }, 'PUT');
  await page.waitForResponse(
    async (r) => r.url().endsWith('/smallest-defect') && (await r.json()).stated === 8,
  );
  await expect(input).toHaveValue('16');
  const save = card.getByRole('button', { name: '저장' });
  await save.click();
  await expect(card.getByRole('alert')).toContainText('현재 크기는 8픽셀입니다.');
  await expect(input).toHaveValue('16');
  await save.click();
  await expect
    .poll(async () => (await api<{ stated: number }>(root + '/smallest-defect')).stated)
    .toBe(16);
});
