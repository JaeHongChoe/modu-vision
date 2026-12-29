import { readdirSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test } from '@playwright/test';
import { png } from './images';
import { api } from './site-helpers';

test('모델 자동 정리나 사진 원본을 열면 백업 기록과 사용량이 늦게 도착해도 제목이 보인다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '저장 위치 대조',
    task: 'classification',
  });
  await page.setViewportSize({ width: 2560, height: 1440 });
  for (const [anchor, project] of [
    ['retention-title', id],
    ['originals-title', id],
    ['retention-title', 'missing'],
  ] as const) {
    await page.goto('about:blank');
    let resume!: () => void;
    const held = new Promise<void>((resolve) => {
      resume = resolve;
    });
    for (const path of ['**/server/backups', '**/server/disk-usage']) {
      await page.route(path, async (route) => {
        const response = await route.fetch();
        await held;
        await route.fulfill({ response });
      });
    }
    const heading = page.locator('#' + anchor);
    try {
      await page.goto('/admin/storage?project=' + project + '#' + anchor);
      // 브라우저가 스크롤을 보정하지 않아도, 뒤늦게 펼쳐진 표 아래에서 제목을 찾는다.
      await page.evaluate(() => {
        document.documentElement.style.overflowAnchor = 'none';
      });
      await expect(heading).toBeFocused();
      await expect(heading).toBeInViewport({ ratio: 1 });
    } finally {
      resume();
    }
    await expect(page.locator('[aria-labelledby="disk-server"] table')).toBeVisible();
    await expect(page.locator('[aria-labelledby="backup-title"] .card')).toBeVisible();
    await page.unrouteAll({ behavior: 'wait' });
    await expect(heading).toBeFocused();
    await expect(heading).toBeInViewport({ ratio: 1 });
    await expect
      .poll(() =>
        heading.evaluate((h) => {
          const r = h.getBoundingClientRect();
          return r.top >= 65 && h.contains(document.elementFromPoint(r.left + 4, r.top + 4));
        }),
      )
      .toBe(true);
    if (project === 'missing') {
      const section = page.locator('[aria-labelledby="disk-project"]');
      await expect(section.getByRole('alert')).toContainText('프로젝트를 찾을 수 없습니다');
      await expect(section.getByRole('combobox')).toHaveValue('');
      await expect(section.getByRole('radio')).toHaveCount(0);
    }
  }
});

test('저장 공간은 저장 장치 사용률과 파일 합계를 구분하고 지워진 프로젝트를 자동 선택하지 않는다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '저장 공간 확인',
    task: 'classification',
  });
  await page.route('**/server/disk-usage', async (route) => {
    const res = await route.fetch();
    const report = await res.json();
    delete report.bytes.caches;
    await route.fulfill({ response: res, json: report });
  });
  const req: string[] = [];
  page.on('request', (request) => {
    if (request.url().includes('/projects/missing/')) req.push(request.url());
  });
  await page.goto('/admin/storage?project=missing');
  const server = page.locator('[aria-labelledby="disk-server"]');
  await expect(server).toContainText('저장 장치 사용률');
  await expect(server.getByRole('row', { name: /캐시/ })).toContainText('미확인');
  await expect(server.getByRole('row', { name: /합계/ })).toContainText('미확인');
  const project = page.locator('[aria-labelledby="disk-project"]');
  await expect(project.getByRole('alert')).toContainText('프로젝트를 찾을 수 없습니다');
  await expect(project.getByRole('combobox')).toHaveValue('');
  await expect(project.getByRole('radio')).toHaveCount(0);
  expect(req).toEqual([]);
  await project.getByRole('combobox').selectOption(id);
  await expect(project).toContainText('저장 장치 사용률');
  await expect(project.getByRole('radio', { name: '최근 모델만 남김' })).toBeEnabled();
  await project.getByRole('radio', { name: '최근 모델만 남김' }).check();
  const keep = project.getByLabel('남길 모델 수');
  await keep.fill('2');
  await project.getByRole('button', { name: '저장', exact: true }).click();
  await expect(project).toContainText('저장했습니다.');
  await keep.fill('4');
  await expect(project).not.toContainText('저장했습니다.');
  await expect(project).toContainText('저장하지 않은 변경');
  await expect(project).toContainText('최근 2개');
  await project.getByRole('radio', { name: '자동으로 지우지 않음' }).check();
  await project.getByRole('button', { name: '저장', exact: true }).click();
  await expect(project).toContainText('지금은 자동으로 지우지 않습니다.');
  await expect(project).not.toContainText('최근 2개');
});

test('자동 정리의 새 변경을 덮어쓰지 않고 원본 보관 현황과 최근 확인 결과를 유지한다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '설정 확인',
    task: 'classification',
  });
  const target = '/projects/' + id + '/retention';
  await page.goto('/admin/storage?project=' + id);
  const panel = page.locator('[aria-labelledby="retention-title"]');
  const latest = panel.getByRole('radio', { name: '최근 모델만 남김' });
  const save = panel.getByRole('button', { name: '저장', exact: true });
  await latest.check();
  const field = panel.getByLabel('남길 모델 수');
  await expect(field).toHaveClass(/input/);
  await field.fill('1001');
  await expect(save).toBeDisabled();
  await expect(panel.getByRole('alert')).toContainText('1,000');
  await field.fill('2');
  await api(target, { keepRecentModels: 4 }, 'PUT');
  await save.click();
  await expect(panel.getByRole('alert')).toContainText('다른 곳에서');
  await expect(field).toHaveValue('2');
  expect(await api(target)).toMatchObject({ keepRecentModels: 4 });
  await panel.getByRole('button', { name: '저장된 설정 불러오기' }).click();
  await expect(field).toHaveValue('4');
  await expect(save).toBeDisabled();
  const originals = page.locator('[aria-labelledby="originals-title"]');
  await originals.getByRole('button', { name: '재색인', exact: true }).click();
  await expect(page.getByRole('alertdialog')).toContainText('설정 확인');
  await expect(page.getByRole('alertdialog')).toContainText(id);
  await expect(page.getByRole('alertdialog')).toContainText('백업을 확인하십시오.');
  await page.getByRole('alertdialog').getByRole('button', { name: '재색인', exact: true }).click();
  await expect(originals).toContainText('색인을 다시 만들었습니다');
  await originals.getByRole('button', { name: '사진 폴더 확인' }).click();
  await expect(originals).toContainText('색인과 같습니다');
  await expect(originals).not.toContainText('색인을 다시 만들었습니다');
  await page.route('**/photos/verify', (route) =>
    route.fulfill({
      status: 409,
      json: { code: 'photo_integrity', message: '사진 파일이 달라졌습니다.' },
    }),
  );
  await originals.getByRole('button', { name: '사진 폴더 확인' }).click();
  await expect(originals.getByRole('alert')).toContainText('의도한 변경일 때만 재색인하십시오.');
  await expect(originals.getByRole('alert')).not.toContainText('관리자에게');
  await expect(originals).not.toContainText('색인과 같습니다');
  await page.unroute('**/photos/verify');
  await originals.getByRole('button', { name: '사진 폴더 확인' }).click();
  await expect(originals).toContainText('색인과 같습니다');
  await expect(originals.getByRole('alert')).toHaveCount(0);
  await field.fill('5');
  await save.click();
  await expect(panel).toContainText('최근 5개');
  await expect(originals.locator('.originals-line')).toBeVisible();
  await expect(originals.locator('.originals-line')).not.toContainText(
    '모든 사진 원본을 보관했습니다',
  );
});

test('재색인 전에 변경 수량을 확인하며 대상이 바뀌거나 확인할 수 없으면 반영하지 않는다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '사진 대조',
    task: 'classification',
  });
  const base = '/projects/' + id;
  await page.goto('/admin/storage?project=' + id + '#originals-title');
  const card = page.locator('[aria-labelledby="originals-title"]');
  const start = card.getByRole('button', { name: '재색인', exact: true });
  const dialog = page.getByRole('alertdialog');
  const confirm = dialog.getByRole('button', { name: '재색인', exact: true });
  await card.getByRole('button', { name: '사진 폴더 확인' }).click();
  await expect(card).toContainText('사진 0장이 색인과 같습니다.');
  let submitted = 0;
  page.on('request', (request) => {
    if (request.url().endsWith('/photos/reindex')) submitted++;
  });
  const preview = '**/photos/reindex-preview';
  await page.route(
    preview,
    async (route) => {
      const response = await route.fetch();
      await route.fulfill({
        response,
        json: { ...(await response.json()), revision: '', added: 1 },
      });
    },
    { times: 1 },
  );
  await start.click();
  await expect(card.getByRole('alert')).toContainText(
    '재색인할 프로젝트와 사진 수를 확인할 수 없습니다.',
  );
  await expect(dialog).toHaveCount(0);
  await expect(card).not.toContainText('색인과 같습니다');
  await start.click();
  await expect(dialog).toContainText('현재 0장 → 재색인 후 0장');
  await expect(dialog).toContainText('유지 0장 · 변경 0장 · 추가 0장 · 목록에서 제외 0장');
  await expect(dialog.getByRole('button', { name: '취소' })).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
  expect(submitted).toBe(0);
  await start.click();
  await expect(confirm).toBeVisible();
  await api(base, { name: '두 번째 확인' }, 'PATCH');
  const sent = page.waitForResponse((r) => r.url().endsWith('/photos/reindex'));
  await confirm.click();
  expect((await sent).status()).toBe(412);
  await expect(card.getByRole('alert')).toContainText('확인한 뒤 사진 폴더나 프로젝트가 바뀌어');
  await expect(card).not.toContainText('색인을 다시 만들었습니다.');
  await expect(card).toContainText('두 번째 확인');
  await start.click();
  await expect(dialog).toContainText('두 번째 확인');
  await confirm.click();
  await expect(card).toContainText('사진 0장으로 색인을 다시 만들었습니다.');
  expect(submitted).toBe(2);
  const root = join(process.env.MV_E2E_TMP!, 'projects');
  const directory = readdirSync(root).find((file) => file.endsWith('-' + id))!;
  const photo = join(root, directory, 'v2', 'unlabeled', 'part.png');
  writeFileSync(
    photo,
    png(64, () => [67, 84, 50]),
    { flag: 'wx' },
  );
  await start.click();
  await expect(dialog).toContainText('현재 0장 → 재색인 후 1장');
  await expect(dialog).toContainText('이름표와 표시를 다시 확인하십시오.');
  await confirm.click();
  await expect(card).toContainText('새 번호를 받은 사진 1장의 이름표와 표시를 확인하십시오.');
  const open = card.getByRole('link', { name: '사진과 이름표 보기' });
  await expect(open).toHaveAttribute('href', '/p/' + id + '/data');
  await start.click();
  await expect(dialog).toContainText('사진 목록과 번호, 확인 기록은 그대로입니다.');
  await expect(dialog).not.toContainText('이름표와 표시를 다시 확인하십시오.');
  await confirm.click();
  await expect(card).toContainText('사진 1장으로 색인을 다시 만들었습니다.');
  await expect(open).toHaveCount(0);
});

test('반올림하면 같아 보이는 최소 여유와 여유 공간을 관리 요약과 저장 공간에서 구별한다', async ({
  page,
}) => {
  const minimumFreeBytes = 5 * 1024 ** 3;
  const storage = {
    totalBytes: 40 * 1024 ** 3,
    minimumFreeBytes,
    freeBytes: minimumFreeBytes - 1,
    lowSpace: true,
  };
  await page.route('**/server/admin-summary', async (route) => {
    const response = await route.fetch();
    await route.fulfill({ response, json: { ...(await response.json()), storage } });
  });
  await page.route('**/server/disk-usage', async (route) => {
    const response = await route.fetch();
    await route.fulfill({
      response,
      json: {
        ...(await response.json()),
        ...storage,
        bytes: { photos: 123, caches: 2, models: 0, runs: 0, linePhotos: 0 },
      },
    });
  });
  await page.goto('/admin');
  const tile = page.locator('[aria-labelledby="summary-storage"]');
  await expect(tile).toHaveAttribute('data-tone', 'warn');
  await expect(tile).toContainText('5,368,709,119바이트');
  await expect(tile).toContainText('5,368,709,120바이트');
  await tile.getByRole('link').click();
  const server = page.locator('[aria-labelledby="disk-server"]');
  await expect(server.getByRole('alert')).toContainText('5,368,709,119바이트');
  await expect(server.getByRole('alert')).toContainText('5,368,709,120바이트');
  await expect(server.getByRole('alert')).toContainText(
    '설치 관리자에게 공간 확보를 요청하십시오.',
  );
  await server.getByText('용량 계산 기준', { exact: true }).click();
  await expect(server).toContainText(
    '1 KiB는 1,024바이트, 1 MiB는 1,024 KiB(1,048,576바이트), 1 GiB는 1,024 MiB입니다.',
  );
  await expect(server.locator('dl')).toContainText('125바이트');
  await expect(server.locator('dl')).toContainText('42,949,672,960바이트');
  storage.freeBytes = 1;
  await page.reload();
  await expect(server.getByRole('progressbar')).toHaveAttribute('aria-valuetext', '99.9% 초과');
  await expect(server).not.toContainText('100.0%');
});

test('이미 저장된 최근 모델 0개의 삭제 위험을 알리고 1개 이상으로 바꾸거나 자동 정리를 끈다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '자동 정리 확인',
    task: 'classification',
  });
  const target = '/projects/' + id + '/retention';
  await api(target, { keepRecentModels: 0 }, 'PUT');
  await page.goto('/admin/storage?project=' + id);
  const panel = page.locator('[aria-labelledby="retention-title"]');
  const field = panel.getByLabel('남길 모델 수');
  const save = panel.getByRole('button', { name: '저장', exact: true });
  await expect(field).toHaveValue('0');
  await expect(panel.getByRole('alert')).toContainText('보호 대상 외의 모델을 모두 지웁니다.');
  await expect(panel).not.toContainText('1 이상의 정수를 입력하십시오.');
  await expect(save).toBeDisabled();
  await field.fill('3');
  await expect(save).toBeEnabled();
  await field.fill('0');
  await expect(save).toBeDisabled();
  await panel.getByRole('radio', { name: '자동으로 지우지 않음' }).check();
  await save.click();
  await expect(panel).toContainText('지금은 자동으로 지우지 않습니다.');
  await expect(panel.getByRole('alert')).toHaveCount(0);
  expect(await api(target)).toMatchObject({ keepRecentModels: null });
  await panel.getByRole('radio', { name: '최근 모델만 남김' }).check();
  await field.fill('0');
  await expect(panel.getByRole('alert')).toContainText('1 이상의 정수를 입력하십시오.');
  await expect(save).toBeDisabled();
});

test('작은 파일, 제외한 프로젝트, 원본 이전 실패 21건을 빠짐없이 구별한다', async ({ page }) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '작은 파일',
    task: 'classification',
  });
  const disk = '**/server/disk-usage';
  await page.route(disk, async (route) => {
    const response = await route.fetch();
    const report = await response.json();
    await route.fulfill({
      response,
      json: {
        ...report,
        bytes: { photos: 123, models: 0, runs: 0, caches: 0, linePhotos: 0 },
        unavailableProjects: 2,
      },
    });
  });
  const failures = Object.fromEntries(
    Array.from({ length: 21 }, (_, index) => ['사진-' + (index + 1), 'photo_integrity']),
  );
  await page.route('**/retention', async (route) => {
    const response = await route.fetch();
    const report = await response.json();
    await route.fulfill({
      response,
      json: {
        ...report,
        originalTransfer: {
          state: 'partial',
          checked: 21,
          total: 21,
          failures,
          estimatedSeconds: null,
        },
      },
    });
  });
  await page.goto('/admin/storage?project=' + id);
  const server = page.locator('[aria-labelledby="disk-server"]');
  await expect(server.getByRole('alert')).toContainText('프로젝트 2개');
  await expect(server.getByRole('row', { name: /확인한 파일 합계/ })).toContainText('1 MiB 미만');
  const modelRow = server.getByRole('row', { name: /모델/ });
  await expect(modelRow.getByRole('cell')).toHaveText('0 B');
  await page.unroute(disk);
  await server.getByRole('button', { name: '다시 시도' }).click();
  await expect(server.getByRole('alert')).toHaveCount(0);
  const originals = page.locator('[aria-labelledby="originals-title"]');
  await expect(originals).toContainText('사진 21장');
  await originals.getByRole('button', { name: '사진 폴더 확인' }).click();
  await expect(originals).toContainText('0장이 색인과 같습니다.');
  await expect(originals.locator('.originals-line')).toContainText('이전 보관 작업에서 사진 21장');
  await originals.locator('summary').click();
  await expect(originals.getByRole('listitem')).toHaveCount(20);
  await originals.getByRole('button', { name: /더 보기/ }).click();
  await expect(originals.getByRole('listitem')).toHaveCount(21);
  await expect(originals.getByText('사진-21', { exact: true })).toBeVisible();
});

test('재색인 대상이 바뀌면 선택한 프로젝트만 다시 읽고 이름을 확인할 때까지 작업을 막는다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '기존 확인 대상',
    task: 'classification',
  });
  const base = '/projects/' + id;
  await page.goto('/admin/storage?project=' + id + '#originals-title');
  const section = page.locator('[aria-labelledby="disk-project"]');
  const card = section.locator('[aria-labelledby="originals-title"]');
  const start = card.getByRole('button', { name: '재색인', exact: true });
  const dialog = page.getByRole('alertdialog');
  await expect(card).toContainText('기존 확인 대상');
  let lists = 0;
  let submits = 0;
  page.on('request', (r) => {
    const path = new URL(r.url()).pathname;
    if (path.endsWith('/projects')) lists++;
    if (path.endsWith('/photos/reindex')) submits++;
  });
  await start.click();
  await expect(dialog).toContainText('기존 확인 대상');
  await api(base, { name: '변경한 대상' }, 'PATCH');
  await page.route('**' + base, (route) => route.abort(), { times: 1 });
  const sent = page.waitForResponse((r) => r.url().endsWith('/photos/reindex'));
  await dialog.getByRole('button', { name: '재색인', exact: true }).click();
  expect((await sent).status()).toBe(412);
  const failure = section
    .getByRole('alert')
    .filter({ hasText: '선택한 프로젝트의 이름을 확인하지 못했습니다.' });
  await expect(failure).toBeVisible();
  await expect(section).not.toContainText('기존 확인 대상');
  await expect(start).toBeDisabled();
  await expect(card.getByRole('button', { name: '사진 폴더 확인' })).toBeDisabled();
  await expect(section.getByRole('radio').first()).toBeDisabled();
  await failure.getByRole('button', { name: '다시 시도' }).click();
  await expect(card).toContainText('변경한 대상');
  await expect(section.getByRole('combobox')).toHaveValue(id);
  await expect(start).toBeEnabled();

  // 미리 보기부터 이름이 다르면 새 이름을 읽은 뒤 직접 다시 요청해야 합니다.
  await api(base, { name: '다시 확인할 대상' }, 'PATCH');
  await start.click();
  await expect(card).toContainText('다시 확인할 대상');
  await expect(card.getByRole('alert')).toContainText(
    '재색인할 프로젝트와 사진 수를 확인할 수 없습니다.',
  );
  await expect(dialog).toHaveCount(0);
  await start.click();
  await expect(dialog).toContainText('다시 확인할 대상');
  await page.keyboard.press('Escape');
  expect(lists).toBe(0);
  expect(submits).toBe(1);
});

test('허용한 경로 밖에 있는 검사 사본의 안내에서 서버 폴더를 엽니다', async ({ page }) => {
  await page.route('**/server/copy-reports', (route) =>
    route.fulfill({
      json: {
        items: [
          {
            name: '검사 보관함',
            output: '/srv/out',
            outsideRoots: true,
            error:
              '이 출력 폴더는 허용한 경로 밖에 있어 서버가 열지 않습니다. 경로를 다시 허용할 때까지 이 폴더의 검사 사본을 세거나 지우지 않습니다.',
          },
        ],
      },
    }),
  );
  await page.goto('/admin/storage#copy-reports-title');
  const card = page.locator('[aria-labelledby="copy-reports-title"]');
  await expect(card.getByRole('alert')).toContainText('검사 사본을 세거나 지우지 않습니다.');
  await expect(card).not.toContainText('폴더를 선택하십시오');
  await card.getByRole('link', { name: '관리 → 서버 폴더' }).click();
  await expect(page).toHaveURL(/\/admin\/folders$/);
});

test('열어 둔 저장 공간은 매분 파일을 훑지 않고 현장 자정에 두 표를 다시 읽는다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '자정의 저장 공간',
    task: 'classification',
  });
  await page.clock.install({ time: new Date('2026-03-09T03:58:30Z') });
  const calls = { project: 0, server: 0 };
  let now = '2026-03-09T03:58:30Z';
  await page.route('**/server/clock', (route) =>
    route.fulfill({ json: { timeZone: 'America/New_York', now } }),
  );
  await page.route('**/disk-usage', (route) => {
    calls[route.request().url().includes('/server/') ? 'server' : 'project']++;
    return route.continue();
  });
  await page.goto('/admin/storage?project=' + id);
  await expect(page.locator('[aria-labelledby="disk-project"] table').first()).toBeVisible();
  await expect(page.locator('[aria-labelledby="disk-server"] table').first()).toBeVisible();
  await page.clock.fastForward(65_000);
  await expect(page.locator('#disk-project')).toBeVisible();
  expect(calls).toEqual({ project: 1, server: 1 });
  now = '2026-03-09T04:00:05Z';
  await page.clock.fastForward(30_000);
  await expect.poll(() => ({ ...calls })).toEqual({ project: 2, server: 2 });
});
