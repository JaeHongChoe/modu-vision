import { expect, test, type Page } from '@playwright/test';
import { api, backend, detectionImage, token, upload, trainFast } from './site-helpers';

async function capture(page: Page, name: string) {
  const folder = process.env.MV_WRITE_CAPTURES;
  if (!folder) return;
  for (const [width, height] of [
    [1366, 768],
    [1920, 1080],
  ] as const) {
    await page.setViewportSize({ width, height });
    await page.screenshot({
      path: folder + '/' + name + '-' + width + '.png',
      animations: 'disabled',
    });
  }
}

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

// 현재 버전으로는 이전 적용 기록을 만들 수 없어 첫 조회에만 이전 버전의 기록을 넣는다.
test('다른 창에서 이미 지운 가속 기록을 다시 지우지 않는다', async ({ page }) => {
  test.setTimeout(900_000);
  const { id, root, edit } = await windows(page);
  await upload(
    id,
    Array.from({ length: 20 }, (_, i) => ({
      name: 'a' + i + '.png',
      path: (i < 10 ? '양품/' : '흠/') + 'a' + i + '.png',
      buffer: detectionImage(80 + i, i >= 10).buffer,
    })),
  );
  const model = await trainFast(id);
  const path = '/models/' + model;
  await edit(path + '/active', { reason: '실행 확인' }, 'PUT');
  await page.route(
    '**' + root + path + '/acceleration',
    async (route) => {
      const response = await route.fetch();
      await route.fulfill({
        response,
        json: {
          ...(await response.json()),
          earlierApproval: { runtime: 'openvino', checkId: 'first' },
        },
      });
    },
    { times: 1 },
  );
  await page.goto('/p/' + id + '/operate/model/acceleration');
  await page.getByRole('button', { name: '이전 적용 기록 지우기' }).click();
  await edit(path + '/acceleration', { runtime: null }, 'PUT');
  await page.getByRole('alertdialog').getByRole('button', { name: '지우기' }).click();
  await expect(page.getByText(/가속 적용 기록이 바뀌었습니다/)).toBeVisible();
  await expect(page.getByRole('button', { name: '이전 적용 기록 지우기' })).toHaveCount(0);
  await capture(page, 'acceleration');
});

test('촬영 정보를 고치던 중 다른 창에서 바꾼 값을 먼저 보여 준다', async ({ page }) => {
  const { thumb, edit, photo } = await windows(page);
  await thumb.click();
  await page.locator('[id="bin-l:흠"] button.thumb').click();
  await page.getByRole('button', { name: '선택한 사진 2장의 태그와 촬영 정보 지정' }).click();
  const drawer = page.getByRole('dialog');
  await drawer.getByRole('radiogroup', { name: 'LOT' }).getByLabel('지정').check();
  await drawer.getByLabel('LOT 값').fill('새 값');
  await expect(drawer).toContainText('이미 다른 값이 있는 사진 0장');
  await edit('/photo-organize/apply', {
    selection: { ids: [photo.id] },
    lot: { mode: 'set', value: '먼저 저장' },
  });
  await drawer.getByRole('button', { name: '적용' }).click();
  await expect(drawer).toContainText('촬영 정보가 바뀌었습니다');
  await expect(drawer).toContainText('먼저 저장');
  await expect(drawer).toContainText('이미 다른 값이 있는 사진 1장');
  await capture(page, 'info');
  await drawer.getByRole('button', { name: '적용' }).click();
  await expect(drawer).toHaveCount(0);
});

// 단일 사용자 서버에 없는 팀 계정과 배정 응답만 두 창이 공유한다.
test('맡기기 창에서 다른 사람이 맡은 수가 늘면 다시 확인한다', async ({ page }) => {
  const { id, thumb } = await windows(page);
  const other = await page.context().newPage();
  const base = '**/projects/' + id + '/photo-organize/';
  let assigned = 0;
  await page
    .context()
    .route(base + 'people', (r) =>
      r.fulfill({ json: { people: [{ value: 'next', name: '다음 담당자', role: 'labeller' }] } }),
    );
  await page.context().route(base + 'summary', async (r) => {
    const response = await r.fetch();
    await r.fulfill({
      response,
      json: { ...(await response.json()), assignmentCounts: { first: assigned } },
    });
  });
  await page.context().route(base + 'assign*', async (r) => {
    if (r.request().postDataJSON().person === 'first') assigned = 1;
    else if (r.request().postDataJSON().expectedAssigned !== assigned)
      return r.fulfill({
        status: 409,
        json: { code: 'assignment_increased', message: '이미 맡은 사람이 있는 사진이 늘었습니다.' },
      });
    await r.fulfill({ json: { photos: 1, previous: [] } });
  });
  await other.goto('/p/' + id + '/data');
  await page.reload();
  await thumb.click();
  await page.getByRole('button', { name: '선택한 사진 1장을 라벨러에게 맡기기' }).click();
  const dialog = page.getByRole('dialog');
  await dialog.getByRole('combobox').selectOption('next');
  await expect(dialog).toContainText('다른 사람이 맡은 사진 0장');
  await other.evaluate(async (id) => {
    await fetch('/api/v2/projects/' + id + '/photo-organize/assign', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ person: 'first' }),
    });
  }, id);
  await dialog.getByRole('button', { name: '맡기기' }).click();
  await expect(dialog).toContainText('다른 사람이 맡은 사진 1장');
  await capture(page, 'assignment');
  await dialog.getByRole('button', { name: '맡기기' }).click();
  await expect(dialog).toHaveCount(0);
});

test('CSV를 미리 본 뒤 다른 창에서 바꾼 값은 새 미리 보기로 확인한다', async ({ page }) => {
  const { edit, photo } = await windows(page);
  await page.locator('#main').getByRole('button', { name: '도구', exact: true }).click();
  await page.getByRole('menuitem', { name: '촬영 정보 불러오기(CSV)' }).click();
  const dialog = page.getByRole('dialog');
  await dialog.locator('input[type="file"]').setInputFiles({
    name: 'a.csv',
    mimeType: 'text/csv',
    buffer: Buffer.from('파일,카메라\n0.png,new\n'),
  });
  await dialog.getByRole('button', { name: '미리 보기' }).click();
  await expect(dialog).toContainText('이미 다른 값이 있는 사진 0장');
  await edit('/photo-organize/apply', {
    selection: { ids: [photo.id] },
    camera: { mode: 'set', value: 'other' },
  });
  await dialog.getByRole('button', { name: '1장에 적용' }).click();
  await expect(dialog).toContainText('새 미리보기를 확인하십시오');
  await expect(dialog).toContainText('이미 다른 값이 있는 사진 1장');
  await capture(page, 'csv');
  await dialog.getByRole('button', { name: '1장에 적용' }).click();
  await expect(page.getByText('사진 1장에 촬영 정보를 적용했습니다.')).toBeVisible();
});
