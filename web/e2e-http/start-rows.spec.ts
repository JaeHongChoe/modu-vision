import { expect, test, type Page } from '@playwright/test';
import { join } from 'node:path';
import { partImage } from './images';
import { api, call, trainFast, until, upload } from './site-helpers';

// 오늘 화면 이어하기의 한 줄: 확인 목록에 있는 프로젝트의 다음 할 일과 작은 사진 칸.

/** MV_CAPTURE_DIR가 있으면 저장소 밖에 두 크기로 화면을 남긴다 (검토용) */
async function look(page: Page, name: string) {
  const dir = process.env.MV_CAPTURE_DIR;
  if (!dir) return;
  for (const [width, height] of [
    [1366, 768],
    [1920, 1080],
  ] as const) {
    await page.setViewportSize({ width, height });
    await page.screenshot({ path: join(dir, `${name}-${width}.png`) });
  }
}

/** 오늘을 새로 열어 그 프로젝트의 이어하기 줄을 돌려준다. 프로젝트가 많으면 이름으로 찾는다. */
async function resumeRow(page: Page, name: string) {
  await page.goto('/');
  const resume = page.getByRole('region', { name: '이어하기' });
  await expect(resume).toHaveAttribute('aria-busy', 'false');
  const search = resume.getByRole('searchbox', { name: '이름으로 찾기' });
  if (await search.count()) await search.fill(name);
  const row = resume.locator('.recent-row', { hasText: name });
  await expect(row).toHaveCount(1);
  return row;
}

test('비운영 검사 표시는 그 검사를 여는 확인 목록의 줄에 있고, 이어하기는 같은 검사를 다시 권하지 않는다', async ({
  page,
}) => {
  test.setTimeout(600_000);
  const name = '비운영 표시 자리 ' + Date.now().toString(36);
  const { id } = await api<{ id: string }>('/projects', {
    name,
    task: 'classification',
    normalLabel: '양품',
  });
  const base = `/projects/${id}`;
  await upload(
    id,
    Array.from({ length: 20 }, (_, i) => ({
      name: i + '.png',
      path: (i < 10 ? '양품' : '불량') + '/' + i + '.png',
      buffer: partImage(i + 10, i >= 10),
    })),
  );
  const model = await trainFast(id);
  const form = new FormData();
  for (let i = 0; i < 4; i++)
    form.append('files', new Blob([new Uint8Array(partImage(900 + i, i % 2 === 0))]), `r${i}.png`);
  const start = await call<{ id: string }>(`${base}/models/${model}/inspections/upload`, {
    method: 'POST',
    body: form,
  });
  expect(start.status).toBeLessThan(300);
  await until(
    '검사',
    () => api<{ processed: number; state: string }>(`${base}/inspections/${start.body.id}`),
    (r) => r.processed === 4 && r.state !== 'running' && r.state !== 'accepted',
  );

  const mark = '비운영 검사 · 현장 판정 아님';
  const row = await resumeRow(page, name);
  // 위 확인 목록이 그 검사를 이미 권하므로 이어하기는 검사를 한 번 더 권하지 않는다
  const waiting = page.locator('.queue-row', { hasText: name });
  // 비운영 검사의 줄은 운영의 줄 뒤에 있다. 목록은 처음에 다섯 줄만 보인다.
  const all = page
    .locator('section[aria-labelledby="home-review"]')
    .getByRole('button', { name: /목록 모두 보기 \(\d+개\)$/ });
  if (await all.count()) await all.click();
  await expect(waiting).toHaveCount(1);
  await expect(waiting).toContainText(mark);
  await expect(row.locator('.next')).toHaveText('프로젝트 열기');
  await expect(row.locator('.nm')).toHaveText(name);
  await look(page, 'start-trial-mark');

  await api(`${base}/models/${model}/active`, { reason: '비운영 표시 확인' }, 'PUT');
  const designated = await resumeRow(page, name);
  await expect(designated.locator('.next')).toHaveText('프로젝트 열기');
  await expect(designated).not.toContainText(mark);
  await look(page, 'start-trial-designated');
});

test('작은 사진을 받지 못한 줄에는 깨진 그림 대신 빈 사진 칸이 남는다', async ({ page }) => {
  const name = '작은 사진 없음 ' + Date.now().toString(36);
  const { id } = await api<{ id: string }>('/projects', { name, task: 'classification' });
  await upload(id, [{ name: 'one.png', buffer: partImage(41, false) }]);
  const listed = await api<{ items: { id: string; coverUrl: string | null }[] }>('/projects');
  const cover = listed.items.find((p) => p.id === id)!.coverUrl!;
  expect(cover).toBeTruthy();

  const row = await resumeRow(page, name);
  const picture = row.locator('.mini img');
  await expect
    .poll(() => picture.evaluate((el: HTMLImageElement) => el.naturalWidth))
    .toBeGreaterThan(0);
  const size = await row.locator('.mini').boundingBox();

  let refused = 0;
  await page.route(
    (url) => url.pathname === new URL(cover, 'http://localhost').pathname,
    (route) => {
      refused++;
      if (refused > 1) return route.continue();
      return route.fulfill({ status: 503, json: { code: 'project_unavailable' } });
    },
  );
  const broken = await resumeRow(page, name);
  await expect.poll(() => refused).toBeGreaterThan(0);
  await expect(broken.locator('.mini img')).toHaveCount(0);
  const left = await broken.locator('.mini').boundingBox();
  expect([left?.width, left?.height]).toEqual([size?.width, size?.height]);
  await look(page, 'start-no-picture');
  await expect(broken.locator('.mini img')).toBeVisible({ timeout: 8000 });
  await expect
    .poll(() => picture.evaluate((el: HTMLImageElement) => el.naturalWidth))
    .toBeGreaterThan(0);
  expect(refused).toBe(2);
});

test('프로젝트 파일을 잠시 읽지 못해도 열린 설정은 유지하고 다시 시도한다', async ({ page }) => {
  const name = '읽기 복구 ' + Date.now().toString(36);
  const { id } = await api<{ id: string }>('/projects', { name, task: 'classification' });
  // 읽는 동안의 화면도 같은 제목을 쓴다. 첫 읽기를 늦추어 그 제목을 열린 설정으로 잡지 않는지 본다.
  await page.route(
    `**/api/v2/projects/${id}`,
    async (route) => {
      await new Promise((done) => setTimeout(done, 700));
      await route.continue();
    },
    { times: 1 },
  );
  await page.goto(`/p/${id}/settings`);
  const heading = page.getByRole('heading', { level: 1, name: '프로젝트 설정' });
  // 프로젝트 이름은 다 읽은 설정에만 있다
  await expect(page.locator('#main .screen').getByText(name, { exact: true })).toBeVisible();
  await expect(page.locator('#main .screen[aria-busy="true"]')).toHaveCount(0);
  await expect(heading).toBeVisible();
  const original = await heading.elementHandle();
  const path = `**/api/v2/projects/${id}`;
  const message = '지금은 프로젝트 파일을 읽을 수 없습니다. 삭제된 내용은 없습니다.';
  await page.route(path, (route) =>
    route.fulfill({ status: 503, json: { code: 'project_file_unavailable', message } }),
  );
  const warning = page.getByRole('alert').filter({ hasText: message });
  // A request that was on its way before the route stood is answered as usual, and the page asks no second time then.
  await expect(async () => {
    await page.evaluate(() => {
      window.dispatchEvent(new Event('offline'));
      window.dispatchEvent(new Event('online'));
    });
    await expect(warning).toBeVisible({ timeout: 1000 });
  }).toPass({ timeout: 10000 });
  expect(await original.evaluate((element) => element.isConnected)).toBe(true);
  await page.unroute(path);
  await warning.getByRole('button', { name: '다시 시도' }).click();
  await expect(warning).toHaveCount(0);
  await expect(heading).toBeVisible();
});
