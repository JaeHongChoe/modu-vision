import {
  existsSync,
  mkdirSync,
  readdirSync,
  readFileSync,
  renameSync,
  rmSync,
  writeFileSync,
} from 'node:fs';
import { join } from 'node:path';
import { expect, test } from '@playwright/test';
import { api, call, detectionImage, seedDetection, shot, trainFast, until } from './site-helpers';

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

  const { id } = await seedDetection('e2e 실시간', 40, 28);
  await trainFast(id);
  rmSync(inputDir(), { recursive: true, force: true });
  mkdirSync(inputDir(), { recursive: true });

  // 시작 화면에서 실시간 검사 화면으로
  await page.goto(`/p/${id}/result/inspect`);
  await page.getByRole('button', { name: '실시간 검사 시작하기' }).click();
  await expect(page.getByRole('heading', { level: 1, name: '실시간 검사' })).toBeVisible();
  await page.getByRole('radio', { name: /이름 바꾸기/ }).check();
  await expect(page.getByText(/임시 이름\(예: 사진\.jpg\.tmp\)/)).toBeVisible();
  await page.getByLabel('안정화 대기 시간(초)').fill('0.5');
  await page.getByLabel('판정한 사진을 복사할 폴더').selectOption('검사 보관');
  await shot(page, 'line-1-watch-start');
  await page.getByRole('button', { name: '실시간 검사 시작', exact: true }).click();
  await expect(
    page.getByRole('heading', { level: 1, name: '실시간으로 검사하는 중입니다' }),
  ).toBeVisible();
  const runId = /\/inspect\/([^/?]+)/.exec(page.url())?.[1] as string;
  const started = await api<Run>(`/projects/${id}/inspections/${runId}`);
  expect(started.watch).toMatchObject({ publication: 'rename', copyTo: '검사 보관' });

  // 사진이 들어오는 대로 판정한다
  arrive(['cam-0.png', 'cam-1.png', 'cam-2.png', 'cam-3.png', 'cam-4.png', 'cam-5.png'], 100);
  const panel = page.locator('.watch-panel');
  const processed = panel.locator('.run-counts > div').first().locator('b');
  await expect
    .poll(async () => Number(await processed.textContent()), { timeout: 120_000 })
    .toBe(6);
  const six = await api<Run>(`/projects/${id}/inspections/${runId}`);
  expect(six.processed).toBe(6);
  expect(six.state).toBe('running');
  await shot(page, 'line-2-watch-running');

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
  await page.getByRole('combobox').selectOption(id);
  const server = await api<{
    items: { decisionId: string; time: string }[];
    nextCursor: string | null;
  }>(`/projects/${id}/decisions?limit=1000`);
  expect(server.items).toHaveLength(8);
  const table = page.getByRole('table').first();
  await expect(table.locator('tbody tr')).toHaveCount(8);
  await expect(page.getByText('이 쪽 8건')).toBeVisible();
  await shot(page, 'line-4-decisions');
  // 기간(yyyy-mm-dd, 시작일과 종료일 포함): 모든 결정을 덮는 기간은 8건, 마지막 결정 다음 날부터는 0건
  const pad = (n: number) => String(n).padStart(2, '0');
  const day = (ms: number) => {
    const d = new Date(ms);
    return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  };
  const firstAt = Date.parse(server.items[0]?.time as string);
  const lastAt = Date.parse(server.items.at(-1)?.time as string);
  const start = new Date(firstAt);
  start.setHours(0, 0, 0, 0);
  const end = new Date(lastAt);
  end.setHours(0, 0, 0, 0);
  end.setDate(end.getDate() + 1);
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
  expect(csvText).toContain('decisionId,time,project,source');
  expect(csvText.split('\n').filter((l) => l.includes('cam-')).length).toBe(8);
  const jsonl = page.waitForEvent('download');
  await page.getByRole('button', { name: 'JSON 줄로 내려받기' }).click();
  const lines = readFileSync((await (await jsonl).path())!, 'utf8')
    .trim()
    .split('\n');
  expect(lines).toHaveLength(8);
  expect(JSON.parse(lines[0] as string)).toMatchObject({ source: 'watch', publication: 'rename' });

  await page.getByLabel('시작일').fill(day(end.getTime()));
  await page.getByLabel('종료일').fill('');
  await page.getByRole('button', { name: '조회', exact: true }).click();
  await expect(page.getByText('이 기간에 기록된 결정이 없습니다.')).toBeVisible();

  // 통보 주소는 라인 연동에서 API 키 다음에 있다. HTTP는 거절, HTTPS는 암호를 한 번만 보인다
  await page.goto('/admin/line-keys');
  await page.getByRole('combobox').selectOption(id);
  await page.getByLabel('수신 주소').fill('http://mes.example/quality');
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
  await page.getByLabel('수신 주소').fill('https://192.0.2.1:9/quality');
  await page.getByRole('button', { name: '저장', exact: true }).click();
  const secretBox = page.getByRole('alert').filter({ hasText: '지금 한 번만 볼 수 있습니다' });
  await expect(secretBox).toBeVisible();
  expect((await secretBox.getByLabel('서명 암호').inputValue()).length).toBeGreaterThan(20);
  await expect(page.getByText('https://192.0.2.1:9/quality', { exact: true })).toBeVisible();
  // 서버가 접수한 시험 전송은 도달하지 못하는 주소이므로 실패 시도로 기록된다
  await page.getByRole('button', { name: '시험 전송' }).click();
  await expect(page.getByText('시험 전송을 접수했습니다.')).toBeVisible();
  await expect(page.getByText(/실패: /).first()).toBeVisible({ timeout: 20_000 });
  await shot(page, 'line-5-webhook');
  await page.getByRole('button', { name: '통보 끄기' }).click();
  await expect(page.getByText('꺼짐', { exact: true })).toBeVisible();

  // API 키: 발급하면 한 번만 보이고, 서버가 인정하며, 회수한다
  await page.goto('/admin/line-keys');
  await page.getByRole('combobox').selectOption(id);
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
  await shot(page, 'line-6-keys');
  await shown.getByRole('button', { name: '복사했습니다. 닫기' }).click();
  await expect(page.getByText(key)).toHaveCount(0);
  // 프로세스 토큰 서버는 키로 인증하지 않으므로 키 없는 단일 사진 판정은 거절한다
  const refused = await call(`/projects/${id}/models/none/infer`, { method: 'POST' });
  expect([401, 422]).toContain(refused.status);
  const keyRow = page.getByRole('row').filter({ hasText: keyId.trim() });
  await expect(keyRow).toContainText('사용한 적 없음');
  await keyRow.getByRole('button', { name: '회수' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '회수', exact: true }).click();
  await expect(keyRow).toContainText('회수함');
  // 같은 번호를 서버에 다시 회수하면 성공(idempotent 아님)이면 이미 회수한 것이다
  const again = await call(`/projects/${id}/inference-keys/${keyId}`, { method: 'DELETE' });
  expect(again.status).toBeLessThan(500);
  expect(errors).toEqual([]);
});
