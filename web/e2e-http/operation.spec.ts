import { expect, test } from '@playwright/test';
import { colourImage, grayTiff, partImage, png } from './images';
import {
  api,
  call,
  confirmScratchStart,
  expectLedgerName,
  resultWhileMoving,
  trainFast,
  until,
  upload,
} from './site-helpers';
import { expectNoRawIds } from '../e2e/rawIds';
import { confirmKey } from '../e2e/confirm';
import type { InspectionPage, OperationsStatus } from '../src/api/generated';

// 진짜 백엔드에서 학습 직후에는 운영 모델이 없고 화면과 서버 모두 실시간 검사를 막는다.
// 경고가 있는 모델은 사유를 적어야 지정되고 그 기록이 이력에 남는다.
// 합성 PNG에 정상 이름을 두지 않아 비교할 검증 불량이 없는 경고를 늘 만든다.
test('운영 모델: 지정하지 않으면 실시간 검사가 막히고, 경고를 보고 사유와 함께 지정하면 이력에 남는다', async ({
  page,
}) => {
  test.setTimeout(900_000);
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));

  // 반복 실행은 같은 서버를 쓰므로 이어하기에서 이번 프로젝트만 찾는다.
  const projectName = `e2e 운영 모델 (${test.info().repeatEachIndex + 1})`;
  const { id } = await api<{ id: string }>('/projects', {
    name: projectName,
    task: 'classification',
  });
  await upload(
    id,
    Array.from({ length: 20 }, (_, i) => ({
      name: i + '.png',
      path: (i < 10 ? '갑' : '을') + '/' + i + '.png',
      buffer: partImage(i + 40, i >= 10),
    })),
  );
  const model = await trainFast(id);
  const project = await api<{ activeModelId: string | null }>(`/projects/${id}`);
  expect(project.activeModelId).toBeNull();

  // 서버: 지정한 적이 없는 모델로는 실시간 검사를 접수하지 않는다
  const refused = await call<{ code: string; message: string }>(
    `/projects/${id}/models/${model}/inspections/watch`,
    { method: 'POST', json: { folder: '라인 1 입고', quietSeconds: 0.5 } },
  );
  expect(refused.status).toBe(409);
  expect(refused.body.code).toBe('model_not_designated');
  expect(refused.body.message).toContain('운영 모델');

  const modelList = new RegExp(`/api/v2/projects/${id}/models(?:\\?.*)?$`);
  await page.route(modelList, (route) => route.fulfill({ status: 503, json: {} }));
  await page.goto(`/p/${id}/operate`);
  await expect(page.getByRole('alert')).toContainText('모델 목록을 불러오지 못했습니다.');
  await page.unroute(modelList);
  // 앞 화면이 보낸 요청의 답을 새 화면의 답으로 읽지 않도록 빈 화면을 거친다.
  await page.goto('about:blank');
  // 운영 모델이 없을 때도 서버의 저장 공간·백업 경고는 상태 영역에 함께 남는다.
  const statusRead = page.waitForResponse(`**/projects/${id}/operations-status`);
  await page.goto(`/p/${id}/operate`);
  const status: OperationsStatus = await (await statusRead).json();
  expect(status.activeModelId).toBeNull();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('운영 현황');
  const guide = page
    .getByRole('status')
    .filter({ hasText: '운영 모델을 지정하면 운영을 시작합니다' });
  await expect(guide.getByRole('button', { name: '결과 확인으로' })).toBeVisible();
  const issues = status.storageIssues ?? [];
  const state = page.getByRole('region', { name: '상태', exact: true });
  await expect(state).toHaveCount(issues.length ? 1 : 0);
  await expect(state.getByRole('status')).toHaveCount(issues.length);
  if (issues.includes('backup_overdue'))
    await expect(state).toContainText('예정된 시간 안에 백업이 완료되지 않았습니다.');

  // 화면: 실시간 검사 시작 화면이 이유와 할 일을 말하고 시작 단추를 막는다
  await page.goto(`/p/${id}/operate/inspect`);
  const main = page.locator('#main');
  await expect(page.getByRole('heading', { name: /비운영 검사 모델/ })).toBeVisible();
  await expect(main).toContainText(
    '사진을 종류별로 분류합니다. 합격과 불합격은 판정하지 않습니다.',
  );
  await expect(main).not.toContainText('양품/불량 분류');
  await expect(main).not.toContainText('자동 합격 기준은 운영 현황');
  await page.getByRole('button', { name: '실시간 검사 시작하기' }).click();
  await expect(main).toContainText('입력 폴더에 들어오는 사진을 종류별로 분류합니다.');
  await expect(main).not.toContainText('자동 합격 여부는');
  await expect(page.getByRole('heading', { level: 1, name: '실시간 검사' })).toBeVisible();
  await expect(page.getByText('운영 모델을 먼저 지정하십시오')).toBeVisible();
  const startWatch = page.getByRole('button', { name: '실시간 검사 시작', exact: true });
  await expect(startWatch).toBeDisabled();

  // 결과 화면: 운영 모델이 없다고 말하고, 지정 단추(확인 창)와 이동 링크는 다른 이름이다
  await page.getByRole('button', { name: '결과 화면으로' }).click();
  const title = page.locator('.result-title');
  const recordFold = page.locator('details', { has: page.locator('.model-record') }).last();
  await expect(title).toContainText('운영 모델 아님');
  // 제목은 모델의 이름이다. 프로젝트의 이름은 어느 화면에서나 머리글에 있다.
  await expect(page.locator('header .proj')).toHaveText(projectName);
  await expect(page.getByTestId('decision-strip')).toContainText('종류 분류');
  // 긴 사진의 양쪽 끝도 판독 대상이다. 축소한 전체와 100% 원본을 같은 위치에서 확인한다.
  const choose = page.waitForEvent('filechooser');
  await main.getByRole('button', { name: '사진 선택', exact: true }).click();
  await (
    await choose
  ).setFiles({
    name: '끝단 확인.png',
    mimeType: 'image/png',
    buffer: png(
      512,
      (x) => (x < 50 ? [245, 17, 19] : x > 465 ? [6, 90, 225] : [188, 189, 188]),
      128,
    ),
  });
  const judged = page.locator('#testres');
  await expect(judged).toContainText('끝단 확인.png');
  await expect(judged).toContainText('이 판정은 검사 기록에 남지 않습니다.');
  await expect(judged.getByRole('link')).toHaveCount(0);
  const photo = judged.getByRole('img', { name: '판정한 사진' });
  await expect(photo).toHaveJSProperty('naturalWidth', 512);
  await expect(photo).toHaveCSS('object-fit', 'contain');
  await judged.getByRole('button', { name: '끝단 확인.png 크게 보기' }).click();
  const zoom = page.getByRole('dialog');
  await expect(zoom.locator('.zs-coord')).toHaveAttribute('title', /원본 512 × 128 px/);
  await expect(zoom).toContainText('단일 사진 판정 · 검사 기록 없음');
  await zoom.getByRole('button', { name: '100%' }).click();
  const full = zoom.locator('.zs-photo').first();
  await expect(full).toHaveJSProperty('naturalWidth', 512);
  const box = (await full.boundingBox())!;
  expect(box.width).toBeCloseTo(512);
  await page.mouse.move(Math.ceil(box.x + 22), Math.ceil(box.y + 64));
  await expect(zoom.locator('.zs-pixel')).toHaveText('R 245 G 17 B 19');
  await page.mouse.move(Math.ceil(box.x + 480), Math.ceil(box.y + 64));
  await expect(zoom.locator('.zs-pixel')).toHaveText('R 6 G 90 B 225');
  await page.keyboard.press('Escape');
  // 브라우저에서 TIFF를 직접 열지 못해도 이 판정의 사진과 흠집을 확인할 수 있다.
  const cached = [] as string[];
  page.on('request', (request) => {
    const url = new URL(request.url());
    if (url.pathname.includes('/explanations/uploads/')) cached.push(url.pathname);
  });
  const reading = page.waitForResponse((r) => {
    const url = new URL(r.url());
    return (
      url.pathname.endsWith(`/models/${model}/predict`) &&
      url.searchParams.get('explain') === 'true'
    );
  });
  const tiff = page.waitForEvent('filechooser');
  await main.getByRole('button', { name: '사진 선택', exact: true }).click();
  await (
    await tiff
  ).setFiles({ name: '흠집.tif', mimeType: 'image/tiff', buffer: grayTiff(512, 128) });
  await expect(judged).toContainText('흠집.tif');
  const tiffSource = (await (await reading).json()).originalUrl;
  // 서버에 사진을 남기지 않는 판정이다. 브라우저는 이 응답의 PNG만 쓴다.
  expect(tiffSource).toMatch(/^data:image\/png;base64,iVBORw0KGgo/);
  await expect(photo).toHaveAttribute('src', tiffSource);
  await expect(photo).toHaveJSProperty('naturalHeight', 128);
  await expect(photo).toHaveJSProperty('naturalWidth', 512);
  await judged.getByRole('button', { name: '흠집.tif 크게 보기' }).click();
  await zoom.getByRole('button', { name: '100%' }).click();
  await expect(full).toHaveJSProperty('naturalWidth', 512);
  const tiffBox = (await full.boundingBox())!;
  expect(tiffBox.width).toBeCloseTo(512);
  expect(tiffBox.height).toBeCloseTo(128);
  expect(cached).toEqual([]);
  await page.mouse.move(Math.ceil(tiffBox.x + 130), Math.ceil(tiffBox.y + 64));
  await expect(zoom.locator('.zs-pixel')).toHaveText('R 43 G 43 B 43');
  await page.keyboard.press('Escape');
  const depth = page.waitForEvent('filechooser');
  await main.getByRole('button', { name: '사진 선택', exact: true }).click();
  await (
    await depth
  ).setFiles({ name: '단색.tif', mimeType: 'image/tiff', buffer: grayTiff(512, 128, 16) });
  await expect(judged.getByRole('alert')).toContainText('8비트');
  await expect(judged).not.toContainText('흠집.tif');
  await expect(judged.getByRole('img')).toHaveCount(0);
  await main.getByRole('button', { name: '운영 모델로 지정…' }).click();

  const dialog = page.getByRole('alertdialog');
  await expect(dialog.getByRole('heading', { name: '운영 모델 지정' })).toBeVisible();
  // 숫자 먼저: 바뀌는 모델 한 줄, 검증 결과 표, 판단 한 줄(경고 제목), 사유. 설명 전문은 자세히 안에 있다
  await expect(dialog.getByText('지금 운영 모델').first()).toBeVisible();
  await expect(dialog.getByRole('rowheader', { name: '놓친 불량' })).toHaveCount(0);
  await expect(dialog).not.toContainText('비교할 검증 불량이 없습니다');
  const validation = dialog.getByRole('row', { name: /^검증 사진/ });
  const testPhotos = dialog.getByRole('row', { name: /^시험 사진/ });
  await expect(validation.getByRole('rowheader')).toBeVisible();
  await expect(validation.getByRole('cell')).toHaveText(/^6장 중 오분류 \d+장$/);
  await expect(testPhotos.getByRole('cell')).toHaveText('기록 없음');
  // 경고 한 줄이 먼저 서고, 나머지는 그 아래의 접은 칸에 한 번 있다
  const warning = dialog.locator('.dd-verdict');
  await expect(warning.getByRole('status')).toHaveText('지정 사유가 필요합니다.');
  await warning.locator('summary').click();
  await expect(
    warning.getByText('종류별 분류 결과를 검토한 뒤 이 모델을 사용할 이유를 적으십시오.'),
  ).toBeVisible();
  await expect(dialog.getByTestId('designation-daily')).toBeVisible();
  await expect(dialog.getByTestId('designation-daily')).toContainText(
    '합격과 불합격은 판정하지 않습니다.',
  );
  await expect(dialog).not.toContainText('합격 후보도 사람이 확인');
  await dialog.getByText('자세히: 바뀌는 것과 판정 기준').click();
  await expect(dialog.getByRole('heading', { name: '바뀌는 것' })).toBeVisible();
  await expect(
    dialog.getByText(
      '오분류는 예측한 종류가 이름표와 다른 사진입니다. 종류 분류에는 자동 합격 기준을 적용하지 않습니다.',
      {
        exact: true,
      },
    ),
  ).toBeVisible();
  const confirm = dialog.getByRole('button', { name: '운영 모델로 지정', exact: true });
  // 모델은 서버가 지은 하나의 표시 이름과 짧은 번호로 불린다 (결과 화면·확인 창·모델 목록·이력이 같다)
  const listed = await api<{
    items: {
      id: string;
      displayName: string;
      metrics: { val: { total: number; correct: number }; test: null };
    }[];
  }>(`/projects/${id}/models`);
  const candidate = listed.items.find((i) => i.id === model)!;
  const shared = candidate.displayName;
  expect(candidate.metrics.test).toBeNull();
  const valSplit = candidate.metrics.val;
  expect(valSplit.total).toBe(6);
  expect(valSplit.correct).toEqual(expect.any(Number));
  await expect(validation.getByRole('cell')).toHaveText(
    `${valSplit.total}장 중 오분류 ${valSplit.total - valSplit.correct}장`,
  );
  const number = model.replace(/^job_/, '').slice(0, 6);
  await expect(dialog.locator('strong').first()).toHaveText(shared);
  await expect(dialog).toContainText(`번호 ${number}`);
  await expect(page.locator('.result-title')).toContainText(shared);
  await expect(page.locator('.result-title')).toContainText(`번호 ${number}`);
  await expectNoRawIds(page, '결과 화면과 지정 확인 창');
  await expect(confirm).toBeDisabled();
  await expect(dialog.getByText('지정 사유를 두 글자 이상 적으십시오.')).toBeVisible();
  expect((await api<{ activeModelId: string | null }>(`/projects/${id}`)).activeModelId).toBeNull();
  // 서버도 사유 없는 지정을 거절한다
  const noReason = await call<{ code: string }>(`/projects/${id}/models/${model}/active`, {
    method: 'PUT',
    json: {},
  });
  expect(noReason.status).toBe(422);
  expect(noReason.body.code).toBe('reason_required');
  await dialog.getByLabel('지정 사유 (필수)').fill('양품 이름표를 정하기 전 시험 운영');
  await confirm.click();
  await expect(dialog).toHaveCount(0);
  await expect(page.getByText('운영 모델을 지정했습니다.', { exact: false })).toBeVisible();
  await expect(title).toContainText('운영 중');

  const activeFile = page.waitForEvent('filechooser');
  await main.getByRole('button', { name: '사진 선택', exact: true }).click();
  await (
    await activeFile
  ).setFiles({ name: '확인.png', mimeType: 'image/png', buffer: partImage(504, false) });
  await expect(judged).toContainText('이 판정은 검사 기록에 남지 않습니다.');
  await expect(judged).not.toContainText(/비운영 검사|재검/);
  await expect(
    judged.getByRole('link', { name: '기록을 남기려면 폴더 검사를 시작하십시오.' }),
  ).toHaveAttribute('href', `/p/${id}/operate/inspect`);
  // 지정 이력: 표 한 줄에 누가·언제·무엇을·왜·경고가 남는다
  await recordFold.getByText('운영 모델과 평가 기록 보기', { exact: true }).click();
  await page.getByText('지정 이력 보기').click();
  const history = page.getByRole('table', { name: /운영 모델 지정 이력/ });
  const row = history.locator('tbody tr');
  await expect(row).toHaveCount(1);
  await expect(row).toContainText('지정');
  await expect(row).toContainText('양품 이름표를 정하기 전 시험 운영');
  await expect(row).toContainText('경고');
  await expect(row).toContainText('종류 분류');
  await expect(row).not.toContainText(/합격 후보 재검|기준 미충족/);
  await expect(row.getByRole('cell').last()).toHaveCSS('display', 'table-cell');
  await expect(row.getByRole('rowheader')).toContainText(`${shared} · 번호 ${number}`);
  await expectNoRawIds(page, '지정 이력');
  const report = title.locator('.report-box');
  await report.getByRole('button', { name: '모델 결과 보고서' }).click();
  const csv = report.getByRole('button', { name: '모델 평가 집계 CSV 내려받기' });
  await expect(csv).toBeVisible({ timeout: 15_000 });
  await expect(report).not.toContainText('놓친 불량');
  await expect(report).not.toContainText('자동 합격 근거');
  const downloading = page.waitForEvent('download');
  await csv.click();
  expect((await downloading).suggestedFilename()).toMatch(/\.csv$/i);
  await expect(report).toContainText('CSV 파일 내려받기를 시작했습니다.');
  await recordFold.getByRole('button', { name: '검사 영향 확인' }).click();
  await expect(
    page.getByText(/보정 전후의 불량 오분류와 과검출을 비교할 수 없습니다/),
  ).toBeVisible();
  await expect(page.getByRole('button', { name: '검사 영향 확인 실행' })).toHaveCount(0);

  await page.goto(`/p/${id}/operate/model`);
  await expect(page.locator('table.model-table tr.in-use .model-title')).toHaveText(shared);
  await expectNoRawIds(page, '모델 목록');
  await page.goto(`/p/${id}/operate`);
  await expect(page.getByRole('region', { name: '상태' })).toContainText(shared);
  await expectNoRawIds(page, '운영 현황');
  const record = await api<{
    activeModelId: string;
    items: { modelId: string; reason: string; warning: string; actor: string }[];
  }>(`/projects/${id}/designations`);
  expect(record.activeModelId).toBe(model);
  expect(record.items).toEqual([
    expect.objectContaining({
      modelId: model,
      reason: '양품 이름표를 정하기 전 시험 운영',
      warning: 'no_defect_comparison',
    }),
  ]);

  await page.goto('/');
  const home = page.getByRole('region', { name: '이어하기' });
  await expect(home).toHaveAttribute('aria-busy', 'false');
  const sorting = home.locator('.recent-row').filter({ hasText: projectName });
  if (!(await sorting.count())) await home.getByRole('button', { name: /모두 보기/ }).click();
  await expect(sorting).toContainText('종류 분류');
  await expect(sorting).not.toContainText('자동 합격');
  await expect(page.locator('.pass-line').filter({ hasText: projectName })).toHaveCount(0);

  await page.goto(`/p/${id}/settings`);
  await expect(page.locator('.page-head .lead')).toHaveText(
    '이 프로젝트의 검사 기준, 이름표 품질과 검사 영역을 관리합니다.',
  );
  await expect(page.getByText(/종류 분류에는 자동 합격 기준을 적용하지 않습니다/)).toBeVisible();
  const targets = page.locator('#pass-targets');
  await expect(targets).toBeHidden();
  await page.getByText('양품·불량 분류를 위한 기준 설정').click();
  await expect(targets).toBeVisible();
  await page.goto(`/p/${id}/settings#pass-targets`);
  await page.reload();
  await expect(targets).toBeVisible();

  // 지정한 뒤에는 실시간 검사 시작 화면이 막지 않는다
  await page.goto(`/p/${id}/operate/inspect`);
  await expect(page.getByRole('heading', { name: /운영 모델/ })).toBeVisible();
  await expect(page.getByRole('heading', { name: /비운영 검사 모델/ })).toHaveCount(0);
  await page.getByRole('button', { name: '실시간 검사 시작하기' }).click();
  await expect(page.getByText('운영 모델을 먼저 지정하십시오')).toHaveCount(0);
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('라인 1 입고');
  await expect(startWatch).toBeEnabled();
  // 복사 폴더의 설명은 고급 설정에 접혀 있다
  await page.locator('summary', { hasText: '고급 설정' }).click();
  await expect(page.getByText(/분류한 사진은 ‘분류 · 이름표’ 폴더에/)).toBeVisible();

  // 운영 모델로 사진 3장을 검사하면 운영 현황이 할 일과 오늘의 수를 결정 기록에서 센다
  const form = new FormData();
  for (const i of [0, 1, 2])
    form.append('files', new Blob([new Uint8Array(partImage(900 + i, i === 2))]), `운영${i}.png`);
  const started = await call<{ id: string; trial: boolean }>(
    `/projects/${id}/models/${model}/inspections/upload`,
    { method: 'POST', body: form },
  );
  expect(started.status).toBeLessThan(300);
  expect(started.body.trial).toBe(false);
  await until(
    '운영 검사',
    () =>
      api<{ processed: number; state: string }>(`/projects/${id}/inspections/${started.body.id}`),
    (r) => r.processed === 3 && r.state !== 'running' && r.state !== 'accepted',
  );
  await page.goto(`/p/${id}/operate`);
  // 종류 분류에는 자동 합격 기준이 없고, 이 버전은 나중의 기준을 미리 정하는 칸도 두지 않는다. 양품 이름표로 가는 길은 남는다.
  await expect(page.getByText('양품·불량 분류를 위한 기준 설정', { exact: true })).toHaveCount(0);
  await expect(
    page.getByRole('link', { name: '사진과 이름표에서 양품 이름표 확인' }),
  ).toBeVisible();
  const headings = main.getByRole('heading', { level: 2 });
  const overview = ['지금 할 일', '상태', '입력', '오늘 검사', '운영 추이', '변화 감지'];
  const criterion = main.getByRole('heading', { level: 3, name: '자동 합격 기준', exact: true });
  await expect(page.locator('#main h2')).toHaveText(overview);
  await expect(headings).toHaveText(overview);
  await expect(criterion).toHaveCount(0);
  await expect(page.getByRole('region', { name: '상태' })).toContainText('지정 이력 보기');
  // 자동 불합격 중지 알림은 서버가 남긴 중지 기록으로 reject-stop.spec.ts에서 확인한다.
  const list = `**/projects/${id}/inspections?archive=*`;
  await page.route(list, (route) => route.abort('connectionreset'));
  await page.reload();
  await expect(page.getByRole('region', { name: '지금 할 일' })).toContainText(
    '확인 대기 장수와 실시간 검사 상태를 확인할 수 없습니다',
  );
  await expect(page.getByRole('region', { name: '입력' })).toContainText(
    '실시간 검사가 실행 중인지 확인할 수 없습니다.',
  );
  await page.unroute(list);
  await page.getByRole('button', { name: '검사 목록 다시 불러오기', exact: true }).click();
  await expect(page.getByRole('region', { name: '입력' })).toContainText(
    '실행 중인 실시간 검사가 없습니다',
  );
  const today = page.getByRole('region', { name: '오늘 검사' });
  await expect(today.locator('.op-stats > div').first()).toContainText('3장');
  await expect(page.getByText(/종류 분류에는 자동 합격 기준을 적용하지 않습니다/)).toBeVisible();
  // 지금 할 일은 서버의 남은 재검 수와 같다 (양품 이름표가 없는 이 프로젝트는 종류 분류라 재검이 없을 수 있다)
  const done = await api<{ reviewCount: number }>(`/projects/${id}/inspections/${started.body.id}`);
  const tally = today.locator('.op-stats > div');
  await expect(tally.filter({ hasText: '재검 판정' })).toContainText(`${done.reviewCount}장`);
  if (done.reviewCount < 3)
    await expect(tally.filter({ hasText: '종류 분류' })).toContainText(`${3 - done.reviewCount}장`);

  // The tabs keep the successful query in memory. A failed refresh must hide the previous figures.
  // This release offers no line, so the inputs name no line requests at all.
  const inputs = page.getByRole('region', { name: '입력' });
  await expect(inputs).toContainText('실행 중인 실시간 검사가 없습니다');
  await expect(inputs).not.toContainText('오늘 받은 요청');
  const sections = page.getByRole('navigation', { name: '운영 묶음' });
  await sections.getByRole('link', { name: '검사', exact: true }).click();
  await expect(today).toHaveCount(0);
  const summary = new RegExp(`/api/v2/projects/${id}/decision-summary[?]start=`);
  await page.route(summary, (route) => route.fulfill({ status: 503, json: {} }));
  await sections.getByRole('link', { name: '현황' }).click();
  await expect(today.getByRole('alert').locator('span')).toHaveText(
    '오늘 판정을 불러오지 못했습니다.',
  );
  await expect(tally).toHaveCount(0);
  await expect(inputs).not.toContainText('오늘 받은 요청');
  await page.unroute(summary);
  await page.route(
    summary,
    (route) =>
      route.fulfill({
        json: {
          inspected: 2,
          passed: 0,
          failed: 0,
          waiting: 2,
          sorted: 0,
          confirmed: 0,
          trial: 0,
          lineLast: null,
          lastByWatch: {},
          unreadable: [],
          uncounted: 1,
          uncountedRecords: ['part-7'],
        },
      }),
    { times: 1 },
  );
  // One record that cannot be counted is named. The others are counted, as a lower bound.
  await today.getByRole('button', { name: '다시 시도' }).click();
  await expect(today).toContainText(
    '내용을 확인할 수 없는 결정 기록 1건을 아래 수에 넣지 않았습니다.',
  );
  await expect(today.getByRole('list', { name: '집계에 넣지 않은 결정 번호' })).toHaveText(
    'part-7',
  );
  await expect(tally.first()).toContainText('2장 이상');
  await page.reload();
  await expect(tally.first()).toContainText('3장');
  const date = (await today.innerText()).match(/\d{4}-\d{2}-\d{2} 00:00/)![0].slice(0, 10);
  await today.getByRole('link', { name: '기록 보기' }).click();
  await expect(page.getByLabel('시작일')).toHaveValue(date);
  await expect(page.getByLabel('종료일')).toHaveValue(date);
  await expect(page.locator('.decision-position')).toContainText('최신 기록부터');
  await expect(page.locator('.decision-table tbody tr')).toHaveCount(3);
  await sections.getByRole('link', { name: '현황' }).click();
  const todo = page.getByRole('region', { name: '지금 할 일' });
  if (done.reviewCount > 0) {
    await expect(todo).toContainText(`재검 ${done.reviewCount}장`);
    await todo.getByRole('button', { name: /확인 시작/ }).click();
    await expect(page).toHaveURL(new RegExp(`/operate/inspect/${started.body.id}$`));
  } else await expect(todo).toContainText('확인할 사진이 없습니다.');

  await page.goto(`/p/${id}/operate/inspect/${started.body.id}`);
  await expect(page.getByRole('heading', { name: '검사한 사진' })).toBeVisible();
  await expect(page.locator('.run-table')).not.toContainText('불량 가능성');
  await page.getByText('이 검사의 판정 기준', { exact: true }).click();
  if (done.reviewCount === 0) {
    await expect(page.getByRole('radio', { name: '전체 3', exact: true })).toBeChecked();
    await expect(page.locator('.run-table tbody tr')).toHaveCount(3);
  }
  await expect(page.getByText(/종류 예측: 확신도/)).toBeVisible();
  await expect(page.locator('#main')).not.toContainText('합격 후보도 사람이 확인');
  if (done.reviewCount > 0) {
    await expect(page.getByText(/사진을 한 장씩 보고 종류를 확정합니다/)).toBeVisible();
    await page.getByRole('button', { name: '확인 시작', exact: true }).click();
    await expect(page.getByText(/재검 사진부터 번호 순으로 확인합니다/)).toBeVisible();
    await expect(page.getByRole('button', { name: '종류 확정 · 갑' })).toBeVisible();
    await expect(page.locator('.review')).not.toContainText('불량 가능성');
    await page.getByRole('button', { name: '목록으로', exact: true }).click();
  }

  // 기록: 이 프로젝트의 결정 기록
  await page
    .getByRole('navigation', { name: '운영 묶음' })
    .getByRole('link', { name: '결정 기록' })
    .click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('결정 기록');
  await expect(page.locator('table.decision-table tbody tr')).toHaveCount(3);
  const records = await api<{ items: { decisionId: string; name: string; photoHash: string }[] }>(
    `/projects/${id}/decisions`,
  );
  const details = page.getByRole('dialog', { name: '판정 상세' });
  for (const item of records.items) {
    const open = page.getByRole('button', {
      name: `${item.name} · 결정 번호 ${item.decisionId} · 상세 보기`,
    });
    await open.click();
    await expect(details).toContainText(item.decisionId);
    await expect(details).toContainText(/최초 기록 .*\d\d:\d\d:\d\d/);
    await expect(details).toContainText('모델 ·');
    await details.getByText('사진 해시 (SHA-256)').click();
    await expect(details.locator('details p')).toHaveText(item.photoHash);
    await expectNoRawIds(page, '판정 상세');
    await page.keyboard.press('Escape');
    await expect(open).toBeFocused();
  }

  // 사진 파일이 손상됐을 때에는 원본을 확인하도록 하고 서버 오류 응답을 새 창으로 열지 않는다.
  const damaged = new FormData();
  damaged.append('files', new Blob(['invalid']), '손상.png');
  const failed = await call<{ id: string }>(`/projects/${id}/models/${model}/inspections/upload`, {
    method: 'POST',
    body: damaged,
  });
  expect(failed.status).toBe(202);
  await page.goto(`/p/${id}/operate/inspect/${failed.body.id}`);
  await expect(
    page.getByText(/재검 1장을 사람이 모두 확인해야 최종 판정이 끝납니다/),
  ).toBeVisible();
  await expect(page.locator('.review-start')).toContainText('사유를 적어 불합격으로만 마감');
  await page.getByRole('button', { name: '확인 시작', exact: true }).click();
  const review = page.getByLabel('한 장씩 확인', { exact: true });
  await expect(review.getByText(/손상된 사진은 다시 촬영/)).toBeVisible();
  await expect(review.getByText('처리하지 못한 사진은 종류를 확정할 수 없습니다.')).toBeVisible();
  await expect(review.locator('a[target="_blank"]')).toHaveCount(0);
  await expect(review.getByText(/종류를 선택하여/)).toHaveCount(0);
  const close = review.getByRole('button', { name: '불합격으로 마감' });
  await expect(close).toBeDisabled();
  const hint = review.getByRole('status').filter({ hasText: '‘불합격으로 마감’을 누르면' });
  await expect(hint).toBeInViewport({ ratio: 0.99 });
  await expect(review).not.toContainText('확정을 누르면');
  await review.getByLabel('처리 불가 사유').fill('다시 촬영합니다.');
  await close.click();
  await expect(review.getByText(/처리 불가 사유 · 다시 촬영합니다/)).toBeVisible();
  await expect(review).not.toContainText('‘불합격으로 마감’을 누르면');
  await expect(review).not.toContainText('확정을 누르면');
  await review.getByRole('button', { name: '목록으로', exact: true }).click();
  await expect(page.locator('.run-counts .b')).toContainText('불합격 마감');
  const closedRow = page.locator('.run-table tbody tr').filter({ hasText: '손상.png' });
  await expect(closedRow).toContainText('처리 불가 마감 · 불합격으로 확정');
  await expect(closedRow.getByText('다시 촬영합니다.', { exact: true })).toBeHidden();
  await closedRow.getByText('처리 불가 사유', { exact: true }).click();
  await expect(closedRow.getByText('다시 촬영합니다.', { exact: true })).toBeVisible();
  await expect(page.locator('.run-counts')).not.toContainText('NG');
  await page.goto(`/p/${id}/operate/model/field`);
  const sendPhotos = page.locator('summary').filter({ hasText: /^판정한 사진 보내기/ });
  await expect(sendPhotos).toBeVisible();
  await sendPhotos.click();
  await page.getByLabel('사람이 판정한 사진').selectOption(failed.body.id + '-1');
  await expect(page.getByRole('button', { name: '이름표 후보로 보내기' })).toBeDisabled();
  await expect(page.getByRole('button', { name: '평가 목록에 담기' })).toBeDisabled();
  await expect(page.getByText(/마감한 사진은 이름표 후보나 평가 사진으로/)).toBeVisible();
  // 원본 픽셀 검사는 조각을 읽는 100% 화면에서 한다. 별도 창의 크기 제한은 링크에서도 밝혀야 한다.
  const wide = new FormData();
  wide.append(
    'files',
    new Blob([new Uint8Array(png(4096, (x) => [x % 256, 110, 130], 256))]),
    '넓은.png',
  );
  const wideRun = await call<{ id: string }>(`/projects/${id}/models/${model}/inspections/upload`, {
    method: 'POST',
    body: wide,
  });
  expect(wideRun.status).toBe(202);
  await page.clock.install();
  await page.goto(`/p/${id}/operate/inspect/${wideRun.body.id}`);
  // 바탕 사진이 열리기 직전에 시계를 멈추고 두 번의 화면 갱신 직후에 누른다.
  await page.route(
    '**/view/base.jpg*',
    async (route) => {
      await page.clock.pauseAt(new Date((await page.evaluate(() => Date.now())) + 1000));
      await route.continue();
    },
    { times: 1 },
  );
  await page.getByRole('button', { name: /넓은\.png/ }).click();
  await expect(review.locator('.review-image')).toHaveAttribute('aria-busy', 'false');
  await page.clock.runFor(32);
  await expect(review.getByRole('button', { name: '종류 확정 · 갑' })).toBeDisabled();
  await page.keyboard.press('1');
  await expect(review.locator('.decide-status')).toContainText(
    '사진이 화면에 나온 직후의 누름은 받지 않았습니다. 사진을 확인한 뒤 다시 누르십시오.',
  );
  await expect(review.locator('.decide-saved')).toHaveCount(0);
  await page.clock.resume();
  // 가장 작은 불량의 크기를 모르는 프로젝트의 큰 사진: 도구 막대에서 줄어 보인다고 말한다.
  await expect(review.locator('.zs-toolbar .sight-note')).toContainText(/\d+(\.\d)?%로 줄여 표시/);
  await expect(review.locator('.sight-mark')).toHaveText(/^100%로 확대/);
  const preview = review.getByRole('link', {
    name: '새 창에서 사진 보기 (긴 변 최대 2,560픽셀)',
    exact: true,
  });
  await expect(preview).toHaveAttribute('href', /size=2560/);
  await review.getByRole('button', { name: '100%', exact: true }).click();
  await expect(review.getByText('100%', { exact: true }).first()).toBeVisible();
  // 포인터를 멈춰 두고 방향키로 사진을 옮겨도 원본 좌표와 픽셀 값은 함께 바뀐다.
  const stage = review.locator('.zs-viewport');
  await expect(stage).toHaveAttribute('data-zoom', '1.0000');
  await stage.focus();
  await stage.hover();
  const coords = review.locator('.zs-coord');
  const pixel = review.locator('.zs-pixel');
  const x = async () => Number(/X (\d+)/.exec((await coords.innerText()).replaceAll(',', ''))?.[1]);
  await expect(pixel).toHaveText(/^R \d+ G 110 B 130$/);
  const before = await x();
  expect(before).toBeGreaterThan(2000);
  await expect(pixel).toHaveText(`R ${before % 256} G 110 B 130`);
  await page.keyboard.press('ArrowRight');
  await expect.poll(x).toBeGreaterThan(before);
  const after = await x();
  await expect(pixel).toHaveText(`R ${after % 256} G 110 B 130`);
  await review.locator('.zs-nav').hover();
  await expect(pixel).toHaveAttribute('data-state', 'off');
  await expect(coords).toHaveText('X — · Y —');
  const verdict = review.locator('.review-verdict');
  // 학습 사진과 전혀 다른 사진이라 확신도가 학습마다 다르다. 60%보다 낮으면 서버는 종류 대신 재검으로 답한다.
  // 재검이면 그 이유가 확신도뿐인지 서버 기록으로 확인하고, 어느 쪽이든 아래에서 사람이 종류를 확정한다.
  const [wideRow] = (
    await api<InspectionPage>(`/projects/${id}/inspections/${wideRun.body.id}/photos?limit=10`)
  ).items;
  const { prediction, confidence, reason } = wideRow!;
  console.log(`[operation] 넓은.png: ${prediction} ${confidence} ${wideRow!.verdict} ${reason}`);
  expect(['갑', '을']).toContain(prediction);
  const unsure = confidence! < 0.6;
  expect(wideRow!.verdict).toBe(unsure ? 'REVIEW' : null);
  if (unsure) expect(reason).toBe('low_confidence');
  await expect(verdict).toHaveText(unsure ? '재검' : `분류 · ${prediction}`);
  await expect(review).toContainText(`모델 예측 · 분류 · ${prediction}`);
  await expect(review.getByRole('button', { name: '종류 확정 · 갑' })).toContainText('분류 · 갑');
  await page.keyboard.press('?');
  await expect(page.getByRole('dialog').getByText('종류로 확정').first()).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(review.getByText(/100%여도 틀릴 수 있습니다/)).toBeVisible();
  // 원본 픽셀 확인과 사진 이동을 마쳐도 아직 확정 가능 시간이 되지 않았을 수 있다.
  await confirmKey(page, '1');
  await expect(review.locator('.decide-saved')).toContainText('분류 · 갑');
  await expect(verdict).toHaveText('분류 · 갑');
  await expect(review.getByText(/종류를 선택하여|1–2 종류로 확정/)).toHaveCount(0);
  await page.keyboard.press('?');
  const shortcuts = page.getByRole('region', { name: '이 화면 · 한 장씩 확인' });
  await expect(shortcuts).toBeVisible();
  await expect(shortcuts).not.toContainText('종류로 확정');
  await page.keyboard.press('Escape');
  await expect(review).toBeVisible();
  await review.getByRole('button', { name: '목록으로', exact: true }).click();
  await expect(
    page
      .getByRole('row', { name: /넓은.png/ })
      .getByRole('cell', { name: '분류 · 갑', exact: true }),
  ).toBeVisible();
  await page
    .getByRole('navigation', { name: '운영 묶음' })
    .getByRole('link', { name: '결정 기록' })
    .click();
  const editLog = page.getByRole('dialog', { name: '판정 이력' });
  await page.getByRole('button', { name: /^손상\.png · .* · 확인 · .*이력 보기$/ }).click();
  await expect(editLog.getByRole('listitem')).toContainText('불합격 마감');
  await expect(editLog.getByRole('listitem')).toContainText('처리 불가 사유 · 다시 촬영합니다.');
  await page.keyboard.press('Escape');
  await page.getByRole('button', { name: /^넓은\.png · .* · 확인 · .*이력 보기$/ }).click();
  await expect(editLog.getByRole('listitem')).toContainText('분류 · 갑 확정');
  const openPhoto = editLog.getByRole('button', { name: '검사 사진 보기' });
  await openPhoto.click();
  const viewer = page.getByRole('dialog', { name: '넓은.png' });
  await expect(viewer.locator('.lb-title')).toContainText('넓은.png');
  await page.keyboard.press('Escape');
  await expect(viewer).toBeHidden();
  await expect(openPhoto).toBeFocused();
  await editLog.getByRole('button', { name: '판정 이력 닫기' }).click();
  await expect(editLog).toBeHidden();
  await page.getByRole('searchbox', { name: '검색어' }).fill('넓은');
  await page.getByRole('button', { name: '조회', exact: true }).click();
  await expect(page.locator('table.decision-table tbody tr')).toHaveCount(1);
  const downloaded = page.waitForEvent('download');
  await page.getByRole('button', { name: 'CSV로 내려받기' }).click();
  const ledger = await downloaded;
  const filename = ledger.suggestedFilename();
  expectLedgerName(filename, projectName, 'csv', true);
  const chunks: Buffer[] = [];
  for await (const part of await ledger.createReadStream()) chunks.push(part);
  const content = Buffer.concat(chunks).toString();
  expect(content).toContain('부품 번호');
  expect(content).toContain('넓은.png');
  expect(content).not.toContain('손상.png');
  await expect(page.getByText(`내려받기를 시작했습니다. ${filename} (1건)`)).toBeVisible();
  // 종류 확정 한 장, 불합격 마감 한 장, 다른 세 장을 빠짐없이 세되 종류 확정을 합격으로 세지 않는다.
  await page.goto(`/p/${id}/operate/drift`);
  await expect(
    page.getByText(/종류 분류 검사 5장 중 사람이 종류를 확정한 사진은 1장입니다/),
  ).toBeVisible();
  const bars = page.locator('.trend-bars g[data-total]');
  expect(
    await bars.evaluateAll((gs) =>
      gs.reduce((n, g) => n + Number(g.getAttribute('data-total')), 0),
    ),
  ).toBe(5);
  await expect(bars.locator('[data-series="category"]').first()).toBeVisible();
  await expect(bars.locator('[data-series="pass"]')).toHaveCount(0);
  await expect(page.locator('.drift-facts')).toContainText('불합격');
  await page.locator('summary').filter({ hasText: '종류별 결과' }).click();
  await expect(page.locator('.drift-categories')).toContainText('갑');

  // 다른 종류로 예측한 실제 사진을 연다. 재검 여부와 예측 이름은 따로 확인한다.
  const photosPath = `/projects/${id}/inspections/${started.body.id}/photos?limit=10`;
  const otherPrediction = prediction === '갑' ? '을' : '갑';
  const rows = await api<InspectionPage>(photosPath);
  const other = rows.items.find((row) => row.prediction === otherPrediction);
  expect(other, JSON.stringify(rows.items.map((row) => row.prediction))).toBeDefined();
  expect(other!.decision).toBeNull();
  await page.goto(`/p/${id}/operate/inspect/${started.body.id}`);
  await page.getByRole('button', { name: `번 ${other!.name},` }).click();
  await expect(review).toContainText(`모델 예측 · 분류 · ${otherPrediction}`);
  await expect(verdict).toHaveText(
    other!.verdict === 'REVIEW' ? '재검' : `분류 · ${otherPrediction}`,
  );
  await confirmKey(page, '1');
  await expect(review.locator('.decide-saved')).toContainText('분류 · 갑');
  await expect(verdict).toHaveText('분류 · 갑');
  const saved = (await api<InspectionPage>(photosPath)).items.find((row) => row.id === other!.id);
  expect(saved).toMatchObject({
    decision: '갑',
    decisionRevision: other!.decisionRevision + 1,
    prediction: otherPrediction,
  });
  expect(errors).toEqual([]);
});

test('운영 모델 되돌리기에서 예상량을 못 받아도 현장 재확인 조건을 먼저 안내한다', async ({
  page,
}) => {
  test.setTimeout(900_000);
  const { id } = await api<{ id: string }>('/projects', {
    name: '되돌리기 전 확인',
    task: 'classification',
    variant: 'goodbad',
  });
  await upload(
    id,
    Array.from({ length: 30 }, (_, i) => ({
      name: `${i}.png`,
      path: `${i < 15 ? '정상' : '불량'}/${i}.png`,
      buffer: partImage(i + 100, i >= 15),
    })),
  );
  await api(`/projects/${id}`, { normalLabel: '정상' }, 'PATCH');
  const original = await trainFast(id);
  const second = await trainFast(id);
  for (const model of [original, second])
    await api(`/projects/${id}/models/${model}/active`, { reason: '되돌리기 시험' }, 'PUT');
  const path = '**/routing-forecast';
  await page.route(path, (route) => route.abort('connectionreset'));
  await page.goto(`/p/${id}/operate/model`);
  await page.locator('.in-use').getByRole('button', { name: '이전 모델로 되돌리기…' }).click();
  const dialog = page.getByRole('alertdialog');
  const verdict = dialog.locator('.dd-verdict');
  await expect(dialog).toContainText('재검 예상량을 계산하지 못했습니다');
  await expect(verdict).toContainText('다시 지정한 뒤 확인한 새 부품만으로는');
  await expect(verdict).toContainText('자동 합격을 보류합니다');
  await expect(verdict).not.toContainText('평가에서 놓친 불량이 없습니다');
  const failures = dialog.getByRole('cell', { name: '검사 영역 확인 실패' });
  await expect(failures).toHaveCount(2);
  await page.unroute(path);
  await dialog.getByRole('button', { name: '다시 시도' }).click();
  await expect(failures).toHaveCount(0);
  await expect(dialog.getByTestId('designation-region')).toHaveCount(0);
  await expect(dialog.getByTestId('designation-daily')).toContainText('운영 검사 예상');
  await expect(dialog).not.toContainText('사진이나 이름표 구성이 다릅니다.');
  await expect(dialog).not.toContainText('재검 예상량을 계산하지 못했습니다');
  await expect(verdict).toContainText('다시 지정한 뒤 확인한 새 부품만으로는');
  await dialog.getByRole('button', { name: '취소' }).click();
  const activeOnly = `**/models/${second}/routing-forecast`;
  await page.route(activeOnly, (route) => route.abort('connectionreset'));
  await page.reload();
  await page.locator('.in-use').getByRole('button', { name: '이전 모델로 되돌리기…' }).click();
  await expect(failures).toHaveCount(1);
  await page.unroute(activeOnly);
  await dialog.getByRole('button', { name: '지금 운영 모델의 검사 영역 다시 확인' }).click();
  await expect(dialog.getByTestId('designation-region')).toHaveCount(0);
  await dialog.getByRole('button', { name: '취소' }).click();
  expect((await api<{ activeModelId: string }>(`/projects/${id}`)).activeModelId).toBe(second);

  // 다른 담당자가 양품 이름표를 바꾸면 먼저 열어 둔 되돌리기 창으로는 승인하지 않는다.
  await expect(page.getByText('직전 운영 모델', { exact: true })).toBeVisible();
  const reopen = page.locator('.in-use').getByRole('button', { name: '이전 모델로 되돌리기…' });
  const restore = dialog.getByRole('button', { name: '이전 모델로 되돌리기', exact: true });
  await reopen.click();
  await dialog.getByRole('textbox').fill('이전 양품 이름표로 확인');
  await api(`/projects/${id}`, { normalLabel: '불량' }, 'PATCH');
  await restore.click();
  await expect(dialog.getByRole('alert')).toContainText(
    '확인하는 동안 양품 이름표가 바뀌었습니다.',
  );
  await expect(restore).toBeDisabled();
  await expect(dialog.getByLabel('지정 사유', { exact: true })).toBeDisabled();
  await expect(dialog).toContainText('입력한 사유는 저장하지 않았습니다.');
  await expect(dialog).not.toContainText(
    /사유를 적으십시오|지정 사유가 필요합니다|지정할 수 없는 모델/,
  );
  expect((await api<{ activeModelId: string }>(`/projects/${id}`)).activeModelId).toBe(second);
  await dialog.getByRole('button', { name: '취소' }).click();

  // 학습한 모델의 정상 역할을 바꾼 뒤에는 이전 불량 수로 추가 필요량을 안내하지 않는다.
  await page.goto(`/p/${id}/result`);
  const evidence = page.locator('#pass-evidence');
  await evidence.getByRole('button', { name: /근거 보기/ }).click();
  await expect(evidence).toContainText('양품 이름표가 달라 자동 합격을 보류합니다');
  await expect(evidence).toContainText('이전 평가에서 센 불량 수와 놓침 비율');
  await expect(evidence).not.toContainText(/가장 빠른 방법|목표 충족까지|평가 근거는 갖추었습니다/);
  await expect(page.locator('[data-figure="review"]')).toContainText('예측 보류');

  // 처음 영역을 정할 때도 판 0과 판 1을 구분한다.
  await page.goto(`/p/${id}/operate/model`);
  await reopen.click();
  await expect(dialog.getByRole('textbox')).toHaveValue('');
  // 두 모델의 평가는 바뀌기 전 양품 이름표로 센 것이다. 어느 수치도 지금의 성능으로 보이지 않고 사유를 받는다.
  await expect(verdict).toContainText(
    '평가한 뒤 양품 이름표가 바뀌었습니다. 결과 확인에서 다시 평가하십시오.',
  );
  await expect(dialog.getByTestId('designation-training')).toHaveCount(0);
  await expect(dialog.locator('.dd-table')).not.toContainText(/놓친 불량 [\d,]+장/);
  expect(
    await api<Record<string, unknown>>(`/projects/${id}/models/${original}/designation-preview`),
  ).toMatchObject({
    candidate: null,
    candidateTraining: null,
    candidateTest: null,
    current: null,
    warning: 'evaluation_not_upright',
    reasonRequired: true,
  });
  await expect(restore).toBeDisabled();
  await expect(dialog).toContainText('지정 사유를 두 글자 이상 적으십시오.');
  await dialog.getByRole('textbox').fill('사진 전체로 확인');
  await api(
    `/projects/${id}/inspection-region`,
    {
      expectedRevision: 0,
      exclude: [
        {
          kind: 'rect',
          points: [
            [0.75, 0.75],
            [1, 1],
          ],
          handling: 'review',
        },
      ],
    },
    'PUT',
  );
  await restore.click();
  await expect(dialog.getByRole('alert')).toContainText('확인하는 동안 검사 영역이 바뀌었습니다.');
  await expect(restore).toBeDisabled();
  const history = await api<{ activeModelId: string; items: unknown[] }>(
    `/projects/${id}/designations`,
  );
  expect(history.activeModelId).toBe(second);
  expect(history.items).toHaveLength(2);
  await dialog.getByRole('button', { name: '취소' }).click();
  await reopen.click();
  await dialog.getByRole('textbox').fill('양품 이름표 변경 전후를 별도로 검토함');
  await restore.click();
  await expect(dialog).toHaveCount(0);
  const saved = page
    .getByRole('table', { name: /운영 모델 지정 이력/ })
    .getByRole('row')
    .nth(1);
  // 이력에도 그 수치를 지정의 근거로 남기지 않는다.
  await expect(saved).toContainText('미측정');
  await expect(saved).toContainText('경고');
  await expect(saved).not.toContainText(/놓친 불량 [\d,]+장/);
  await expect(saved).toContainText('양품 이름표 변경 전후를 별도로 검토함');
});

test('후보 지정 검토는 시험 사진으로 바로 평가하고 모델 비교만 사용 여부를 묻는다', async ({
  page,
}) => {
  test.setTimeout(2_700_000);
  const { id } = await api<{ id: string }>('/projects', {
    name: '별도 시험 확인 (여러 후보)',
    task: 'classification',
  });
  await upload(
    id,
    Array.from({ length: 320 }, (_, i) => ({
      name: i + '.png',
      path: (i < 160 ? '양품' : '불량') + '/' + i + '.png',
      buffer: colourImage(i + 100, i >= 160),
    })),
  );
  const base = '/projects/' + id;
  await page.goto('/p/' + id + '/train');
  await confirmScratchStart(page);
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await resultWhileMoving(page, 600_000);
  await expect(page).toHaveURL(/\/result$/);
  await expect(page.getByTestId('decision-strip')).toBeVisible({ timeout: 120_000 });
  const selected = (await api<{ latestModelId: string }>(base)).latestModelId;
  const list = () =>
    api<{
      items: {
        id: string;
        splitCounts: { test: number };
        metrics: { test: { total: number } | null };
      }[];
      activeModelId: string | null;
    }>(base + '/models');
  const initial = await list();
  expect(initial.items).toHaveLength(2);
  const candidate = initial.items.find((i) => i.id !== selected)!;
  expect(candidate.metrics.test).toBeNull();
  const testCount = candidate.splitCounts.test;
  expect(testCount).toBeGreaterThan(0);
  const requests: string[] = [];
  page.on('request', (request) => {
    if (request.url().endsWith('/models/compare')) requests.push('compare');
    if (request.url().endsWith('/models/' + candidate.id + '/designation-preview'))
      requests.push('preview');
  });
  await page.goto('/p/' + id + '/operate/model');
  const models = page.getByRole('table', { name: '완료한 모델' });
  const candidateRow = models
    .getByRole('row')
    .filter({ hasText: '번호 ' + candidate.id.replace(/^job_/, '').slice(0, 6) });
  await candidateRow.getByRole('button', { name: '평가·설정 보기' }).click();
  await expect(models.locator('.recorded')).toContainText(
    `별도 시험 사진 ${testCount}장 · 시험 기록 없음`,
  );
  await candidateRow.getByRole('button', { name: '평가·설정 접기' }).click();
  const candidateNumber = '번호 ' + candidate.id.replace(/^job_/, '').slice(0, 6);
  await expect(candidateRow.getByRole('checkbox')).toHaveAccessibleName(
    new RegExp(candidateNumber + '.*비교에 넣기'),
  );
  const open = candidateRow.getByRole('button', { name: '운영 모델로 지정…' });
  const dialog = page.getByRole('alertdialog');
  const cancel = dialog.getByRole('button', { name: '취소', exact: true });
  const pick = models.getByRole('checkbox', { name: /비교에 넣기/ });
  await pick.first().check();
  await pick.nth(1).check();
  await page.getByRole('button', { name: '선택한 모델 비교' }).click();
  await expect(dialog.getByRole('heading')).toHaveText('따로 둔 시험 사진을 사용하시겠습니까?');
  await expect(dialog).toContainText('독립적인 최종 성능 근거로 다시 쓸 수 없습니다.');
  await expect(cancel).toBeFocused();
  await expect(dialog).toContainText('선택한 모델 중 1개는 목록에 시험 기록이 없습니다.');
  await expect(dialog).toContainText(candidateNumber);
  await expect(dialog).not.toContainText('번호 ' + selected.replace(/^job_/, '').slice(0, 6));
  await cancel.click();
  await expect(page.getByRole('button', { name: '선택한 모델 비교' })).toBeFocused();
  expect((await list()).items.find((i) => i.id === candidate.id)!.metrics.test).toBeNull();
  expect(requests).toEqual([]);
  await open.click();
  await expect(dialog).toContainText(
    `이 모델을 평가하기 위해 따로 둔 시험 사진 ${testCount}장을 사용했습니다.`,
    { timeout: 120_000 },
  );
  await expect(dialog.getByRole('button', { name: '운영 모델로 지정', exact: true })).toBeVisible({
    timeout: 120_000,
  });
  expect(requests).toEqual(['preview']);
  await cancel.click();
  await expect(open).toBeFocused();
  await expect(candidateRow).toContainText(`시험 사진 ${testCount}장으로 평가`);
  await expect(candidateRow).not.toContainText('시험 기록 없음');
  const after = await list();
  expect(after.items.find((i) => i.id === candidate.id)!.metrics.test?.total).toBe(testCount);
  expect(after.activeModelId).toBeNull();
  await open.click();
  await expect(dialog.getByRole('button', { name: '운영 모델로 지정', exact: true })).toBeVisible();
  await expect(dialog).not.toContainText('이 모델을 평가하기 위해 따로 둔');
  await cancel.click();

  // 비교를 기다리는 동안 목록으로 돌아간 사람의 초점을 빼앗지 않습니다.
  const compare = page.getByRole('button', { name: '선택한 모델 비교' });
  let release!: () => void;
  const waitForUser = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route(
    '**/models/compare',
    async (route) => {
      await waitForUser;
      await route.continue();
    },
    { times: 1 },
  );
  await compare.click();
  try {
    await expect(page.getByRole('status').filter({ hasText: /비교|모델|평가/ })).toBeFocused();
    await open.focus();
  } finally {
    release();
  }
  await expect(page.getByRole('heading', { name: /^모델 비교 / })).toBeVisible({
    timeout: 120_000,
  });
  await expect(open).toBeFocused();
  await page.getByRole('button', { name: '비교 닫기' }).click();
  await expect(compare).toBeFocused();
  await page.route('**/models/compare', (route) => route.abort(), { times: 4 });
  await compare.press('Enter');
  await expect(page.locator('.toast')).toContainText('모델 비교가 시작되었는지 확인하고 있습니다.');
  await expect(page.locator('.compare-feedback[role="alert"]')).toBeFocused({ timeout: 30000 });
});

test('학습 자료를 추가한 뒤 사진 변경 내역과 운영 모델 지정의 비교 범위를 구별한다', async ({
  page,
}) => {
  test.setTimeout(900_000);
  const { id } = await api<{ id: string }>('/projects', {
    name: '추가한 사진으로 다시 학습',
    task: 'classification',
    variant: 'goodbad',
  });
  const path = `/projects/${id}`;
  const image = (i: number) => ({
    name: `part-${i}.png`,
    path: `${i % 2 ? '불량' : '정상'}/part-${i}.png`,
    buffer: partImage(i + 600, i % 2 === 1),
  });
  await upload(
    id,
    Array.from({ length: 30 }, (_, i) => image(i)),
  );
  await api(path, { normalLabel: '정상' }, 'PATCH');
  const first = await trainFast(id);
  await api(`${path}/models/${first}/active`, { reason: '추가 학습 전의 기록' }, 'PUT');
  const {
    items: [edit, remove],
  } = await api<{ items: { id: string; label: string; revision: number }[] }>(
    `${path}/photos?limit=30`,
  );
  if (!edit || !remove) throw new Error('수정하고 삭제할 학습 사진 두 장이 필요합니다.');
  await upload(
    id,
    Array.from({ length: 8 }, (_, i) => image(30 + i)),
  );
  await page.goto(`/p/${id}/result`);
  const note = page.locator('.training-history-note');
  await expect(note).toBeVisible();
  await expect(note).toContainText('학습 후 사진 8장이 추가되었습니다.');
  await expect(note).not.toContainText('이름표나 파일이 바뀌었습니다');
  await api(
    `${path}/photos/${edit.id}`,
    { label: edit.label === '정상' ? '불량' : '정상', revision: edit.revision },
    'PATCH',
  );
  await api(`${path}/photos/delete`, { ids: [remove.id] });
  await page.reload();
  await expect(note).toBeVisible();
  const detail = '사진 10장이 바뀌었습니다(추가 8장 · 삭제 1장 · 이름표나 파일 변경 1장).';
  await expect(note).toContainText('학습 후 ' + detail);
  const record = page.locator('.model-record');
  await expect(record).toContainText('그 뒤 ' + detail + ' 다음 학습부터 반영됩니다.');
  const second = await trainFast(id);
  expect(second).not.toBe(first);
  await page.goto(`/p/${id}/operate/model`);
  const models = page.locator('main');
  const compare = models.getByRole('checkbox', { name: /비교에 넣기/ });
  await expect(compare).toHaveCount(2);
  await expect(models.getByText('기호가 같은 모델이 없습니다.', { exact: true })).toBeVisible();
  await expect(models.getByText(/모델을 2~5개/)).toHaveCount(0);
  await expect(models.getByText('묶음 A', { exact: true })).toBeVisible();
  await expect(models.getByText('묶음 B', { exact: true })).toBeVisible();
  await compare.first().check();
  await compare.last().check();
  await expect(models.getByRole('button', { name: '선택한 모델 비교' })).toBeDisabled();
  await expect(models.getByTestId('unseen')).toContainText('두 모델이 학습하지 않은 사진');
  await models.getByRole('button', { name: '운영 모델로 지정…' }).click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog.getByRole('columnheader', { name: '지금 운영 모델' })).toBeVisible();
  await expect(
    dialog.getByText(
      '사진이나 이름표 구성이 다릅니다. 두 모델의 장수만으로 성능을 비교하지 마십시오.',
    ),
  ).toBeVisible();
  await dialog.getByRole('button', { name: '취소' }).click();
  expect((await api<{ activeModelId: string }>(path)).activeModelId).toBe(first);
});
