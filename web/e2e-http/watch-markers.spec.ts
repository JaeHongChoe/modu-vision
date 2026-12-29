import { mkdirSync, mkdtempSync, renameSync, rmdirSync, utimesSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test } from '@playwright/test';
import { partImage } from './images';
import { api, releaseFolder, trainFast, upload } from './site-helpers';
import type { InspectionRow, InspectionRun } from '../src/api/inspection';

async function folderProject(name: string) {
  const { id } = await api<{ id: string }>('/projects', {
    name,
    task: 'classification',
  });
  await upload(
    id,
    Array.from({ length: 24 }, (_, i) => ({
      name: i + '.png',
      path: (i < 12 ? 'OK' : 'NG') + '/' + i + '.png',
      buffer: partImage(i + 40, i >= 12),
    })),
  );
  const model = await trainFast(id);
  await api(`/projects/${id}/models/${model}/active`, { reason: name }, 'PUT');
  const root = join(process.env.MV_E2E_INSPECT_IN!, '..', '..', 'folders-e2e');
  mkdirSync(root, { recursive: true });
  const input = mkdtempSync(join(root, 'markers-'));
  const registered = await api<{ id: string }>('/server/inspection-folders', {
    name,
    input,
  });
  return { id, input, registered, model };
}

test('결과를 여는 중 지정이 바뀌면 다른 모델의 수치와 단일 사진 판정을 섞지 않는다', async ({
  page,
}) => {
  test.setTimeout(1_200_000);
  const folder = '결과 모델 전환';
  const { id, registered, model: first } = await folderProject(folder);
  const base = `/projects/${id}`;
  const button = (name: string) => page.getByRole('button', { name, exact: true });
  const designate = (model: string) =>
    api(`${base}/models/${model}/active`, { reason: folder }, 'PUT');
  const title = page.locator('.result-model-line');
  const short = (model: string) => model.replace(/^job_/, '').slice(0, 6);
  const select = async () => {
    const picker = page.waitForEvent('filechooser');
    await button('사진 선택').click();
    await (
      await picker
    ).setFiles({ name: '확인.png', mimeType: 'image/png', buffer: partImage(170, true) });
  };
  const uploads: string[] = [];
  const charts: string[] = [];
  page.on('request', (r) => {
    const path = new URL(r.url()).pathname;
    if (path.endsWith('/predict')) uploads.push(path);
    if (path.endsWith('/evaluation-charts')) charts.push(path);
  });
  try {
    const second = await trainFast(id);
    await page.route(
      `**/models/${first}/results?*`,
      async (route) => {
        const response = await route.fetch();
        expect(response.status()).toBe(200);
        await designate(second);
        await route.fulfill({ response });
      },
      { times: 1 },
    );
    await page.goto(`/p/${id}/result`);
    await expect(page.getByRole('alert')).toContainText('결과를 읽는 동안 모델이 바뀌었습니다.');
    await expect(title).toHaveCount(0);
    await expect(button('사진 선택')).toHaveCount(0);
    expect(charts).toEqual([]);
    await button('다시 시도').click();
    await expect(title).toContainText('번호 ' + short(second));
    await expect.poll(() => charts.length).toBeGreaterThan(0);
    expect(new Set(charts)).toEqual(new Set([`/api/v2${base}/models/${second}/evaluation-charts`]));
    await page.getByText('운영 모델과 평가 기록 보기', { exact: true }).click();
    await page.locator('details.other-actions > summary').click();
    const card = page.locator('.report-box').first();
    await card.getByRole('button', { name: '모델 결과 보고서' }).click();
    await expect(card.getByText('보고서를 만들었습니다.')).toBeVisible({ timeout: 120_000 });
    await designate(first);
    await select();
    const judgment = page.locator('#testres');
    await expect(judgment).toContainText('모델이나 판정 기준이 바뀌었습니다.');
    await expect(judgment.locator('.vbadge')).toHaveCount(0);
    expect(uploads).toEqual([]);
    await button('현재 결과 불러오기').click();
    await expect(title).toContainText('번호 ' + short(first));
    await expect(card).toBeAttached();
    await expect(card).not.toContainText('보고서 요청 시각');
    await expect(card.getByText('인쇄·PDF로 저장')).toHaveCount(0);
    await select();
    await expect(judgment.locator('.vbadge')).toBeVisible({ timeout: 60_000 });
    expect(uploads).toEqual([`/api/v2${base}/models/${first}/predict`]);
    await page.route(
      `**/models/${first}/predict`,
      async (route) => {
        const response = await route.fetch();
        expect(response.status()).toBe(200);
        await designate(second);
        await route.fulfill({ response });
      },
      { times: 1 },
    );
    await select();
    await expect(judgment).toContainText('모델이나 판정 기준이 바뀌었습니다.');
    await expect(judgment.locator('.vbadge')).toHaveCount(0);
    await button('현재 결과 불러오기').click();
    await expect(title).toContainText('번호 ' + short(second));
    await expect(card).toContainText('보고서 요청 시각');
    await expect(judgment.locator('.vbadge')).toHaveCount(0);
    expect(uploads).toEqual(Array(2).fill(`/api/v2${base}/models/${first}/predict`));
  } finally {
    await api('/server/inspection-folders/' + registered.id, undefined, 'DELETE');
  }
});

test('검사 시작 직전 운영 모델이 바뀌면 사진과 감시 설정을 남기고 다시 확인한다', async ({
  page,
}) => {
  test.setTimeout(1_200_000);
  const folder = '감시 모델 전환';
  const { id, input, registered, model: first } = await folderProject(folder);
  const base = `/projects/${id}`;
  const path = `/p/${id}/operate/inspect`;
  const button = (name: string) => page.getByRole('button', { name, exact: true });
  const designate = (model: string) =>
    api(`${base}/models/${model}/active`, { reason: folder }, 'PUT');
  const short = (model: string) => model.replace(/^job_/, '').slice(0, 6);
  const changed = page
    .getByRole('alert')
    .filter({ hasText: '검사 모델이나 판정 기준이 바뀌었습니다.' });
  let run = '';
  try {
    const second = await trainFast(id);
    await page.goto(path);
    const pick = page.waitForEvent('filechooser');
    await button('사진 선택').click();
    await (
      await pick
    ).setFiles({ name: '확인.png', mimeType: 'image/png', buffer: partImage(105, false) });
    await expect(page.locator('.inspect-start')).toContainText('번호 ' + short(first));
    await expect(button('검사 시작')).toBeEnabled();
    await designate(second);
    await button('검사 시작').click();
    await expect(changed).toContainText('번호 ' + short(second));
    await expect(page.locator('.inspect-start')).toContainText('확인.png');
    expect((await api<{ items: InspectionRun[] }>(base + '/inspections')).items).toHaveLength(0);
    await button('검사 시작').click();
    await expect(button('검사 목록')).toBeVisible();
    const { items } = await api<{ items: InspectionRun[] }>(base + '/inspections');
    expect(items).toHaveLength(1);
    expect(items[0]).toMatchObject({ modelId: second, total: 1, trial: false });

    await page.goto(path + '/watch');
    await page.getByLabel('서버에 등록된 입력 폴더').selectOption(folder);
    await page.locator('summary', { hasText: '고급 설정' }).click();
    await page.getByLabel('안정화 대기 시간(초)').fill('0.5');
    await expect(page.locator('main')).toContainText('번호 ' + short(second));
    await expect(page.getByText(/이미 접수한 사진은 이전 모델로 처리/)).toBeVisible();
    await expect(button('실시간 검사 시작')).toBeEnabled();
    const [guide] = await Promise.all([page.waitForEvent('popup'), page.keyboard.press('F1')]);
    const start = guide.getByRole('heading', { name: '검사 시작', exact: true });
    await expect(start).toBeFocused();
    await expect(start).toBeInViewport({ ratio: 1 });
    await expect(
      guide.locator('.help-doc li').filter({ hasText: '같은 입력 폴더에는 실시간 검사를 하나만' }),
    ).toContainText('완료 표시');
    await guide.close();
    await expect(page.getByLabel('서버에 등록된 입력 폴더')).toHaveValue(folder);
    await expect(page.getByLabel('안정화 대기 시간(초)')).toHaveValue('0.5');
    await designate(first);
    await button('실시간 검사 시작').click();
    await expect(changed).toContainText('번호 ' + short(first));
    await expect(page.getByLabel('서버에 등록된 입력 폴더')).toHaveValue(folder);
    await expect(page.getByLabel('안정화 대기 시간(초)')).toHaveValue('0.5');
    expect((await api<{ items: InspectionRun[] }>(base + '/inspections')).items).toHaveLength(1);
    await button('실시간 검사 시작').click();
    await expect(page.locator('.watch-panel')).toBeVisible();
    run = base + '/inspections/' + new URL(page.url()).pathname.split('/').at(-1);
    expect((await api<InspectionRun>(run)).modelId).toBe(first);
    writeFileSync(join(input, '첫 사진.png'), partImage(111, false));
    await expect
      .poll(async () => (await api<InspectionRun>(run)).processed, { timeout: 60_000 })
      .toBe(1);
    await designate(second);
    const expectSwitch = async (count: number) => {
      await expect
        .poll(async () => (await api<InspectionRun>(run)).modelSwitches?.length, {
          timeout: 60_000,
        })
        .toBe(count);
    };
    await expectSwitch(1);
    writeFileSync(join(input, '다음 사진.png'), partImage(112, true));
    await expect
      .poll(async () => (await api<InspectionRun>(run)).processed, { timeout: 60_000 })
      .toBe(2);
    const status = page.getByRole('status').filter({ hasText: '감시에 적용한 모델' });
    const period = (n: number, model: string) => `구간 ${n} · 모델 ${short(model)}`;
    const row = (n: number) => page.locator(`[data-inspection-row="${n}"]`);
    await expect(status).toContainText('번호 ' + short(second));
    await expect(page.getByText(/진행 중인 사진을 처리한 뒤 새 운영 모델/)).toHaveCount(0);
    await page.getByRole('radio', { name: /^전체/ }).check();
    await expect(row(1)).toContainText(period(1, first));
    await expect(row(2)).toContainText(period(2, second));
    await page.getByText('운영 모델 및 검사 기준 변경 기록').click();
    await expect(page.getByText(/구간 2 · .*:\d\d:\d\d · 사진 2번부터/)).toBeVisible();
    const policy = page.locator('details').filter({ hasText: '이 검사의 판정 기준' }).first();
    if (!(await policy.evaluate((element) => element.hasAttribute('open'))))
      await policy.locator('summary').first().click();
    await expect(
      page.getByRole('heading', { name: '마지막 구간의 판정 기준 · 구간 2' }),
    ).toBeVisible();
    const normal = (await api<InspectionRun>(run)).policy!.normalLabel;
    expect(normal).toBe('OK');
    await api(base, { normalLabel: 'NG' }, 'PATCH');
    await expectSwitch(2);
    writeFileSync(join(input, '변경 뒤 사진.png'), partImage(113, true));
    await expect
      .poll(async () => (await api<InspectionRun>(run)).processed, { timeout: 60_000 })
      .toBe(3);
    await expect(row(3)).toContainText(period(3, second));
    const rows = (await api<{ items: InspectionRow[] }>(run + '/photos')).items;
    expect(rows.map((r) => r.appliedNormalLabel)).toEqual(['OK', 'OK', 'NG']);
    const review = async (n: number, model: string, label: string) => {
      const photo = rows[n - 1]!;
      expect(['OK', 'NG']).toContain(photo.prediction);
      await row(n).getByRole('button').click();
      await expect(page.locator('.review')).toContainText(period(n, model));
      await expect(page.locator('.review-opinion dd').first()).toContainText(
        photo.prediction === label ? '양품' : '불량',
      );
      await expect(page.locator('.review')).toContainText(`이 사진의 양품 이름표는 ‘${label}’`);
      await button('목록으로').click();
    };
    await review(1, first, 'OK');
    await api(base, { normalLabel: normal }, 'PATCH');
    await expectSwitch(3);
    await expect(status).toContainText('구간 4');
    await review(3, second, 'NG');
    await page.getByText('운영 모델 및 검사 기준 변경 기록').click();
    await expect(page.getByText(/구간 4 · .* · 접수 없음/)).toBeVisible();
    await expect(row(1).locator('.inspection-period')).toHaveCSS('white-space', 'nowrap');
    const watchingPath = page.url();
    await button('검사 목록').click();
    const running = page.locator('.warn.info').filter({ hasText: '감시 모델 전환' });
    await expect(running).toContainText('실시간 검사');
    await expect(running).toContainText('검사 번호 ' + run.split('/').at(-1)!.slice(0, 6));
    await expect(running).toContainText('현재까지 3장 처리');
    await running.getByRole('button', { name: '열기' }).click();
    await expect(page).toHaveURL(watchingPath);
    await button('감시 중지').click();
    await button('중지').click();
    await expect.poll(async () => (await api<InspectionRun>(run)).state).toBe('aborted');
    await designate(first);

    await page.goto(`/p/${id}/operate/model/package`);
    const active = page.locator('.model-note [role="status"]').first();
    await expect(active).toContainText('번호 ' + short(first));
    const packages: string[] = [];
    page.on('request', (r) => {
      const path = new URL(r.url()).pathname;
      if (path.endsWith('/package') && path.includes('/models/')) packages.push(path);
    });
    await designate(second);
    await button('패키지 만들기').click();
    await expect(page.getByRole('alert')).toContainText('모델이나 판정 기준이 바뀌었습니다.');
    await expect(active).toContainText('번호 ' + short(second));
    const download = page.getByRole('link', { name: 'zip 내려받기' });
    await expect(download).toHaveCount(0);
    expect(packages).toEqual([]);
    await button('다시 시도').click();
    await expect(download).toBeVisible({ timeout: 120_000 });
    expect(packages).toEqual([`/api/v2${base}/models/${second}/package`]);
    const ready = page.waitForEvent('download');
    await download.click();
    expect((await ready).suggestedFilename()).toBe('model-' + short(second) + '.zip');
  } finally {
    await releaseFolder(registered.id, run);
  }
});

test('서버 폴더를 다 읽지 못하면 합계 대신 원인과 새 검사 준비를 안내한다', async ({ page }) => {
  test.setTimeout(720_000);
  const { id, input, registered, model } = await folderProject('접수 점검');
  try {
    await page.goto(`/p/${id}/operate/inspect`);
    const start = async () => {
      await expect(page.getByText('양품/불량 분류', { exact: true }).first()).toBeVisible();
      await page.getByRole('radio', { name: '서버 폴더' }).check();
      await page.getByLabel('서버에 등록된 입력 폴더').selectOption('접수 점검');
      await expect(page.getByText(/한 번에 사진 5,000장, 합계 4 GiB/)).toBeVisible();
      await page.getByRole('button', { name: '검사 시작', exact: true }).click();
    };
    const failed = page
      .getByRole('alert')
      .filter({ hasText: '사진을 접수하지 못해 판정 결과가 없습니다.' });
    await page.getByRole('radio', { name: '서버 폴더' }).check();
    await page.getByLabel('서버에 등록된 입력 폴더').selectOption('접수 점검');
    await expect(page.locator('.start-bar')).toContainText('검사할 사진이 없습니다.');
    await expect(page.getByRole('button', { name: '검사 시작', exact: true })).toBeDisabled();
    // 접수 뒤 폴더가 비는 경우의 서버 응답도 계속 확인한다.
    const empty = await api<{ id: string }>(`/projects/${id}/models/${model}/inspections/folder`, {
      folder: '접수 점검',
    });
    await page.goto(`/p/${id}/operate/inspect/${empty.id}`);
    await expect(failed).toContainText('검사할 사진이 없습니다.');
    await expect(page.locator('.run-counts')).toHaveCount(0);
    await page.getByRole('button', { name: '새 검사 준비' }).click();
    writeFileSync(join(input, 'blank.jpg'), '');
    await start();
    await expect(page.getByRole('button', { name: '확인 시작' })).toBeEnabled();
    await expect(page.getByText('점수 없음').first()).toBeVisible();
    await page.getByRole('button', { name: '검사 목록', exact: true }).click();
    const sub = join(input, 'nested');
    mkdirSync(sub);
    for (let i = 0; i < 5000; i += 1) writeFileSync(join(sub, i + '.png'), '');
    // 화면은 서버가 거절할 시작을 내주지 않는다. 서버의 거절은 같은 검사를 서버에 바로 요청해 확인한다
    await page.getByRole('radio', { name: '서버 폴더' }).check();
    await page.getByLabel('서버에 등록된 입력 폴더').selectOption('접수 점검');
    await expect(
      page.getByText(/사진이 5,000장보다 많아 한 번에 검사할 수 없습니다/),
    ).toBeVisible();
    await expect(page.getByRole('button', { name: '검사 시작', exact: true })).toBeDisabled();
    const run = await api<{ id: string }>(`/projects/${id}/models/${model}/inspections/folder`, {
      folder: '접수 점검',
    });
    await page.goto(`/p/${id}/operate/inspect/${run.id}`);
    await expect(failed).toContainText('5,000장, 4 GiB', { timeout: 60_000 });
    await page.reload();
    await expect(failed).toContainText('폴더를 나누어 검사하십시오.');
    await expect(page.locator('.run-counts')).toHaveCount(0);
    await expect(page.getByRole('button', { name: '새 검사 준비' })).toBeEnabled();
  } finally {
    await api('/server/inspection-folders/' + registered.id, undefined, 'DELETE');
  }
});

test('완료 표시 대기와 판정 대기를 구분하고 일시 정지 중 들어온 파일은 재개 후 확인한다', async ({
  page,
}) => {
  test.setTimeout(720_000);
  const { id, input, registered } = await folderProject('완료 대기');
  const runBase = `/projects/${id}/inspections/`;
  let run = '';
  try {
    await page.goto(`/p/${id}/operate/inspect/watch`);
    await page.getByLabel('서버에 등록된 입력 폴더').selectOption('완료 대기');
    await expect(page.getByText(/사진은 파일 하나에 한 장씩/)).toBeVisible();
    await page.locator('summary', { hasText: '고급 설정' }).click();
    await page.getByRole('radio', { name: /완료 표시/ }).check();
    await expect(page.getByText(/하위 폴더에는 별도 표시/)).toBeVisible();
    await page.getByLabel('안정화 대기 시간(초)').fill('0.5');
    await page.getByRole('button', { name: '실시간 검사 시작', exact: true }).click();
    const panel = page.locator('.watch-panel');
    await expect(panel).toBeVisible();
    run = runBase + new URL(page.url()).pathname.split('/').at(-1);
    const read = () => api<InspectionRun>(run);
    const markers = panel
      .getByText('완료 표시 대기 (미접수)', { exact: true })
      .locator('..')
      .locator('b');
    const pace = page.getByTestId('inspection-pace');
    await expect(markers).toHaveText('0');
    const file = join(input, 'item.png');
    writeFileSync(file + '.ready', '');
    utimesSync(file + '.ready', 0, 0);
    writeFileSync(file, partImage(810, true));
    await expect(markers).toHaveText('1');
    await expect(pace).toContainText('파일 1개의 완료 표시를 기다리는 중');
    expect(await read()).toMatchObject({
      queueLength: 0,
      waitingForMarker: 1,
      processed: 0,
      total: 0,
    });
    await page.getByRole('link', { name: '현황', exact: true }).click();
    const inputs = page.getByRole('region', { name: '입력', exact: true });
    await expect(inputs).toContainText('완료 표시 대기 1개');
    await expect(inputs).toContainText('오늘 판정 기록 없음');
    await inputs.getByRole('link', { name: /완료 대기 열기/ }).click();
    await test.step('입력 폴더가 바뀌면 중단 사실과 기존 검사를 보여 주고 복구한 뒤 이어 간다', async () => {
      const original = input + '-original';
      renameSync(input, original);
      mkdirSync(input);
      try {
        await expect(panel).toContainText('멈춤');
        await expect(panel).not.toContainText('받는 중');
        await expect(markers).toHaveText('—');
        await expect(page.getByRole('alert').filter({ hasText: '원인을 해결한 뒤' })).toBeVisible();
        await expect(panel.getByRole('button', { name: '감시 중지' })).toBeEnabled();
        await expect(panel.getByRole('button', { name: '다시 시작' })).toBeEnabled();
        await page.getByRole('link', { name: '현황', exact: true }).click();
        await expect(inputs).toContainText('멈춤');
        await expect(inputs).not.toContainText('실행 중인 실시간 검사가 없습니다.');
        await expect(inputs).not.toContainText('완료 표시 대기 1개');
        await expect(inputs.getByRole('link', { name: /완료 대기 열기/ })).toHaveAttribute(
          'href',
          '/p/' + id + '/operate/inspect/' + run.split('/').at(-1),
        );
        await page.goto(`/p/${id}/operate/inspect/watch`);
        await page.getByLabel('서버에 등록된 입력 폴더').selectOption('완료 대기');
        await expect(page.getByText(/선택한 입력 폴더를 사용하는 실시간 검사/)).toBeVisible();
        await expect(
          page.getByRole('button', { name: '실시간 검사 시작', exact: true }),
        ).toBeDisabled();
        await page.getByRole('button', { name: '열기', exact: true }).click();
        await expect(panel).toContainText('멈춤');
      } finally {
        rmdirSync(input);
        renameSync(original, input);
      }
      await panel.getByRole('button', { name: '다시 시작' }).click();
      await expect(panel).toContainText('받는 중');
      await expect(markers).toHaveText('1');
      await expect(pace).toContainText('파일 1개의 완료 표시를 기다리는 중');
    });
    await panel.getByRole('button', { name: '일시 정지' }).click();
    await expect(panel).toContainText('마지막으로 폴더를 확인했을 때');
    await test.step('먼저 연 창의 재개 요청이 다음 정지를 풀지 않는다', async () => {
      const other = await page.context().newPage();
      await other.goto(page.url());
      const second = other.locator('.watch-panel');
      await page.route(
        '**/watch/resume*',
        async (route) => {
          await second.getByRole('button', { name: '다시 시작' }).click();
          await second.getByRole('button', { name: '일시 정지' }).click();
          await expect(second.getByRole('button', { name: '다시 시작' })).toBeEnabled();
          await route.continue();
        },
        { times: 1 },
      );
      await panel.getByRole('button', { name: '다시 시작' }).click();
      await expect(panel.getByRole('alert')).toContainText('검사 중지 상태가 바뀌었으므로');
      expect((await read()).state).toBe('paused');
      await other.close();
    });
    writeFileSync(join(input, 'other.png'), partImage(815, false));
    await expect(panel.getByText(/완료 표시 대기 .*마지막 확인 기준/)).toBeVisible();
    // 누르는 순간 돌던 폴더 확인 한 번은 끝까지 간다: 그 확인이 새 파일까지 보았으면 2개다. 판정은 하지 않는다.
    const paused = await read();
    expect(paused).toMatchObject({ state: 'paused', processed: 0 });
    expect([1, 2]).toContain(paused.waitingForMarker);
    await panel.getByRole('button', { name: '다시 시작' }).click();
    await expect(markers).toHaveText('2');
    writeFileSync(file + '.ready', '');
    await expect
      .poll(read, { timeout: 60_000 })
      .toMatchObject({ waitingForMarker: 1, queueLength: 0, processed: 1 });
    writeFileSync(join(input, '.batch.ready'), '');
    await expect
      .poll(read, { timeout: 60_000 })
      .toMatchObject({ waitingForMarker: 0, queueLength: 0, processed: 2 });
    await expect(pace).toContainText('새 사진을 기다리는 중');
    const sub = join(input, 'next');
    mkdirSync(sub);
    writeFileSync(join(sub, 'third.png'), partImage(819, true));
    await expect(markers).toHaveText('1');
    await panel.getByRole('button', { name: '일시 정지' }).click();
    await expect(panel.getByRole('button', { name: '다시 시작' })).toBeVisible();
    await panel.getByRole('button', { name: '감시 중지' }).click();
    const dialog = page.getByRole('alertdialog');
    await expect(dialog).toContainText(
      '마지막 폴더 확인 뒤에 들어온 파일은 대기 수에 포함되지 않습니다.',
    );
    await dialog.getByRole('button', { name: '중지', exact: true }).click();
    await expect(
      page.getByText(/완료 표시를 기다리던 파일 1개는 접수되지 않았습니다/),
    ).toBeVisible();
    expect(await read()).toMatchObject({
      state: 'aborted',
      waitingForMarker: 1,
      queueLength: 0,
      total: 2,
      processed: 2,
    });
    run = '';
  } finally {
    await releaseFolder(registered.id, run);
  }
});

test('같은 사진은 건너뜀으로 기록하고 세 장 연속이면 카메라와 부품 확인을 안내한다', async ({
  page,
}) => {
  test.setTimeout(720_000);
  const folder = '연속 사진 확인';
  const { id, input, registered } = await folderProject(folder);
  const base = '/projects/' + id;
  const path = '/p/' + id + '/operate';
  let run = '';
  try {
    await page.goto(path + '/inspect/watch');
    await page.getByLabel('서버에 등록된 입력 폴더').selectOption(folder);
    await page.locator('summary', { hasText: '고급 설정' }).click();
    await page.getByLabel('안정화 대기 시간(초)').fill('0.5');
    await page.getByRole('button', { name: '실시간 검사 시작', exact: true }).click();
    const panel = page.locator('.watch-panel');
    await expect(panel).toBeVisible();
    const live = page.url();
    run = base + '/inspections/' + new URL(live).pathname.split('/').at(-1);
    const read = () => api<InspectionRun>(run);
    const put = (name: string, n: number) => writeFileSync(join(input, name), partImage(n, false));
    put('첫째.png', 101);
    await expect.poll(async () => (await read()).processed, { timeout: 60_000 }).toBe(1);
    put('둘째.png', 102);
    await expect.poll(async () => (await read()).processed, { timeout: 60_000 }).toBe(2);
    put('중복.png', 101);
    const skipped = page.getByRole('region', { name: '같은 내용으로 건너뜀' });
    await expect(skipped).toContainText('같은 내용이라 건너뜀 1장', { timeout: 30_000 });
    await expect(skipped).toContainText('중복.png');
    await expect(skipped).toContainText('판정하지 않았습니다');
    await expect(skipped).not.toContainText('카메라가 멈췄을 수 있습니다');
    put('연속1.png', 103);
    put('연속2.png', 103);
    put('연속3.png', 103);
    const alert = '카메라가 멈췄을 수 있습니다. 같은 사진이 3장 연속 들어왔습니다.';
    await expect(skipped).toContainText(alert, { timeout: 30_000 });
    await expect(skipped).toContainText('같은 내용이라 건너뜀 3장');
    await expect(skipped.getByRole('listitem')).toHaveText(['연속3.png', '연속2.png', '중복.png']);
    await expect(
      panel.getByText('같은 내용으로 건너뜀', { exact: true }).locator('..').locator('b'),
    ).toHaveText('3');
    expect(await read()).toMatchObject({
      total: 3,
      processed: 3,
      queueLength: 0,
      duplicateFrames: { skipped: 3, consecutive: 3 },
    });
    await skipped.getByRole('link', { name: '이 프로젝트에서 건너뛴 기록 보기' }).click();
    const table = page.locator('table.decision-table');
    const rows = table.locator('tbody tr');
    await expect(rows).toHaveCount(3);
    for (const name of ['중복.png', '연속2.png', '연속3.png']) {
      const row = rows.filter({ hasText: name });
      await expect(row.getByRole('cell', { name: '건너뜀', exact: true })).toBeVisible();
      await expect(row).toContainText(
        '먼저 들어온 사진과 내용이 같아 건너뛰었습니다. 이 파일은 판정하지 않았습니다.',
      );
      await expect(row.getByRole('cell', { name: '합격', exact: true })).toHaveCount(0);
    }
    await page.goto(path);
    const warning = page.getByRole('status').filter({ hasText: alert }).first();
    await expect(warning).toBeVisible();
    await expect(warning).toContainText(folder);
    await page.goto(live);
    await expect(skipped).toContainText(alert);
    await panel.getByRole('button', { name: '감시 중지' }).click();
    await page.getByRole('alertdialog').getByRole('button', { name: '중지', exact: true }).click();
    await expect.poll(async () => (await read()).state).toBe('aborted');
    await expect(skipped).toContainText('같은 내용이라 건너뜀 3장');
    run = '';
  } finally {
    await releaseFolder(registered.id, run);
  }
});

test('검사하기 전에 덮어쓴 사진을 재검으로 남기고 처리 내용을 적어 닫는다', async ({ page }) => {
  test.setTimeout(720_000);
  const { id, input, registered, model } = await folderProject('같은 이름');
  let run = '';
  try {
    const started = await api<{ id: string }>(
      `/projects/${id}/models/${model}/inspections/watch`,
      { folder: '같은 이름', publication: 'rename', quietSeconds: 4 },
      'POST',
    );
    run = `/projects/${id}/inspections/${started.id}`;
    const read = () => api<InspectionRun>(run);
    await page.goto(`/p/${id}/operate/inspect/${started.id}`);
    const panel = page.locator('.watch-panel');
    await expect(panel).toBeVisible();
    const notice = page.locator('.replaced-photos');
    await expect(notice).toHaveCount(0);
    // 이름을 바꿔 넣은 파일은 서버가 링크로 확보한다. 장비가 같은 파일을 제자리에서 다시 쓰면 확보한 사진도 바뀐다.
    const publish = async (seed: number, before: number) => {
      const photo = Buffer.concat([partImage(seed, false), Buffer.alloc(4000 - before * 2000)]);
      if (before) writeFileSync(join(input, 'part.png'), photo);
      else {
        writeFileSync(join(input, 'part.tmp'), photo);
        renameSync(join(input, 'part.tmp'), join(input, 'part.png'));
      }
      await expect
        .poll(read, { timeout: 60_000 })
        .toMatchObject(
          before ? { queueLength: 1, replacedPhotos: { count: before } } : { queueLength: 1 },
        );
    };
    await publish(901, 0);
    await publish(902, 1);
    await publish(903, 2);
    await expect.poll(read, { timeout: 60_000 }).toMatchObject({ total: 3, processed: 3 });
    const shown = async () => {
      await expect(notice).toContainText('검사하기 전에 바뀌거나 없어진 사진 2장');
      await expect(notice).toContainText('부품마다 다른 이름으로 저장하도록');
      await expect(notice.getByRole('listitem')).toHaveCount(2);
      await expect(notice.getByRole('listitem').first()).toHaveText(
        /part\.png · 처음 확인 .*:\d\d:\d\d · 바뀜 .*:\d\d:\d\d · 사본을 만드는 동안 사진이 바뀜/,
      );
    };
    await shown();
    const tile = (label: string) =>
      panel.getByText(label, { exact: true }).locator('..').locator('b');
    await expect(tile('검사하지 못함 (사진 없음)')).toHaveText('2');
    await expect(tile('처리한 사진 (재검 포함)')).toHaveText('1');
    if (process.env.MV_E2E_SHOTS)
      await page.screenshot({ path: join(process.env.MV_E2E_SHOTS, 'live.png'), fullPage: true });
    await page.getByRole('radio', { name: /^전체/ }).check();
    await expect(page.locator('[data-inspection-row="1"]')).toContainText('재검');
    await page.locator('[data-inspection-row="1"]').getByRole('button').click();
    await expect(page.locator('.review')).toContainText('이 사진을 검사하지 못했습니다');
    await expect(page.locator('.review-image')).not.toContainText('불러오는 중');
    await expect(page.locator('.review-image').getByRole('button')).toHaveCount(0);
    if (process.env.MV_E2E_SHOTS)
      await page.screenshot({ path: join(process.env.MV_E2E_SHOTS, 'row.png'), fullPage: true });
    // 볼 사진이 없으므로 판정 단추가 없고, 부품을 어떻게 처리했는지 적어 닫기만 한다.
    const review = page.locator('.review');
    await expect(review.getByRole('button', { name: /합격|불합격/ })).toHaveCount(0);
    const close = review.getByRole('button', { name: '처리 완료로 닫기' });
    await expect(close).toBeDisabled();
    await review.getByLabel('부품 처리 내용').fill('부품을 다시 촬영해 검사함');
    await expect(close).toBeEnabled();
    await close.click();
    await page.getByRole('button', { name: '목록으로', exact: true }).click();
    await expect(page.locator('[data-inspection-row="1"]')).toContainText(
      '처리 완료 · 검사하지 못함',
    );
    const closed = (await api<{ items: InspectionRow[] }>(run + '/photos')).items[0]!;
    expect(closed).toMatchObject({ verdict: 'REVIEW', decision: null });
    expect(closed.handled?.note).toBe('부품을 다시 촬영해 검사함');
    expect(await read()).toMatchObject({ total: 3, replacedPhotos: { count: 2 } });
    await api(run + '/cancel', {}, 'POST');
    await expect.poll(async () => (await read()).state).toBe('aborted');
    await page.reload();
    await expect(panel).toHaveCount(0);
    await shown();
    if (process.env.MV_E2E_SHOTS)
      await page.screenshot({ path: join(process.env.MV_E2E_SHOTS, 'result.png'), fullPage: true });
  } finally {
    await releaseFolder(registered.id, run);
  }
});
