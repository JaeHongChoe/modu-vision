import { expect, test, type Page } from '@playwright/test';
import { join } from 'node:path';
import { partImage } from './images';
import { api, call, trainFast, until, upload } from './site-helpers';

// 오늘 화면 이어하기의 한 줄: 다음 할 일 옆의 비운영 검사 표시와 작은 사진 칸.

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

test('비운영 검사 표시는 그 검사를 여는 다음 할 일 옆에 있고, 운영 모델을 지정하면 없어진다', async ({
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
  await expect(row.locator('.next')).toContainText(mark);
  await expect(row.locator('.next')).toContainText('다음: 확인 대기 사진 확인');
  await expect(row.locator('.nm')).toHaveText(name);
  await look(page, 'start-trial-mark');

  await api(`${base}/models/${model}/active`, { reason: '비운영 표시 확인' }, 'PUT');
  const designated = await resumeRow(page, name);
  await expect(designated.locator('.next')).toContainText('다음:');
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
      return route.fulfill({ status: 503, json: { code: 'project_unavailable' } });
    },
  );
  const broken = await resumeRow(page, name);
  await expect.poll(() => refused).toBeGreaterThan(0);
  await expect(broken.locator('.mini img')).toHaveCount(0);
  const left = await broken.locator('.mini').boundingBox();
  expect([left?.width, left?.height]).toEqual([size?.width, size?.height]);
  await look(page, 'start-no-picture');
});
