import { expect, test, type Page } from '@playwright/test';
import { execFileSync } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { partImage, writeFolder } from '../e2e-http/images';

const directory = process.env.MV_TEAM_REHEARSAL_DIR;
test.skip(!directory, 'Requires the dedicated rehearsal install and its teamctl.');

async function send(page: Page, path: string, method = 'GET', body?: object, csrf = true) {
  return page.evaluate(
    async ({ path, method, body, csrf }) => {
      const cookie = document.cookie.split('; ').find((part) => part.startsWith('__Host-mv-csrf='));
      const headers: Record<string, string> = {};
      if (csrf && cookie) headers['X-CSRF-Token'] = cookie.slice('__Host-mv-csrf='.length);
      if (body) headers['Content-Type'] = 'application/json';
      const response = await fetch(path, { method, headers, body: JSON.stringify(body) });
      return { status: response.status, value: await response.json() };
    },
    { path, method, body, csrf },
  );
}

async function login(page: Page, username: string, password: string) {
  await page.getByLabel('로그인 아이디').fill(username);
  await page.getByLabel('비밀번호').fill(password);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
}

test('isolated CUDA team installation', async ({ page, browser }) => {
  test.setTimeout(480_000);
  const root = directory!;
  const scratch = mkdtempSync(join(root, 'browser-'));
  const member = 'rehearsal-' + randomBytes(4).toString('hex');
  const memberPassword = randomBytes(24).toString('hex');
  try {
    await page.goto('/');
    await login(page, 'admin', 'intentionally-wrong-password');
    await expect(page.getByText('로그인 아이디와 비밀번호를 확인하십시오.')).toBeVisible();
    await login(page, 'admin', readFileSync(join(root, 'admin-password'), 'utf8').trim());
    await page.getByLabel(/계정 메뉴/).click();

    const settings = {
      allowedGpuIndices: [Number(process.env.MV_TEAM_GPU_INDEX ?? 0)],
      maxConcurrentJobs: 1,
    };
    const gpuPath = '/api/v2/server/gpus';
    expect((await send(page, gpuPath + '/settings', 'PUT', settings, false)).status).toBe(403);
    expect(await send(page, gpuPath + '/settings', 'PUT', settings)).toEqual({
      status: 200,
      value: settings,
    });
    const gpu = (await send(page, gpuPath)).value;
    expect(gpu.settings).toEqual(settings);
    expect(gpu.devices).toEqual(
      expect.arrayContaining([
        expect.objectContaining({ index: settings.allowedGpuIndices[0], externalProcess: false }),
      ]),
    );
    await page.goto('/admin/users');
    await expect(page.getByRole('heading', { level: 1, name: '사용자 관리' })).toBeVisible();
    await page.getByLabel('로그인 아이디').fill(member);
    await page.locator('#new-display-name').fill('검사 담당자');
    await page.getByLabel('비밀번호', { exact: true }).fill(memberPassword);
    await page.getByRole('button', { name: '사용자 추가' }).click();
    await expect(page.getByRole('row').filter({ hasText: member })).toContainText('구성원');

    const memberContext = await browser.newContext({
      baseURL: new URL(page.url()).origin,
      ignoreHTTPSErrors: true,
    });
    try {
      const memberPage = await memberContext.newPage();
      await memberPage.goto('/');
      await login(memberPage, member, memberPassword);
      await memberPage.getByText('양품/불량 분류', { exact: true }).waitFor();
      expect((await send(memberPage, gpuPath + '/settings', 'PUT', settings)).status).toBe(403);
    } finally {
      await memberContext.close();
    }

    for (const task of ['classification', 'detection', 'segmentation', 'anomaly']) {
      const created = await send(page, '/api/v2/projects', 'POST', {
        name: '카탈로그 점검 ' + task,
        task,
      });
      expect(created.status).toBe(201);
      const catalogue = await send(
        page,
        '/api/v2/projects/' + created.value.id + '/training/catalogue',
      );
      expect(catalogue.status).toBe(200);
      expect(catalogue.value.models).toHaveLength(task === 'anomaly' ? 2 : 6);
      for (const model of catalogue.value.models) {
        expect(model.engineAvailable, model.model).toBe(true);
        expect(model.trainable, model.model).toBe(true);
        if (task === 'anomaly' || model.model.startsWith('patch_')) {
          expect(model.pretrainedAvailable, model.model).toBe(true);
        }
      }
    }
    console.log('Account, CSRF, GPU settings and four catalogues verified');

    await page.goto('/');
    await page.getByText('양품/불량 분류', { exact: true }).click();
    await page.getByLabel('프로젝트 이름').fill('GPU 팀 설치 시험 ' + member);
    await page.locator('#main').getByRole('button', { name: '시작', exact: true }).click();
    await expect(page).toHaveURL(/\/data$/);
    const project = /\/p\/([^/]+)/.exec(page.url())![1];
    const projectPath = '/api/v2/projects/' + project;
    const chooser = page.waitForEvent('filechooser');
    await page.getByRole('button', { name: '폴더 선택' }).click();
    await (await chooser).setFiles(writeFolder(scratch, 16, ['양품', '불량']));
    await expect(page.getByText(/사진 32장을 가져왔습니다/)).toBeVisible();
    const imageURL = (await page.locator('.thumb img').first().getAttribute('src'))!;
    expect((await page.request.get(imageURL)).ok()).toBeTruthy();
    await page.getByRole('button', { name: /다음: 학습/ }).click();
    await page.getByRole('button', { name: '학습 시작', exact: true }).click();
    await expect(page).toHaveURL(/\/result$/, { timeout: 220_000 });
    await expect(page.locator('.score')).toBeVisible();
    const trained = (await send(page, projectPath)).value;
    const projectFolder = readdirSync(join(root, 'projects')).find((name) =>
      name.endsWith('-' + project),
    )!;
    const metadata = JSON.parse(
      readFileSync(
        join(root, 'projects', projectFolder, 'models', trained.latestModelId, 'model_meta.json'),
        'utf8',
      ),
    );
    expect(metadata).toMatchObject({ training_device: 'cuda:0', visible_gpu_count: 1 });
    expect(metadata.peak_reserved_bytes).toBeGreaterThan(0);
    console.log(
      'CUDA model and result verified:',
      project,
      trained.latestModelId,
      metadata.gpu_name,
    );

    writeFileSync(join(root, 'incoming', 'generated.png'), partImage(901, true));
    writeFileSync(join(root, 'incoming', 'unreadable.png'), 'generated invalid PNG');
    await page.getByRole('button', { name: '폴더 검사 시작' }).click();
    await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
    await expect(page.getByLabel('서버에 등록된 입력 폴더')).toHaveValue('시험 입력');
    await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
    await page.getByRole('button', { name: '검사 시작', exact: true }).click();
    await expect(page).toHaveURL(/\/inspect\/[^/]+$/);
    const runPath = projectPath + '/inspections/' + page.url().split('/').pop();
    await expect.poll(async () => (await send(page, runPath)).value.state).toBe('completed');
    const rowsPath = runPath + '/photos?limit=10';
    const id = (await send(page, rowsPath)).value.items.find(
      (row: { name: string }) => row.name === 'unreadable.png',
    ).id;
    await page
      .locator('table.run-table tbody tr')
      .filter({ hasText: 'unreadable.png' })
      .getByRole('button')
      .click();
    await page.keyboard.press('f');
    const row = async () =>
      (await send(page, rowsPath)).value.items.find((item: { id: number }) => item.id === id);
    await expect
      .poll(row)
      .toMatchObject({ decision: 'NG', decisionRevision: 1, reviewer: 'admin' });
    await expect(page.getByText('불합격으로 확정해 서버에 기록했습니다.').first()).toBeVisible();
    await page.reload();
    await page
      .locator('table.run-table tbody tr')
      .filter({ hasText: 'unreadable.png' })
      .getByRole('button')
      .click();
    await page.getByRole('button', { name: '확정 되돌리기', exact: true }).click();
    await expect.poll(row).toMatchObject({ decision: null, decisionRevision: 2 });
    await page.goto('/p/' + project + '/result/package');
    await page.getByRole('button', { name: '패키지 만들기' }).click();
    const download = page.waitForEvent('download', { timeout: 120_000 });
    await page.getByRole('link', { name: 'zip 내려받기' }).click({ timeout: 120_000 });
    await (await download).saveAs(join(root, 'verified-package.zip'));
    expect(readFileSync(join(root, 'verified-package.zip')).subarray(0, 2).toString()).toBe('PK');
    console.log('Folder inspection, override, undo and ZIP verified');

    const started = await send(page, projectPath + '/training', 'POST', {
      speed: 'precise',
      advanced: { epochs: 100, patience: 30 },
    });
    expect(started.status).toBe(202);
    const jobPath = projectPath + '/jobs/' + started.value.id;
    await expect
      .poll(async () => (await send(page, jobPath)).value.stage, { timeout: 120_000 })
      .toBe('training');
    expect((await send(page, gpuPath)).value.devices).toEqual(
      expect.arrayContaining([
        expect.objectContaining({
          index: settings.allowedGpuIndices[0],
          heldBy: expect.arrayContaining([started.value.id]),
        }),
      ]),
    );
    execFileSync(join(root, 'teamctl'), ['restart'], { timeout: 105_000 });
    await expect
      .poll(
        async () => {
          try {
            return (await page.request.get('/api/session/me')).status();
          } catch {
            return 0;
          }
        },
        { timeout: 45_000 },
      )
      .toBe(200);
    const job = (await send(page, jobPath)).value;
    expect(job).toMatchObject({
      state: 'stopped',
      cancel: { exitConfirmed: true, reservationReleased: true },
    });
    expect((await send(page, projectPath)).value.latestModelId).toBe(trained.latestModelId);
    console.log('Active training restart verified:', job.id, job.state, job.cancel);

    const token = (await page.context().cookies()).find(
      (item) => item.name === '__Host-mv-session',
    )!.value;
    // Expire only this test's session, using SQLite and the same hash format as AccountStore.
    execFileSync(
      process.env.MV_TEAM_TEST_PYTHON ?? 'python3',
      [
        '-c',
        'import hashlib, sqlite3, sys; db=sqlite3.connect(sys.argv[1]); db.execute("UPDATE sessions SET expires=0 WHERE token_hash=?", (hashlib.sha256(sys.stdin.buffer.read()).hexdigest(),)); db.commit()',
        join(root, 'accounts', 'accounts.sqlite'),
      ],
      { input: token },
    );
    await page.reload();
    await expect(page.getByRole('heading', { name: '로그인' })).toBeVisible();
    expect((await page.request.get(imageURL)).status()).toBe(401);
    await login(page, 'admin', readFileSync(join(root, 'admin-password'), 'utf8').trim());
    await page.getByLabel(/계정 메뉴/).click();
    await page.getByRole('button', { name: '로그아웃' }).click();
    await expect(page.getByRole('heading', { name: '로그인' })).toBeVisible();
    expect((await page.request.get(projectPath)).status()).toBe(401);
    console.log('Expired session, sign-in after expiry and sign-out verified');
  } finally {
    rmSync(scratch, { recursive: true, force: true });
  }
});
