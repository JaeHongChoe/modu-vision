import { expect, test } from '@playwright/test';
import { randomBytes } from 'node:crypto';
import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { partImage, writeFolder } from '../e2e-http/images';
import { operationStamp } from '../src/domain/operationTime';

test.use({ timezoneId: 'America/New_York' });

test('검사 방식이 다른 운영 모델 때문에 멈춘 라인 입력을 운영 현황에서 재개한다', async ({
  page,
  browser,
}) => {
  test.setTimeout(600_000);
  const work = mkdtempSync(join(tmpdir(), 'line-resume-'));
  try {
    await page.goto('/');
    await page.getByLabel('로그인 아이디').fill('admin');
    await page.getByLabel('비밀번호').fill(process.env.MV_TEAM_TEST_PASSWORD!);
    await page.getByRole('button', { name: '로그인', exact: true }).click();
    await page.getByLabel(/계정 메뉴/).waitFor();
    const csrf = await page.evaluate(() =>
      document.cookie
        .split('; ')
        .find((part) => part.startsWith('__Host-mv-csrf='))!
        .slice('__Host-mv-csrf='.length),
    );
    const request = async (path: string, method: string, data: object) => {
      const result = await page.request.fetch('/api/v2' + path, {
        method,
        headers: { 'X-CSRF-Token': csrf, Origin: new URL(page.url()).origin },
        data,
      });
      expect(result.ok(), `${method} ${path} (${result.status()})`).toBe(true);
      return result.json();
    };
    const project = await request('/projects', 'POST', {
      name: '라인 재개 시험',
      task: 'classification',
    });
    const base = '/projects/' + project.id;
    const train = async (folder: string) => {
      await page.goto(`/p/${project.id}/data`);
      const chooser = page.waitForEvent('filechooser');
      await page.getByRole('button', { name: '폴더 선택' }).click();
      await (await chooser).setFiles(folder);
      await expect(page.getByText(/사진 16장을 가져왔습니다/)).toBeVisible({ timeout: 60_000 });
      const job = await request(base + '/training', 'POST', { speed: 'fast' });
      await expect
        .poll(
          async () => {
            const status = await page.request.get('/api/v2' + base + '/jobs/' + job.id);
            return (await status.json()).state;
          },
          { timeout: 220_000 },
        )
        .toBe('done');
      return job.id as string;
    };
    const sorting = await train(writeFolder(join(work, 'sorting'), 8, ['종류 A', '종류 B']));
    const inspection = await train(
      writeFolder(join(work, 'inspection'), 8, ['OK', 'NG'], false, 2100),
    );
    const designate = (model: string) =>
      request(base + '/models/' + model + '/active', 'PUT', { reason: '라인 재개 시험' });
    await designate(inspection);
    const key = await request(base + '/inference-keys', 'POST', {
      name: '시험 라인',
      monitor: true,
    });
    await page.goto('/admin/line-keys?project=' + project.id);
    const example = page.getByLabel('라인 PC 호출 예 (Python)');
    await expect(example).toContainText('SERVER = "' + new URL(page.url()).origin + '"');
    await expect(example).toContainText('MODEL = "' + inspection + '"');
    expect((await example.innerText()).includes(key.key)).toBe(false);
    await expect(page.getByText(/혼자 쓰는 설치에서는 장비의 판정 요청/)).toHaveCount(0);
    await expect(page.getByText('사용 가능', { exact: true })).toBeVisible();
    const namedRequest = (model: string, requestKey: string) =>
      page.request.post(`/api/v2${base}/models/${model}/infer?timeoutSeconds=20`, {
        headers: { Authorization: 'Bearer ' + key.key, 'Idempotency-Key': requestKey },
        multipart: {
          file: { name: 'named.png', mimeType: 'image/png', buffer: partImage(1204, true) },
        },
      });
    const infer = async (seed: number) => {
      const response = await page.request.post(
        '/api/v2' + base + '/models/operating/infer?timeoutSeconds=20',
        {
          headers: { Authorization: 'Bearer ' + key.key },
          multipart: {
            file: { name: 'test.png', mimeType: 'image/png', buffer: partImage(seed, true) },
          },
        },
      );
      expect(response.status()).toBe(200);
      return response.json();
    };
    const state = async () => {
      const response = await page.request.get('/api/v2' + base + '/operations-status');
      const status = await response.json();
      return status.lineKeys.find((line: { id: string }) => line.id === key.id);
    };

    const before = await infer(1201);
    expect(before.modelId).toBe(inspection);
    expect(before.reasons).not.toContain('line_model_mode');
    expect(before.photoHash).toBeTruthy();
    expect(await state()).toMatchObject({ state: 'running' });
    // 라인 키의 사진 수신은 오늘 이외의 기록도 포함하며 실시간 검사의 판정 시각과 다르다.
    const line = page
      .getByRole('region', { name: '상태', exact: true })
      .locator('dt')
      .filter({ hasText: '시험 라인' })
      .locator('xpath=following-sibling::dd[1]');
    const statusPath = '**/projects/' + project.id + '/operations-status';
    const view = '/p/' + project.id + '/operate';
    await page.goto(view);
    await expect(line).toBeVisible();
    await expect.soft(line).toHaveText(/^마지막 사진 · \d{4}-\d{2}-\d{2} \d{2}:\d{2}$/);
    let photo: string | null = '2020-01-15T09:30:00+00:00';
    await page.route(statusPath, async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      data.lineKeys[0].lastPhotoAt = photo;
      await route.fulfill({ response, json: data });
    });
    await page.reload();
    await expect(line).toContainText('2020-01-');
    const calendar = await page.request.get('/api/v2' + base + '/operation-day');
    await expect(calendar).toBeOK();
    const { timeZone } = await calendar.json();
    await expect(line).toHaveText('마지막 사진 · ' + operationStamp(photo, timeZone));
    await expect(line.locator('xpath=preceding-sibling::dt[1]')).toContainText(
      '현장 시간대 ' + timeZone,
    );
    await expect.soft(line).not.toContainText('오늘');
    await expect.soft(line).toContainText('마지막 사진');
    photo = 'invalid';
    await page.reload();
    await expect.soft(line).toHaveText('마지막 사진을 받은 시각을 확인할 수 없습니다.');
    photo = null;
    await page.reload();
    await expect(line).toHaveText('받은 사진이 없습니다.');
    await page.unroute(statusPath);
    await designate(sorting);
    const stopped = await infer(1202);
    expect(stopped).toMatchObject({ modelId: sorting, reasons: ['line_model_mode'] });
    expect(await state()).toMatchObject({ state: 'stopped', canResume: true });

    const resume = page.getByRole('button', { name: '라인 입력 재개' });
    let release!: () => void;
    const delayed = new Promise<void>((resolve) => {
      release = resolve;
    });
    const models = /\/models(?:\?.*)?$/;
    await page.route(models, async (route) => {
      await delayed;
      return route.continue();
    });
    try {
      await page.goto(`/p/${project.id}/operate`);
      await expect(resume).toHaveCount(1);
      await expect(resume).toBeDisabled();
    } finally {
      release();
    }
    await expect(page.getByRole('region', { name: '상태', exact: true })).toBeVisible();
    await expect(resume).toHaveCount(1);
    await expect(resume).toBeEnabled();
    await page.unroute(models);
    await expect(resume).toBeVisible();
    await expect(page.getByText(/양품과 불량을 판정하는 운영 모델을 지정하십시오/)).toBeVisible();
    await expect(resume).toHaveAccessibleDescription(new RegExp(key.id.slice(0, 8)));
    await expect(page.getByText(/키 번호와 운영 모델을 확인한 뒤 해당 장비의 입력/)).toHaveCount(1);
    // 같은 중지 사유를 확인할 수 있어도 입력을 관리할 수 없는 두 역할은 재개할 수 없다.
    const user = {
      username: 'line-' + randomBytes(6).toString('hex'),
      password: 'G4!' + randomBytes(18).toString('hex'),
    };
    const created = await page.request.post('/api/session/users', {
      headers: { 'X-CSRF-Token': csrf, Origin: new URL(page.url()).origin },
      data: user,
    });
    expect(created.ok()).toBe(true);
    const userId = (await created.json()).id;
    const reader = await browser.newPage({
      baseURL: new URL(page.url()).origin,
      ignoreHTTPSErrors: true,
    });
    try {
      await reader.goto('/');
      await reader.getByLabel('로그인 아이디').fill(user.username);
      await reader.getByLabel('비밀번호', { exact: true }).fill(user.password);
      await reader.getByRole('button', { name: '로그인', exact: true }).click();
      const next = 'X8!' + randomBytes(24).toString('hex');
      await reader.getByLabel('새 비밀번호', { exact: true }).fill(next);
      await reader.getByLabel('새 비밀번호 확인').fill(next);
      await reader.getByRole('button', { name: '비밀번호 바꾸기' }).click();
      await expect(reader.getByRole('heading', { name: '오늘' })).toBeVisible();
      for (const role of ['inspector', 'viewer']) {
        await request(base + '/access/assignment', 'PUT', { userId, role });
        await reader.goto('/p/' + project.id + '/operate');
        const inputs = reader.getByRole('region', { name: '입력', exact: true });
        await expect(inputs).toContainText('실시간 검사 시작');
        await expect(inputs).toContainText('프로젝트 담당자');
        await expect(inputs.getByRole('button', { name: '실시간 검사 시작' })).toHaveCount(0);
        await expect(
          reader.getByText(/양품과 불량을 판정하는 운영 모델을 지정하십시오/),
        ).toContainText(key.id.slice(0, 8));
        await expect(reader.getByRole('button', { name: '라인 입력 재개' })).toHaveCount(0);
        await expect(reader.getByText(/라인 입력을 재개하십시오/)).toHaveCount(0);
        await expect(
          reader.getByText(/입력 재개는 프로젝트 담당자나 서버 관리자에게 요청/),
        ).toBeVisible();
        const refused = await reader.evaluate(
          async (url) => {
            const csrf = document.cookie
              .split('; ')
              .find((p) => p.startsWith('__Host-mv-csrf='))!
              .split('=')[1]!;
            return (await fetch(url, { method: 'POST', headers: { 'X-CSRF-Token': csrf } })).status;
          },
          '/api/v2' + base + '/inference-keys/' + key.id + '/resume',
        );
        expect(refused).toBe(403);
      }
    } finally {
      await reader.close();
    }
    await expect(resume).toBeVisible();
    const resumePath = '**' + base + '/inference-keys/' + key.id + '/resume?expectedError=*';
    const resumeNote = page
      .getByRole('region', { name: '상태', exact: true })
      .getByRole('alert')
      .filter({ hasText: key.id.slice(0, 8) });
    let attempts = 0;
    for (const step of ['거절', '누락', '잘린 응답', '중단', '공간 부족', '사용 불가']) {
      await page.route(resumePath, (route) => {
        attempts++;
        if (step === '중단') return route.abort('connectionreset');
        if (step === '공간 부족') return route.fulfill({ status: 507, body: '' });
        if (step === '사용 불가')
          return route.fulfill({
            status: 409,
            json: {
              code: 'model_unavailable',
              message: '운영 모델의 판정 기준과 저장 파일을 확인하십시오.',
            },
          });
        if (step === '잘린 응답') return route.fulfill({ body: '{' });
        return route.fulfill({ json: step === '거절' ? false : {} });
      });
      await resume.click();
      await expect(resumeNote).toContainText('시험 라인');
      const equipment = page
        .locator('.warn')
        .filter({ has: page.getByRole('alert').filter({ hasText: key.id.slice(0, 8) }) });
      await expect(
        equipment.getByRole('button', { name: '라인 입력 재개' }),
      ).toHaveAccessibleDescription(new RegExp(key.id.slice(0, 8)));
      await expect(equipment.getByRole('status')).toContainText(
        '양품과 불량을 판정하는 운영 모델을 지정하십시오',
      );
      if (step === '사용 불가') {
        await expect(resumeNote).toContainText('운영 모델의 판정 기준과 저장 파일을 확인하십시오.');
        await expect(resumeNote).not.toContainText('입력 재개 결과를 확인하지 못했습니다.');
      } else {
        await expect(resumeNote).toContainText('입력 재개 결과를 확인하지 못했습니다.');
        await expect(resumeNote).toContainText('현재 상태 · 중지');
        await expect(resumeNote).not.toContainText(
          /재개하지 못했습니다|Unexpected|JSON|SyntaxError|Expected property/,
        );
      }
      if (step === '공간 부족') {
        await expect(resumeNote).toContainText('공간 확보');
        await expect(resumeNote.getByRole('link')).toHaveAttribute(
          'href',
          '/admin/storage?project=' + project.id,
        );
      }
      await expect(resume).toBeEnabled();
      await resumeNote.getByRole('button', { name: '재개 안내 닫기' }).click();
      await expect(resumeNote).toHaveCount(0);
      expect(await state()).toMatchObject({ state: 'stopped', canResume: true });
      await page.unroute(resumePath);
    }
    expect(attempts).toBe(6);
    await designate(inspection);
    await resume.click();
    await expect(resume).toHaveCount(0);
    expect(await state()).toMatchObject({ state: 'running', canResume: false, stopReason: null });
    await expect(resumeNote).toHaveCount(0);
    const after = await infer(1203);
    expect(after.modelId).toBe(inspection);
    expect(after.reasons).not.toContain('line_model_mode');
    const ledger = async () =>
      (await (await page.request.get('/api/v2' + base + '/decisions')).json()).items;
    const count = (await ledger()).length;
    const refused = await namedRequest(sorting, 'retry-after-designation');
    expect(refused.status()).toBe(409);
    expect((await refused.json()).details.activeModelId).toBe(inspection);
    expect((await ledger()).length).toBe(count);
    const current = (await (await page.request.get('/api/v2' + base + '/designations')).json())
      .activeModelId;
    const retry = await namedRequest(current, 'retry-after-designation');
    await expect(retry).toBeOK();
    const verdict = await retry.json();
    const replay = await namedRequest(current, 'retry-after-designation');
    await expect(replay).toBeOK();
    expect((await replay.json()).decisionId).toBe(verdict.decisionId);
    expect((await ledger()).length).toBe(count + 1);

    // 라인이 보낸 부품 번호는 결정 기록에 남고, 앞부분으로 찾을 수 있다 (대소문자 무시)
    const part = await page.request.post(
      '/api/v2' + base + '/models/operating/infer?timeoutSeconds=20&partId=LINE-A-0042',
      {
        headers: { Authorization: 'Bearer ' + key.key },
        multipart: {
          file: { name: 'part.png', mimeType: 'image/png', buffer: partImage(1205, true) },
        },
      },
    );
    await expect(part).toBeOK();
    const partDecision = await part.json();
    const found = await (
      await page.request.get('/api/v2' + base + '/decision-search?q=line-a-00&field=part')
    ).json();
    expect(found.items.map((d: { decisionId: string }) => d.decisionId)).toEqual([
      partDecision.decisionId,
    ]);
    expect(found.items[0].partId).toBe('LINE-A-0042');
    await page.goto(`/p/${project.id}/operate/records`);
    await page.getByRole('searchbox', { name: '검색어' }).fill('LINE-A');
    await page.getByLabel('찾을 곳').selectOption('part');
    await page.getByRole('button', { name: '조회', exact: true }).click();
    const rows = page.locator('table.decision-table tbody tr');
    await expect(rows).toHaveCount(1);
    await expect(rows.first()).toContainText('LINE-A-0042');
    await expect(rows.first()).toContainText('part.png');
    // The stopped request stays in the ledger even after the line model has changed.
    const lineRechecks = (await ledger()).filter(
      (d: { source: string; verdict: string; trial?: boolean }) =>
        d.source === 'api' && d.verdict === '재검' && !d.trial,
    );
    expect(lineRechecks.length).toBeGreaterThan(0);
    const overview = '/p/' + project.id + '/operate';
    const todo = page.getByRole('region', { name: '지금 할 일' });
    await page.goto(overview);
    await expect(todo).toContainText('라인 재검 기록 전체 ' + lineRechecks.length + '건');
    await expect(todo).toContainText('전체 기간');
    await expect(todo).not.toContainText('확인할 사진이 없습니다');
    await todo.getByRole('link', { name: '결정 기록 보기' }).click();
    await expect(page).toHaveURL(
      (url) => url.pathname === overview + '/records' && url.searchParams.get('verdict') === '재검',
    );
    await expect(rows).toHaveCount(lineRechecks.length);
    for (const row of await rows.all()) {
      await expect(row.getByRole('cell', { name: '라인', exact: true })).toBeVisible();
      await expect(row.getByRole('cell', { name: '재검', exact: true })).toBeVisible();
    }
    const trendsRoute = '**/api/v2' + base + '/operation-trends?days=14';
    await page.route(trendsRoute, (route) => route.abort('connectionreset'));
    await page.goto(overview);
    await expect(todo).toContainText('라인 재검 건수를 확인하지 못했습니다.');
    await expect(todo).not.toContainText('확인할 사진이 없습니다');
    await page.unroute(trendsRoute);
    await todo.getByRole('button', { name: '다시 시도' }).click();
    await expect(todo).toContainText('라인 재검 기록 전체 ' + lineRechecks.length + '건');
    // 입력이 실제로 중지된 뒤 정상 모델로 복구한다. 브라우저에는 재개 응답만 전달되지 않는다.
    await designate(sorting);
    expect(await infer(1206)).toMatchObject({ modelId: sorting, reasons: ['line_model_mode'] });
    expect(await state()).toMatchObject({ state: 'stopped', canResume: true });
    await designate(inspection);
    await page.reload();
    await expect(resume).toBeEnabled();
    let lost = 0;
    await page.route(resumePath, async (route) => {
      lost++;
      const response = await route.fetch();
      expect(await response.json()).toBe(true);
      await route.fulfill({ response, json: {} });
    });
    await resume.click();
    await expect(resumeNote).toContainText('입력 재개 결과를 확인하지 못했습니다.');
    await expect(resumeNote).toContainText('현재 상태 · 중지 해제');
    await expect(resumeNote).toContainText('결정 기록');
    await expect(resume).toHaveCount(0);
    expect(await state()).toMatchObject({ state: 'running', canResume: false });
    await resumeNote.getByRole('button', { name: '입력 상태 다시 읽기' }).click();
    await expect(resumeNote).toContainText('현재 상태 · 중지 해제');
    await resumeNote.getByRole('button', { name: '재개 안내 닫기' }).click();
    await expect(resumeNote).toHaveCount(0);
    expect(lost).toBe(1);
    await page.unroute(resumePath);
  } finally {
    rmSync(work, { recursive: true, force: true });
  }
});

test('운영 현황에서 백업 예약 경고와 자동 합격 기준을 화면 너비에 맞춰 표시한다', async ({
  page,
}) => {
  await page.goto('/');
  await page.getByLabel('로그인 아이디').fill('admin');
  await page.getByLabel('비밀번호').fill(process.env.MV_TEAM_TEST_PASSWORD!);
  await page.getByRole('button', { name: '로그인', exact: true }).click();
  await page.getByLabel(/계정 메뉴/).waitFor();
  const pid = await page.evaluate(async () => {
    const csrf = document.cookie
      .split('; ')
      .find((part) => part.startsWith('__Host-mv-csrf='))!
      .split('=')[1]!;
    const result = await fetch('/api/v2/projects', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': csrf },
      body: JSON.stringify({ name: '자동 합격 기준 확인', task: 'classification' }),
    });
    if (!result.ok) throw new Error(String(result.status));
    return (await result.json()).id as string;
  });
  const status = await page.request.get(`/api/v2/projects/${pid}/operations-status`);
  await expect(status).toBeOK();
  const { backupScheduleRequired: required, backupScheduleOff: off } = await status.json();
  for (const theme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme: theme });
    for (const width of [390, 1280, 1920]) {
      await page.setViewportSize({ width, height: 900 });
      await page.goto(`/p/${pid}/operate`);
      // 양품 이름표가 없는 새 프로젝트는 종류 분류다. 추후 양품·불량 분류를 위한 기준을 펼쳐서 확인한다.
      await expect(
        page.getByText(/종류 분류에는 자동 합격 기준을 적용하지 않습니다/),
      ).toBeVisible();
      await expect(page.getByRole('heading', { name: '자동 합격 기준', exact: true })).toHaveCount(
        0,
      );
      await page.getByText('양품·불량 분류를 위한 기준 설정', { exact: true }).click();
      await expect(
        page.getByRole('heading', { name: '자동 합격 기준', exact: true }),
      ).toBeVisible();
      // 꺼진 예약과 확인하지 못한 예약은 다른 문장이다
      const warning = page.getByText(
        off ? '백업 예약이 꺼져 있습니다.' : '백업 예약의 자동 실행 설정을 확인하지 못했습니다.',
        { exact: true },
      );
      if (required) await expect(warning).toBeVisible();
      else await expect(warning).toHaveCount(0);
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
        width,
      );
      if (process.env.MV_CAPTURE_DIR)
        await page.screenshot({
          path: join(process.env.MV_CAPTURE_DIR, `team-overview-${theme}-${width}.png`),
          fullPage: true,
        });
    }
  }
});
