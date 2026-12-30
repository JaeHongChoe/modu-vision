import { OPENED } from './opened';
import { expect, test, type Route } from '@playwright/test';
import { api } from './site-helpers';

const warning = '관리자에게 공간 확보를 요청하십시오.';
const full = (route: Route) =>
  route.fulfill({
    status: 507,
    json: { code: 'disk_nearly_full', message: '장치 오류' },
  });
const bare = (route: Route) =>
  route.fulfill({ status: 507, contentType: 'text/plain', body: 'No space' });

test('운영 상태 읽기 중 저장 공간이 차면 진행으로 단정하지 않고 공간 확보 뒤 다시 읽는다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '상태 다시 읽기',
    task: 'classification',
  });
  let blocked = true;
  const readBefore = new Set<string>(),
    readAfter = new Set<string>();
  const pattern = /\/(operations-status|inspections|alert-mail\/failures|reject-safety)(?:\?.*)?$/;
  await page.route(pattern, async (route) => {
    const name = new URL(route.request().url()).pathname;
    if (blocked) {
      readBefore.add(name);
      return name.endsWith('inspections') ? bare(route) : full(route);
    }
    const response = await route.fetch();
    if (response.ok()) readAfter.add(name);
    await route.fulfill({ response });
  });
  await page.goto('/p/' + id + '/operate');
  const alert = page.getByRole('alert').filter({ hasText: warning });
  await expect(alert).toHaveCount(1);
  await expect(alert).toContainText('상태를 확인할 수 없습니다');
  const disk = alert.getByRole('link', { name: '저장 공간 확인 (새 탭)' });
  await expect(disk).toHaveAttribute('href', '/admin/storage?project=' + id);
  await expect(disk).toHaveAttribute('target', '_blank');
  await expect(
    page.getByText(/확인 대기 장수와 실시간 검사 상태를 확인할 수 없습니다/),
  ).toBeVisible();
  await expect(page.getByText(/장치 오류|No space/)).toHaveCount(0);
  expect(readBefore.size).toBe(4);
  await expect(page.getByRole('button', { name: '다시 시도' })).toHaveCount(0);
  await expect(page.getByRole('button', { name: '상태 다시 읽기' })).toHaveCount(1);
  blocked = false;
  await alert.getByRole('button', { name: '상태 다시 읽기' }).click();
  await expect.poll(() => Array.from(readAfter).sort()).toEqual(Array.from(readBefore).sort());
  await expect(alert).toHaveCount(0);
  await expect(page.getByRole('button', { name: '다시 시도' })).toHaveCount(0);
});

test('상태 조회의 507이 본문 없이 와도 공간 부족을 알리고 자동으로 복구한다', async ({ page }) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '상태 자동 복구',
    task: 'classification',
  });
  let blocked = true,
    recovered = false;
  await page.route('**/operations-status', async (route) => {
    if (blocked) return bare(route);
    const response = await route.fetch();
    recovered = response.ok();
    await route.fulfill({ response });
  });
  await page.goto('/p/' + id + '/operate');
  const alert = page.getByRole('alert').filter({ hasText: warning });
  await expect(alert).toBeVisible();
  blocked = false;
  await expect.poll(() => recovered, { timeout: 20000 }).toBe(true);
  await expect(alert).toHaveCount(0);
});

test('관리 정보의 507은 일반 연결 장애와 구별하며 대기열을 현재 상태로 표시하지 않는다', async ({
  page,
}) => {
  for (const [path, endpoint] of [
    ['/admin', 'admin-summary'],
    ['/admin/storage', 'disk-usage'],
    ['/admin/gpus', 'queue'],
    ['/admin/folders', 'inspection-folders'],
  ] as const) {
    const target = '**/server/' + endpoint;
    await page.route(target, full);
    await page.goto(path);
    const alert = page.getByRole('alert').filter({ hasText: warning });
    await expect(alert, path).toBeVisible();
    await expect(alert).toContainText('직접 정리할 수 없으면');
    await expect(alert).toContainText('설치 관리자에게 공간 확보를 요청하십시오.');
    const disk = alert.getByRole('link', { name: '저장 공간 확인 (새 탭)' });
    if (path === '/admin/storage') await expect(disk).toHaveCount(0);
    else await expect(disk).toHaveAttribute('href', '/admin/storage');
    await expect(page.getByRole('button', { name: '다시 시도' }), path).toHaveCount(0);
    await expect(page.getByRole('button', { name: '상태 다시 읽기' }), path).toHaveCount(1);
    if (endpoint === 'queue')
      await expect(page.getByText('지금 실행 중이거나 대기 중인 작업이 없습니다.')).toHaveCount(0);
    await page.unroute(target);
    await alert.getByRole('button', { name: '상태 다시 읽기' }).click();
    await expect(alert).toHaveCount(0);
  }
});

test('설정 저장 거절의 507은 입력을 남기고 임의로 다시 쓰지 않는다', async ({ page }) => {
  let writes = 0;
  await page.route('**/server/gpus', (route) =>
    route.fulfill({
      json: {
        devices: [
          {
            index: 0,
            logicalIndex: 0,
            uuid: 'one',
            name: '연산 장치',
            totalMiB: 8192,
            freeMiB: 8000,
            heldBy: [],
            heldByProjects: {},
            externalProcess: false,
          },
        ],
        training: { state: 'ok', preference: 'auto' },
        settings: {
          maxConcurrentJobs: 2,
          allowedGpuIndices: null,
          gpuCount: 1,
          defaultConcurrency: 1,
        },
      },
    }),
  );
  await page.route('**/server/gpus/settings', (route) => {
    writes++;
    return bare(route);
  });
  await page.goto('/admin/gpus');
  const form = page.locator('[aria-labelledby="gpu-settings"]');
  const limit = form.getByLabel('동시에 돌 학습 수');
  await limit.fill('1');
  await form.getByRole('button', { name: '저장', exact: true }).click();
  await expect(form.getByRole('alert')).toContainText(warning);
  await expect(form.getByRole('alert')).toContainText('직접 정리할 수 없으면');
  await expect(form.getByRole('alert')).toContainText('설치 관리자에게 공간 확보를 요청하십시오.');
  const storage = form.getByRole('link', { name: '저장 공간 확인 (새 탭)' });
  await expect(storage).toHaveAttribute('href', '/admin/storage');
  await expect(storage).toHaveAttribute('target', '_blank');
  await expect(limit).toHaveValue('1');
  await expect(form).not.toContainText('저장했습니다.');
  await expect(page.getByRole('button', { name: '상태 다시 읽기' })).toHaveCount(0);
  expect(writes).toBe(1);
});

test(
  '공간 부족으로 기준을 다시 읽지 못해도 변경 사유는 남기고 저장을 막는다',
  { tag: OPENED },
  async ({ page }) => {
    const { id } = await api<{ id: string }>('/projects', {
      name: '운영 기준 복구',
      task: 'classification',
    });
    await page.clock.install();
    await page.goto('/p/' + id + '/operate#op-pass-criterion');
    const card = page.locator('.card', {
      has: page.getByRole('heading', { name: '자동 합격 기준', exact: true }),
    });
    await card.getByText('최소 불량 사진 수 변경', { exact: true }).click();
    const reason = card.getByLabel('변경 사유');
    const save = card.getByRole('button', { name: '저장', exact: true });
    await card.getByLabel('최소 불량 사진 수').fill('60');
    await reason.fill('표본 추가 필요');
    await expect(save).toBeEnabled();
    await page.route('**/operations-status', full);
    await page.clock.fastForward(16000);
    const pressure = page.getByRole('alert').filter({ hasText: warning });
    await expect(pressure).toBeVisible();
    await expect(save).toBeDisabled();
    await expect(card).toContainText('마지막으로 읽은 기준');
    await page.unroute('**/operations-status');
    await pressure.getByRole('button', { name: '상태 다시 읽기' }).click();
    await expect(save).toBeEnabled();
    await expect(reason).toHaveValue('표본 추가 필요');
    await expect(card.getByLabel('최소 불량 사진 수')).toHaveValue('60');
  },
);

test('추이·사전 학습 파일과 백업의 독립 조회도 저장 공간을 열거나 다시 읽을 수 있다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '상태 확인',
    task: 'classification',
  });
  for (const [path, endpoint, destination] of [
    ['/p/' + id + '/operate/trends', '**/operation-trends?days=30', '/admin/storage?project=' + id],
    ['/admin/pretrained', '**/server/pretrained', '/admin/storage'],
    // 백업은 저장 공간에서 따로 연다.
    ['/admin/storage#backup-title', '**/server/backups', null],
  ] as const) {
    let fail = true;
    const alert = page.getByRole('alert').filter({ hasText: warning });
    const again = page.getByRole('button', { name: '다시 시도', exact: true });
    await page.route(endpoint, (route) => (fail ? route.abort('connectionreset') : bare(route)));
    await page.goto(path);
    await expect(again, path).toBeVisible();
    await expect(alert).toHaveCount(0);
    fail = false;
    await again.click();
    await expect(alert).toHaveCount(1);
    await expect(alert).toContainText('직접 정리할 수 없으면');
    await expect(alert).toContainText('설치 관리자에게 공간 확보를 요청하십시오.');
    const link = alert.getByRole('link', { name: '저장 공간 확인 (새 탭)' });
    if (destination) {
      await expect(link).toHaveAttribute('href', destination);
      const popup = page.context().waitForEvent('page');
      await link.click();
      const storage = await popup;
      await expect(storage.getByRole('heading', { level: 1, name: '저장 공간' })).toBeVisible();
      expect(storage.url()).toMatch(new RegExp('/admin/storage(?:\\?|$)'));
      await storage.close();
    } else await expect(link).toHaveCount(0);
    await page.unroute(endpoint);
    await alert.getByRole('button', { name: '다시 시도' }).click();
    await expect(alert).toHaveCount(0);
    await expect(again).toHaveCount(0);
  }
});

test('관리 요약의 공간 부족은 한 번만 알리고 오늘로 돌아갈 수 있다', async ({ page }) => {
  await page.route('**/server/admin-summary', full);
  await page.goto('/admin');
  await expect(page.getByRole('alert').filter({ hasText: warning })).toBeVisible();
  await expect(page.getByRole('alert')).toHaveCount(1);
  await expect(page.getByText(/관리 요약을 읽지 못했습니다/)).toBeVisible();
  await expect(page.getByRole('button', { name: '상태 다시 읽기' })).toBeVisible();
  const home = page.getByRole('link', { name: '오늘로', exact: true });
  await expect(home).toHaveAttribute('href', '/');
  await home.click();
  await expect(page).toHaveURL('/');
});

test('한 번 끊긴 운영 조회는 함께 읽고 별도 오류는 따로 남긴다', async ({ page }) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '운영 연결 확인',
    task: 'classification',
  });
  const missed = new Set<string>();
  const read = new Set<string>();
  let online = false;
  await page.route(/\/(operations-status|inspections)(?:\?.*)?$/, (route) => {
    const path = route.request().url();
    if (path.includes('archive=deleted'))
      return route.fulfill({ status: 409, json: { code: 'record_file_in_use' } });
    if (online) {
      read.add(path);
      return route.continue();
    }
    missed.add(path);
    return route.abort('connectionreset');
  });
  await page.goto('/p/' + id + '/operate');
  const retry = page.getByRole('alert').filter({ hasText: '서버에 연결하지 못했습니다.' });
  await expect(retry).toHaveCount(1);
  const own = page.getByRole('alert').filter({ hasText: '삭제한 검사의 미처리 내역' });
  await expect(own.getByRole('button')).toBeVisible();
  expect(missed.size).toBeGreaterThanOrEqual(2);
  online = true;
  await retry.getByRole('button', { name: '다시 시도' }).click();
  await expect.poll(() => [...read].sort()).toEqual([...missed].sort());
  await expect(retry).toHaveCount(0);
  await expect(own).toBeVisible();
});
