import { operationBound } from '../src/domain/operationTime';
import {
  existsSync,
  mkdirSync,
  readdirSync,
  readFileSync,
  renameSync,
  rmSync,
  writeFileSync,
} from 'node:fs';
import { join, resolve } from 'node:path';
import { expect, test } from '@playwright/test';
import {
  api,
  call,
  detectionImage,
  shot,
  trainFast,
  until,
  uploadGoodAndBad,
} from './site-helpers';

/**
 * 진짜 백엔드의 실시간 검사(폴더 감시), 라인 API 키, 결정 기록과 통보.
 * 사진은 모두 시험이 만든 합성 PNG이고 입력·출력 폴더는 global-setup이 서버에 등록한 임시 폴더다.
 * 키로 인증하는 단일 사진 판정(`/infer`)은 팀 HTTPS 서버에서만 켜지므로 e2e-team이 확인한다.
 */
const inputDir = () => process.env.MV_E2E_INSPECT_IN as string;
const outputDir = () => process.env.MV_E2E_INSPECT_OUT as string;

/** 임시 이름으로 쓰고 최종 이름으로 바꾼다 (이름 바꾸기 방식의 장비를 흉내 낸다). */
function arrive(names: string[], seed: number) {
  names.forEach((name, i) => {
    const tmp = join(inputDir(), `${name}.tmp`);
    writeFileSync(tmp, new Uint8Array(detectionImage(seed + i, i % 2 === 0).buffer));
    renameSync(tmp, join(inputDir(), name));
  });
}

type Run = {
  id: string;
  state: string;
  processed: number;
  reviewCount: number;
  queueLength?: number;
  watch?: { publication: string; copyTo: string | null; quietSeconds: number };
  counts: Record<string, number>;
};

test('실시간 검사를 시작해 사진이 들어오는 대로 판정하고, 일시 정지·재개·중지하며, 결정 기록과 통보 주소를 서버 값과 맞춰 본다', async ({
  page,
}) => {
  test.setTimeout(1_200_000);
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));

  // 폴더 감시·라인 연동 여정에는 위치 검증 결과에 따라 시작이 막힐 수 있는 검출 모델이 필요하지 않다.
  const { id } = await api<{ id: string }>('/projects', {
    name: 'e2e 실시간',
    task: 'classification',
  });
  await uploadGoodAndBad(id, 'OK', 'NG');
  const model = await trainFast(id);
  // 실시간 검사는 운영 모델로만 시작한다
  await api(`/projects/${id}/models/${model}/active`, { reason: '실시간 검사 시험' }, 'PUT');
  rmSync(inputDir(), { recursive: true, force: true });
  mkdirSync(inputDir(), { recursive: true });

  await test.step('모델 결과를 확인하지 못하면 검사 시작을 막고, 같은 설정에서 다시 확인한다', async () => {
    const blocked = '**/models/*/results*';
    // 한 번만 하는 검사는 폴더에 사진이 있어야 시작할 수 있다. 실시간 검사는 빈 폴더에서 시작한다.
    arrive(['before.png'], 1);
    await page.route(blocked, (route) => route.abort());
    for (const path of ['', '/watch']) {
      await page.goto(`/p/${id}/operate/inspect${path}`);
      if (!path) await page.getByRole('radio', { name: '서버 폴더' }).check();
      await page.getByLabel('서버에 등록된 입력 폴더').selectOption('라인 1 입고');
      const start = page.getByRole('button', {
        name: path ? '실시간 검사 시작' : '검사 시작',
        exact: true,
      });
      const retry = page.getByRole('button', { name: '검사 가능 여부 다시 확인' });
      await expect(retry).toBeVisible({ timeout: 15000 });
      await expect(start).toBeDisabled();
      if (!path)
        await expect(page.getByRole('button', { name: '실시간 검사 시작하기' })).toHaveCount(0);
      await page.unroute(blocked);
      await retry.click();
      await expect(start).toBeEnabled();
      await expect(retry).toHaveCount(0);
      if (!path) {
        rmSync(join(inputDir(), 'before.png'));
        await page.route(blocked, (route) => route.abort());
      }
    }
  });
  await test.step('실시간 검사 전 입력·복사 폴더를 함께 해제하면 두 곳을 다시 확인한다', async () => {
    const root = resolve(inputDir(), '..', '..', 'folders-e2e');
    const input = join(root, '교대 입력'),
      output = join(root, '교대 출력');
    for (const folder of [input, output]) mkdirSync(folder, { recursive: true });
    const registered = await api<{ id: string }>('/server/inspection-folders', {
      name: '교대',
      input,
      output,
    });
    await page.reload();
    const source = page.getByLabel('서버에 등록된 입력 폴더');
    const copy = page.getByLabel('판정한 사진을 복사할 폴더');
    await source.selectOption('교대');
    await page.locator('summary', { hasText: '고급 설정' }).click();
    await copy.selectOption('교대');
    await page.getByLabel('안정화 대기 시간(초)').fill('7');
    const start = page.getByRole('button', { name: '실시간 검사 시작', exact: true });
    await expect(start).toBeEnabled();
    await api('/server/inspection-folders/' + registered.id, undefined, 'DELETE');
    await start.click();
    await expect(
      page.getByText('등록 정보가 바뀌었으므로 폴더를 다시 선택하십시오.'),
    ).toBeVisible();
    await expect(source).toHaveValue('');
    await expect(page.getByText(/선택한 복사 폴더 ‘교대’/)).toBeVisible();
    await expect(page.getByLabel('안정화 대기 시간(초)')).toHaveValue('7');
    await source.selectOption('라인 1 입고');
    await expect(start).toBeDisabled();
    await page.getByRole('button', { name: '복사하지 않음으로 변경' }).click();
    await expect(start).toBeEnabled();
  });

  await test.step('사진이 들어오기 전에 중지하면 판정과 복사 대상이 없다고 안내한다', async () => {
    await page.getByRole('button', { name: '실시간 검사 시작', exact: true }).click();
    await page.getByRole('button', { name: '감시 중지', exact: true }).click();
    await page.getByRole('alertdialog').getByRole('button', { name: '중지', exact: true }).click();
    await expect(page.getByText(/접수한 사진이 없어 판정 결과가 없습니다/)).toBeVisible();
    await expect(page.getByText(/처리한 사진이 없어 CSV에 열 이름만/)).toBeVisible();
    await page.locator('summary', { hasText: '판정별 폴더로 복사 · 보관' }).click();
    await expect(page.getByText('처리한 사진이 없어 복사할 수 없습니다.')).toBeVisible();
    await expect(page.getByRole('button', { name: '복사', exact: true })).toHaveCount(0);
    await expect(page.getByLabel('판정별 복사 폴더')).toHaveCount(0);
  });

  // 시작 화면에서 실시간 검사 화면으로
  await page.goto(`/p/${id}/operate/inspect`);
  await page.getByRole('button', { name: '실시간 검사 시작하기' }).click();
  await expect(page.getByRole('heading', { level: 1, name: '실시간 검사' })).toBeVisible();
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('라인 1 입고');
  await page.locator('summary', { hasText: '고급 설정' }).click();
  await page.getByRole('radio', { name: /이름 바꾸기/ }).check();
  await expect(page.getByText(/임시 이름\(예: 사진\.jpg\.tmp\)/)).toBeVisible();
  await page.getByLabel('안정화 대기 시간(초)').fill('0.5');
  await page.getByLabel('판정한 사진을 복사할 폴더').selectOption('검사 보관');
  await shot(page, 'line-1-watch-start');
  const startWatch = page.getByRole('button', { name: '실시간 검사 시작', exact: true });
  await expect(startWatch).toBeEnabled();
  await startWatch.click();
  await expect(
    page.getByRole('heading', { level: 1, name: '실시간으로 검사하는 중입니다' }),
  ).toBeVisible();
  const runId = /\/inspect\/([^/?]+)/.exec(page.url())?.[1] as string;
  const started = await api<Run>(`/projects/${id}/inspections/${runId}`);
  expect(started.watch).toMatchObject({ publication: 'rename', copyTo: '검사 보관' });

  // 사진이 들어오는 대로 판정한다
  arrive(['cam-0.png', 'cam-1.png', 'cam-2.png', 'cam-3.png', 'cam-4.png', 'cam-5.png'], 100);
  const panel = page.locator('.watch-panel');
  const processed = panel.locator('.watch-counts > div').first().locator('b');
  await expect
    .poll(async () => Number(await processed.textContent()), { timeout: 120_000 })
    .toBe(6);
  const six = await api<Run>(`/projects/${id}/inspections/${runId}`);
  expect(six.processed).toBe(6);
  expect(six.state).toBe('running');
  await expect(page.getByTestId('inspection-pace')).toContainText('새 사진을 기다리는 중');
  await expect(
    page.locator('.review-start').getByRole('button', { name: '확인 시작' }),
  ).toBeEnabled();
  await expect(page.locator('.review-start')).not.toContainText('불합격으로만 마감');
  await shot(page, 'line-2-watch-running');

  await test.step('현황을 열 때와 다시 읽을 때 검사 목록이 끊겨도 감시 중인 입력을 비었다고 안내하지 않는다', async () => {
    const overview = await page.context().newPage();
    try {
      const runs = /\/inspections\?archive=available/;
      const status = `**/projects/${id}/operations-status`;
      const todo = overview.getByRole('region', { name: '지금 할 일' });
      const inputs = overview.getByRole('region', { name: '입력', exact: true });
      const start = inputs.getByRole('button', { name: '실시간 검사 시작' });
      const open = inputs.getByRole('link', { name: /실시간 검사 .*열기/ });
      const reviews = todo.getByRole('button', { name: `재검 ${six.reviewCount}장 확인 시작` });
      expect(six.reviewCount).toBeGreaterThan(0);
      const missing = async () => {
        await expect(todo.getByRole('alert')).toContainText(
          '확인 대기 장수와 실시간 검사 상태를 확인할 수 없습니다.',
        );
        await expect(inputs).toContainText('실시간 검사가 실행 중인지 확인할 수 없습니다.');
        await expect(inputs).not.toContainText('실행 중인 실시간 검사가 없습니다.');
        await expect(todo).not.toContainText('확인할 사진이 없습니다.');
        await expect(start).toHaveCount(0);
        await expect(open).toHaveCount(0);
        await expect(reviews).toHaveCount(0);
      };
      const valid = async () => {
        await expect(open).toHaveAttribute('href', `/p/${id}/operate/inspect/${runId}`);
        await expect(reviews).toBeEnabled();
        await expect(start).toHaveCount(0);
      };
      await overview.route(runs, (route) => route.abort());
      await overview.goto(`/p/${id}/operate`);
      await missing();
      await overview.unroute(runs);
      await todo.getByRole('button', { name: '검사 목록 다시 불러오기' }).click();
      await valid();
      await overview.route(runs, (route) => route.abort());
      await missing();
      await overview.unroute(runs);
      const duplicate = inputs.getByRole('button', { name: '실시간 검사 다시 불러오기' });
      await expect(duplicate).toHaveCount(0);
      await todo.getByRole('button', { name: '검사 목록 다시 불러오기' }).click();
      await valid();

      await overview.getByText('기준 변경').click();
      const reason = overview.getByRole('textbox', { name: '변경 사유', exact: true });
      await reason.fill('저장 전 기준 재확인');
      await overview.getByLabel('최소 불량 사진 수', { exact: true }).fill('50');
      const save = overview.getByRole('button', { name: '저장', exact: true });
      await expect(save).toBeEnabled();
      await overview.route(status, (route) => route.abort());
      const retry = overview.getByRole('button', { name: '운영 상태 다시 불러오기' });
      await expect(retry).toBeVisible({ timeout: 25_000 });
      await expect(save).toBeHidden();
      await expect(overview.getByRole('region', { name: '상태', exact: true })).toContainText(
        '확인할 수 없습니다.',
      );
      await valid();
      await overview.unroute(status);
      await retry.click();
      await expect(reason).toHaveValue('저장 전 기준 재확인');
      await expect(save).toBeEnabled();
    } finally {
      await overview.close();
    }
  });

  // 일시 정지: 들어온 사진은 대기하고 판정하지 않는다
  await panel.getByRole('button', { name: '일시 정지' }).click();
  await expect(
    page.getByRole('heading', { level: 1, name: '실시간 검사를 일시 정지했습니다' }),
  ).toBeVisible();
  expect((await api<Run>(`/projects/${id}/inspections/${runId}`)).state).toBe('paused');
  // 같은 내용의 사진은 한 번만 판정하므로 앞에서 쓰지 않은 합성 사진을 쓴다
  arrive(['cam-6.png', 'cam-7.png'], 205);
  await page.waitForTimeout(3000);
  expect((await api<Run>(`/projects/${id}/inspections/${runId}`)).processed).toBe(6);
  await expect(page.getByTestId('inspection-pace')).toHaveCount(0);
  await shot(page, 'line-3-watch-paused');

  await panel.getByRole('button', { name: '다시 시작' }).click();
  await expect
    .poll(async () => Number(await processed.textContent()), { timeout: 120_000 })
    .toBe(8);
  await expect(page.getByRole('button', { name: '확인 시작' })).toBeVisible();

  // 결과 복사: 판정별 하위 폴더에 원본 그대로 사진이 복사된다
  await until(
    '결과 복사',
    async () => {
      const dirs = existsSync(outputDir()) ? readdirSync(outputDir()) : [];
      return dirs
        .filter((d) => ['합격', '불합격', '재검'].includes(d))
        .reduce((n, d) => n + readdirSync(join(outputDir(), d)).length, 0);
    },
    (n) => n >= 8,
    60_000,
  );
  // 입력 폴더의 원본은 그대로다
  expect(readdirSync(inputDir()).filter((f) => f.endsWith('.png'))).toHaveLength(8);

  // 중지
  await panel.getByRole('button', { name: '감시 중지' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '중지', exact: true }).click();
  await until(
    '중지',
    () => api<Run>(`/projects/${id}/inspections/${runId}`),
    (r) => r.state === 'aborted',
    60_000,
  );
  await expect(page.getByRole('heading', { level: 1, name: /^검사를 중지했/ })).toBeVisible();

  // 결정 기록: 서버와 같은 건수, 시간 범위, 쪽 이동, 내려받기
  await page.goto('/admin/decisions');
  await page.getByRole('combobox', { name: /^프로젝트/ }).selectOption(id);
  const server = await api<{
    items: { decisionId: string; time: string }[];
    nextCursor: string | null;
  }>(`/projects/${id}/decisions?limit=1000`);
  expect(server.items).toHaveLength(8);
  const table = page.getByRole('table').first();
  await expect(table.locator('tbody tr')).toHaveCount(8);
  await expect(page.getByText('이 쪽 8건')).toBeVisible();
  await shot(page, 'line-4-decisions');
  // 기간(yyyy-mm-dd, 시작일과 종료일 포함): 모든 결정을 덮는 기간은 8건, 미래 날짜부터는 0건
  const calendar = new Intl.DateTimeFormat('sv-SE', { timeZone: process.env.MV_TIMEZONE });
  const day = (ms: number) => calendar.format(new Date(ms));
  const firstAt = Date.parse(server.items[0]?.time as string);
  const lastAt = Date.parse(server.items.at(-1)?.time as string);
  const start = new Date(operationBound(day(firstAt), false, process.env.MV_TIMEZONE!)!);
  const end = new Date(operationBound(day(lastAt), true, process.env.MV_TIMEZONE!)!);
  await page.getByLabel('시작일').fill(day(firstAt));
  await page.getByLabel('종료일').fill(day(lastAt));
  await page.getByRole('button', { name: '조회', exact: true }).click();
  await expect(table.locator('tbody tr')).toHaveCount(8);
  await expect(table).not.toContainText('low_confidence');
  const byRange = await api<{ items: unknown[] }>(
    `/projects/${id}/decisions?start=${encodeURIComponent(start.toISOString())}&end=${encodeURIComponent(end.toISOString())}`,
  );
  expect(byRange.items).toHaveLength(8);
  const csv = page.waitForEvent('download');
  await page.getByRole('button', { name: 'CSV로 내려받기' }).click();
  const csvText = readFileSync((await (await csv).path())!, 'utf8');
  expect(csvText.charCodeAt(0)).toBe(0xfeff);
  // 앞의 열은 공개판의 이름과 순서 그대로이고, 표시 시간대를 적은 시각은 맨 뒤에 있다 (저장은 UTC)
  expect(csvText).toMatch(
    /^\uFEFF판정 번호,시각,프로젝트,출처,[^\r\n]*,시각\([A-Za-z_/+-]+\),모델 생성 시각\([A-Za-z_/+-]+\)\r?\n/,
  );
  expect(csvText.split('\n').filter((l) => l.includes('cam-')).length).toBe(8);
  const jsonl = page.waitForEvent('download');
  await page.getByRole('button', { name: 'JSON 줄로 내려받기' }).click();
  const lines = readFileSync((await (await jsonl).path())!, 'utf8')
    .trim()
    .split('\n');
  expect(lines).toHaveLength(8);
  expect(JSON.parse(lines[0] as string)).toMatchObject({ source: 'watch', publication: 'rename' });

  const clock = await api<{ day: string; timeZone: string }>(`/projects/${id}/operation-day`);
  await page.getByLabel('시작일').fill('2099-01-01');
  await page.getByLabel('종료일').fill('');
  await page.getByRole('button', { name: '조회', exact: true }).click();
  await expect(
    page.getByText(`현장 시간대 ${clock.timeZone} 기준으로 오늘은 ${clock.day}입니다.`),
  ).toBeVisible();

  // 통보 주소는 라인 연동에서 API 키 다음에 있다. HTTP는 거절, HTTPS는 암호를 한 번만 보인다
  await page.goto('/admin/line-keys');
  await page.getByRole('combobox').selectOption(id);
  const receiver = process.env.MV_E2E_RECEIVER!;
  await page.getByLabel('수신 주소').fill(receiver.replace('https:', 'http:'));
  await page.getByRole('button', { name: '저장', exact: true }).click();
  await expect(page.getByRole('alert').filter({ hasText: 'HTTPS 주소여야 하고' })).toBeVisible();
  // 거절 이유는 서로 다르다: 서버 자신은 허용 목록으로도 못 쓰고, 사내망 주소는 관리자의 허용 목록이 필요하다
  await page.getByLabel('수신 주소').fill('https://127.0.0.1:28445/acceptance');
  await page.getByRole('button', { name: '저장', exact: true }).click();
  const loopback = page.getByRole('alert').filter({ hasText: '127.0.0.1:28445/acceptance' });
  await expect(loopback).toContainText('허용 목록에 등록해도 쓸 수 없으므로');
  await expect(loopback).not.toContainText('사용자 이름이나 암호');
  await page.getByLabel('수신 주소').fill('https://10.24.8.19/quality');
  await page.getByRole('button', { name: '저장', exact: true }).click();
  await expect(page.getByRole('alert').filter({ hasText: '10.24.8.19' })).toContainText(
    '통보 허용 목록에 등록하고',
  );
  await page.getByLabel('수신 주소').fill(receiver);
  await page.getByRole('button', { name: '저장', exact: true }).click();
  const secretBox = page.getByRole('alert').filter({ hasText: '지금 한 번만 볼 수 있습니다' });
  await expect(secretBox).toBeVisible();
  expect((await secretBox.getByLabel('서명 암호').inputValue()).length).toBeGreaterThan(20);
  await expect(page.getByText(receiver, { exact: true })).toBeVisible();
  await page.getByLabel('수신 주소').fill(`${receiver}/next`);
  await expect(page.getByRole('button', { name: '시험 전송' })).toBeDisabled();
  await expect(page.getByText(/변경한 수신 주소를 먼저 저장/)).toBeVisible();
  await page.getByLabel('수신 주소').fill(receiver);
  // 시험이 띄운 수신기가 통보 본문을 확인하고 성공을 돌려준다
  await page.getByRole('button', { name: '시험 전송' }).click();
  await expect(page.getByText('시험 전송을 접수했습니다.')).toBeVisible();
  await expect(page.getByText('성공 (HTTP 204)', { exact: false }).first()).toBeVisible({
    timeout: 20_000,
  });
  await secretBox.getByRole('button', { name: '서명 암호 닫기' }).click();
  await expect(secretBox).toHaveCount(0);
  await expect(page.getByLabel('수신 주소')).toHaveValue(receiver);
  await shot(page, 'line-5-webhook');
  // 시험 전송 뒤에 백업 기한 알림이 추가될 수 있다. 끄기 전에 같은 프로젝트의 전송 대기 건수를 다시 읽는다.
  await page.reload();
  await expect(page.getByRole('combobox')).toHaveValue(id);
  await expect(page.getByLabel('수신 주소')).toHaveValue(receiver);
  await page.getByRole('button', { name: '통보 끄기', exact: true }).click();
  const offDialog = page.getByRole('alertdialog');
  await expect(offDialog).toContainText('전송 대기');
  await expect(offDialog.getByRole('button', { name: '유지', exact: true })).toBeFocused();
  await offDialog.getByRole('button', { name: '통보 끄기', exact: true }).click();
  // 같은 화면의 메일 알림 카드에도 '꺼짐'이 있으므로 통보 카드의 상태만 본다
  await expect(
    page
      .locator('[aria-labelledby="webhook-title"]')
      .getByRole('definition')
      .filter({ hasText: /^꺼짐$/ }),
  ).toBeVisible();

  // API 키: 발급하면 한 번만 보이고, 서버가 인정하며, 회수한다
  await page.goto('/admin/line-keys');
  await page.getByRole('combobox').selectOption(id);
  await page.getByLabel('라인 키 이름', { exact: true }).fill('검사 라인');
  await page.getByRole('button', { name: '키 발급' }).click();
  const shown = page.getByRole('alert').filter({ hasText: '지금 한 번만 볼 수 있습니다' });
  await expect(shown).toBeVisible();
  const key = await shown.getByLabel('키', { exact: true }).inputValue();
  const keyId = (await shown.locator('.mono').last().textContent()) as string;
  expect(key.length).toBeGreaterThan(20);
  // 호출 예는 발급한 뒤에 Python 하나로, 이 프로젝트의 모델 번호를 채워 보인다
  const example = page.getByLabel('라인 PC 호출 예 (Python)');
  await expect(example).toContainText('requests.post');
  await expect(example).toContainText(`PROJECT = "${id}"`);
  await expect(example).not.toContainText('<모델 번호>');
  await shown.getByRole('button', { name: '복사했습니다. 닫기' }).click();
  await expect(page.getByText(key)).toHaveCount(0);
  await shot(page, 'line-6-keys');
  // 프로세스 토큰 서버는 키로 인증하지 않으므로 키 없는 단일 사진 판정은 거절한다
  const refused = await call(`/projects/${id}/models/none/infer`, { method: 'POST' });
  expect([401, 422]).toContain(refused.status);
  const keyRow = page.getByRole('row').filter({ hasText: '검사 라인' });
  await expect(keyRow).toContainText('사용한 적 없음');
  await keyRow.getByRole('button', { name: '키 설정' }).click();
  await page.getByLabel('수정할 라인 키 이름').fill('최종 검사 라인');
  await page.getByLabel('사진 도착 감시').check();
  await page.getByRole('button', { name: '키 설정 저장' }).click();
  const renamed = page.getByRole('row').filter({ hasText: '최종 검사 라인' });
  await expect(renamed).toBeVisible();
  await renamed.getByRole('button', { name: '회수' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '회수', exact: true }).click();
  await expect(renamed).toContainText('회수함');
  // 같은 번호를 서버에 다시 회수하면 성공(idempotent 아님)이면 이미 회수한 것이다
  const again = await call(`/projects/${id}/inference-keys/${keyId}`, { method: 'DELETE' });
  expect(again.status).toBeLessThan(500);
  expect(errors).toEqual([]);
});
