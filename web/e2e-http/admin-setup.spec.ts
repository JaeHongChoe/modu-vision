import { createHash, randomBytes } from 'node:crypto';
import {
  copyFileSync,
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  rmSync,
  writeFileSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { basename, join } from 'node:path';
import { expect, test, type Page, type Locator } from '@playwright/test';
import { pasteText } from './pasteText';
import { api, call } from './site-helpers';

/**
 * 진짜 백엔드의 관리 요약, 사전 학습 파일 올리기(나누어 보내기·멈춤·이어 올리기·해시 거절), 서버 경로 승인.
 * 올리는 파일은 시험이 만든 무작위 바이트라 승인 대상과 해시가 다르다. 실제 승인은 게시자의 원본 파일이 필요하므로
 * MV_E2E_PRETRAINED_FILE이 그 파일(yolox_tiny_8x8.pth 또는 mscan_t_20230227-119e8c9f.pth)을 가리킬 때만 돈다.
 * 시험이 설치 폴더에 남긴 파일과 승인 기록은 끝에 지워 다른 시험에 영향을 주지 않는다.
 */

type Item = {
  recipe: string;
  task: 'detection' | 'segmentation';
  model: string;
  fileName: string;
  sha256: string;
  state: string;
  approvedVia?: string | null;
  licenceNote?: string | null;
  pendingUpload?: { uploadId: string; receivedBytes: number; sizeBytes: number } | null;
};
type Files = { enabled: boolean; installDir: string | null; items: Item[] };

const files = () => api<Files>('/server/pretrained');
const purpose = (task: Item['task']) =>
  task === 'detection' ? '불량 위치 검출용' : '불량 영역 분할용';
const card = (page: Page, item: Item) =>
  page.locator('.pretrained-card', { hasText: `${purpose(item.task)} · ${item.model}` });

// 시험 파일을 둘 임시 폴더. 모듈을 읽을 때가 아니라 시험 전에 만들어, 끝에 지운다.
let scratch = '';
test.beforeAll(() => {
  scratch = mkdtempSync(join(tmpdir(), 'mv-pretrained-'));
});
const installed: string[] = [];

test.afterAll(async () => {
  const { installDir, items } = await files();
  for (const item of items) {
    const pending = item.pendingUpload;
    if (pending) await api(`/server/pretrained/uploads/${pending.uploadId}`, undefined, 'DELETE');
  }
  if (installDir) for (const name of installed) rmSync(join(installDir, name), { force: true });
  rmSync(scratch, { recursive: true, force: true });
});

test('관리 화면은 요약으로 열리고 서버가 준 값과 같다', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const summary = await api<{
    users: unknown;
    pretrained: { enabled: boolean; approved: number; total: number };
    backup: { teamInstall: boolean };
  }>('/server/admin-summary');
  expect(summary.users).toBeNull();
  expect(summary.backup.teamInstall).toBe(false);
  await page.goto('/admin');
  await expect(page.getByRole('heading', { level: 1, name: '관리 요약' })).toBeVisible();
  const tiles = page.locator('.summary-tile');
  await expect(tiles).toHaveCount(6);
  await expect(tiles.and(page.getByLabel('사전 학습 파일', { exact: true }))).toContainText(
    `승인 ${summary.pretrained.approved} / ${summary.pretrained.total}`,
  );
  await expect(tiles.and(page.getByLabel('사전 학습 파일', { exact: true }))).toContainText(
    '불량 위치 검출과 영역 분할',
  );
  await expect(tiles.and(page.getByLabel('사용자', { exact: true }))).toContainText(
    '단일 사용자 설치',
  );
  await expect(tiles.and(page.getByLabel('백업', { exact: true }))).toContainText(
    '서버 백업 예약이 없습니다',
  );
  // 저장 공간 크기에 "0.0 GB"가 나오지 않는다 ("여유 420.0 GB"의 끝자리는 그 글이 아니다)
  await expect(page.locator('#main')).not.toContainText(/(^|[^\d])0\.0 GB/);
  await expect(tiles.and(page.getByLabel('저장 공간', { exact: true }))).toContainText(
    /여유 [\d,.]+ [KMGT]iB/,
  );
  await expect(page.locator('#main')).not.toContainText(/\b0\.0 GiB/);
  expect(errors).toEqual([]);
});

test('명령이 승인하는 파일이 모두 카드로 보이고, 없어도 되는 파일은 그렇게 적는다', async ({
  page,
}) => {
  const { items } = await files();
  const optional = items.find((i) => i.recipe === 'yolox_s')!;
  await page.goto('/admin/pretrained');
  await expect(page.locator('.pretrained-card')).toHaveCount(items.length);
  for (const item of items) await expect(card(page, item)).toHaveCount(1);
  const picks = page.locator('.pretrained-card input[type=file]');
  const names = await picks.evaluateAll((all) => all.map((e) => e.getAttribute('aria-label')));
  expect(new Set(names).size).toBe(names.length);
  if (optional.state === 'missing')
    await expect(card(page, optional)).toContainText('필수 파일이 아닙니다.');
  // 관리 요약은 꼭 있어야 하는 두 파일만 센다
  const { pretrained } = await api<{ pretrained: { total: number } }>('/server/admin-summary');
  expect(pretrained.total).toBe(2);
  // 서버에 복사했으나 승인하지 않은 상태: 승인하면 이후 자동 검출 학습의 모델이 바뀐다고 미리 말한다.
  // 이 서버에는 실제 파일이 없으므로 진짜 응답에서 이 파일의 상태만 바꾼다. 필수 파일에는 그 문장이 없다.
  await page.route('**/server/pretrained', async (route) => {
    const response = await route.fetch();
    const data = await response.json();
    const waiting = (i: { state: string }) => ({
      ...i,
      state: 'unapproved',
      sizeBytes: 1024,
      licenceNote: null,
      approvedAt: null,
      approvedBy: null,
      approvedVia: null,
    });
    await route.fulfill({ response, json: { ...data, items: data.items.map(waiting) } });
  });
  await page.reload();
  const effect = '이후의 모든 자동 검출 학습';
  await expect(card(page, optional)).toContainText('승인 대기');
  await expect(card(page, optional)).toContainText(effect);
  await expect(page.locator('.pretrained-card').filter({ hasText: effect })).toHaveCount(1);
});

async function verifyApprovalLimit(page: Page, block: Locator, button: string) {
  const field = block.getByLabel('라이선스와 승인 근거');
  const submit = block.getByRole('button', { name: button, exact: true });
  const valid = '승인 범위 확인 '.repeat(125).slice(0, 994) + '🟡승인 불가';
  expect([...valid]).toHaveLength(1000);
  const over = '첫' + valid;
  const requests: string[] = [];
  page.on('request', (r) => {
    if (r.method() === 'POST' && /\/server\/pretrained\/.*\/(approval|complete)$/.test(r.url()))
      requests.push(r.method());
  });
  await pasteText(field, '\u115f\u3164\u2800');
  await expect(field).toHaveAccessibleDescription(/읽을 수 있는 문자/);
  await expect(field).toHaveAttribute('aria-invalid', 'true');
  await expect(submit).toBeDisabled();
  await field.evaluate((input: HTMLTextAreaElement) => input.form!.requestSubmit());
  await pasteText(field, over);
  await expect(field).toHaveValue(over);
  await expect(field).toHaveAttribute('aria-invalid', 'true');
  await expect(field).toHaveAccessibleDescription(/1,001자.*1,000자/);
  await expect(submit).toBeDisabled();
  await field.evaluate((input: HTMLTextAreaElement) => input.form!.requestSubmit());
  await expect(field).toHaveValue(over);
  await pasteText(field, '  ' + valid + '  ');
  await expect(field).toHaveValue('  ' + valid + '  ');
  await expect(field).not.toHaveAttribute('aria-invalid', 'true');
  await expect(submit).toBeEnabled();
  expect(requests).toHaveLength(0);
}

test('다른 파일은 나누어 받고, 멈췄다 이어 올려도 전체 해시가 달라 설치하지 않고 지운다', async ({
  page,
}) => {
  const before = await files();
  const item = before.items.find((i) => i.state === 'missing') ?? before.items[0]!;
  // 8 MiB 조각 다섯 개 남짓
  const path = join(scratch, item.fileName);
  writeFileSync(path, randomBytes(36 * 1024 * 1024 + 123));
  // 첫 조각만 보내고 나머지는 멈춤을 누를 때까지 붙잡는다. 이 길은 시험이 끝날 때까지 거두지 않는다:
  // 페이지의 마지막 길을 거두는 순간에 나간 요청은 사라질 수 있다.
  let stopped = () => {};
  const stop = new Promise<void>((resolve) => (stopped = resolve));
  await page.route(/\/server\/pretrained\/uploads\/[^/?]+\?offset=\d+$/, async (route) => {
    if (!route.request().url().endsWith('?offset=0')) await stop;
    await route.continue();
  });
  await page.goto('/admin/pretrained');
  const upload = card(page, item).locator('.upload-block');
  await upload.getByLabel(`${purpose(item.task)} 사전 학습 파일 선택`).setInputFiles(path);
  // "0바이트 받음 (0%)"은 아직 받은 조각이 없다는 뜻이다
  await expect(upload.getByText(/받음 \([1-9]\d*%\)/)).toBeVisible();
  await upload.getByRole('button', { name: '멈춤' }).click();
  await expect(upload.getByText(/멈췄습니다/)).toBeVisible();
  stopped();
  // 서버에 받은 만큼 남아 있고, 다시 열어도 이어 올릴 수 있다고 말한다
  const pending = (await files()).items.find((i) => i.recipe === item.recipe)?.pendingUpload;
  expect(pending?.receivedBytes).toBeGreaterThan(0);
  expect(pending!.receivedBytes % (8 * 1024 * 1024)).toBe(0);
  expect(pending!.receivedBytes).toBeLessThan(pending!.sizeBytes);
  await page.reload();
  await expect(card(page, item).getByText(/이전에 올리다 멈춘 파일이 있습니다/)).toBeVisible();
  const again = card(page, item).locator('.upload-block');
  await again.getByLabel(`${purpose(item.task)} 사전 학습 파일 선택`).setInputFiles(path);
  await expect(again.getByText('파일을 모두 받았습니다.', { exact: false })).toBeVisible({
    timeout: 60_000,
  });
  await verifyApprovalLimit(page, again, '해시 확인 후 승인');
  await again.getByLabel('라이선스와 승인 근거').fill('시험: 승인 대상이 아닌 파일');
  await again.getByRole('button', { name: '해시 확인 후 승인' }).click();
  const digest = createHash('sha256').update(readFileSync(path)).digest('hex');
  await expect(
    again.getByText(`받은 파일의 SHA-256(${digest.slice(0, 12)}…)`, { exact: false }),
  ).toBeVisible();
  const after = (await files()).items.find((i) => i.recipe === item.recipe)!;
  expect(after.state).toBe(item.state);
  expect(after.pendingUpload).toBeNull();
  expect(existsSync(join(before.installDir!, item.fileName))).toBe(item.state !== 'missing');
});

test('파일 수신 후 버리기가 끊기면 오류와 파일 이름을 보이고 다시 시도한다', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(error.message));
  const item = (await files()).items.find((i) => i.state === 'missing')!;
  await page.goto('/admin/pretrained');
  const upload = card(page, item).locator('.upload-block');
  await upload.getByLabel(`${purpose(item.task)} 사전 학습 파일 선택`).setInputFiles({
    name: item.fileName,
    mimeType: 'application/octet-stream',
    buffer: randomBytes(1024),
  });
  await expect(upload.getByText(`고른 파일 · ${item.fileName}`)).toBeVisible();
  const discard = upload.getByRole('button', { name: '받은 파일 버리기' });
  await expect(discard).toBeVisible();
  await page.route('**/pretrained/uploads/*', (route) => route.abort('connectionreset'), {
    times: 1,
  });
  await discard.click();
  await expect(upload.getByRole('alert')).toContainText(
    '받은 부분을 버렸는지 확인하지 못했습니다.',
  );
  await expect(upload.getByRole('alert')).toContainText('현재 상태');
  await expect(discard).toBeEnabled();
  await expect(upload.getByText(`고른 파일 · ${item.fileName}`)).toBeVisible();
  await page.reload();
  await expect(upload.getByTestId('pretrained-received')).toContainText(item.fileName);
  await discard.click();
  await expect(discard).toHaveCount(0);
  await expect(upload.getByRole('alert')).toHaveCount(0);
  expect((await files()).items.find((i) => i.recipe === item.recipe)?.pendingUpload).toBeNull();
  expect(errors).toEqual([]);
});

test('작은 파일도 받은 양과 실제 설치 크기를 0으로 표시하지 않는다', async ({ page }) => {
  const { installDir, items } = await files();
  const item = items.find((i) => i.state === 'missing');
  test.skip(!item || !installDir, '설치되지 않은 사전 학습 파일이 없어 이 장면을 만들 수 없다');
  mkdirSync(installDir!, { recursive: true });
  const tiny = randomBytes(20);
  const path = join(installDir!, item!.fileName);
  writeFileSync(path, tiny, { flag: 'wx' });
  try {
    await page.goto('/admin/pretrained');
    const c = card(page, item!);
    await expect(c).toContainText('해시 불일치');
    await expect(c.getByText('20바이트', { exact: true })).toBeVisible();
    const upload = c.locator('.upload-block');
    await upload
      .locator('input[type=file]')
      .setInputFiles({ name: item!.fileName, mimeType: 'application/octet-stream', buffer: tiny });
    await expect(upload.getByRole('alert')).toContainText('1 KiB');
    expect((await files()).items.find((i) => i.recipe === item!.recipe)?.pendingUpload).toBeNull();
    // 이전에 이미 올라간 작은 파일도 받은 양과 버리기 동작을 유지한다.
    const { uploadId } = await api<{ uploadId: string }>(
      `/server/pretrained/${item!.recipe}/uploads`,
      {
        fileName: item!.fileName,
        sizeBytes: tiny.length,
      },
    );
    expect(
      (
        await call(`/server/pretrained/uploads/${uploadId}?offset=0`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/octet-stream' },
          body: tiny,
        })
      ).status,
    ).toBe(200);
    await page.reload();
    await expect(upload).toContainText('20바이트');
    await upload.getByRole('button', { name: '받은 파일 버리기', exact: true }).click();
    await expect(upload.getByTestId('pretrained-received')).toHaveCount(0);
  } finally {
    rmSync(path, { force: true });
  }
});

test('서버 폴더에 복사한 파일은 전체 해시가 다르면 승인하지 않는다', async ({ page }) => {
  const { installDir, items } = await files();
  const item = items.find((i) => i.state === 'missing');
  test.skip(!item || !installDir, '설치되지 않은 사전 학습 파일이 없어 이 장면을 만들 수 없다');
  writeFileSync(join(installDir!, item!.fileName), randomBytes(1024));
  installed.push(item!.fileName);
  await page.goto('/admin/pretrained');
  const c = card(page, item!);
  await expect(c).toContainText('해시 불일치');
  await c.getByText('서버에 직접 복사한 파일 승인').click();
  await verifyApprovalLimit(page, c.locator('details'), '서버 파일 확인 후 승인');
  await c.locator('details').getByLabel('라이선스와 승인 근거').fill('시험: 손상된 파일');
  await c.getByRole('button', { name: '서버 파일 확인 후 승인' }).click();
  await expect(c.getByRole('alert')).toContainText('SHA-256');
  expect((await files()).items.find((i) => i.recipe === item!.recipe)?.state).toBe('invalid');
  rmSync(join(installDir!, item!.fileName), { force: true });
});

test('게시자의 원본 파일을 올리면 전체 해시를 확인해 설치하고 승인 기록을 남긴다', async ({
  page,
}) => {
  const source = process.env.MV_E2E_PRETRAINED_FILE;
  test.skip(!source, 'MV_E2E_PRETRAINED_FILE이 없으면 승인 대상 원본 파일이 없다');
  test.setTimeout(300_000);
  const { installDir, items } = await files();
  const item = items.find((i) => i.fileName === basename(source!));
  test.skip(!item || item.state === 'approved', '원본 파일의 레시피가 없거나 이미 승인되어 있다');
  const path = join(scratch, item!.fileName);
  copyFileSync(source!, path);
  installed.push(item!.fileName, `${item!.sha256}.approval.json`);
  await page.goto('/admin/pretrained');
  const upload = card(page, item!).locator('.upload-block');
  await upload.locator('input[type=file]').setInputFiles(path);
  await expect(upload.getByText('파일을 모두 받았습니다.', { exact: false })).toBeVisible({
    timeout: 120_000,
  });
  await upload.getByLabel('라이선스와 승인 근거').fill('시험: 게시자 표기 확인');
  await upload.getByRole('button', { name: '해시 확인 후 승인' }).click();
  await expect(card(page, item!)).toContainText('승인됨', { timeout: 60_000 });
  await expect(card(page, item!)).toContainText('화면에서 올림');
  const after = (await files()).items.find((i) => i.recipe === item!.recipe)!;
  expect(after).toMatchObject({ state: 'approved', approvedVia: 'upload' });
  expect(after.licenceNote).toBe('시험: 게시자 표기 확인');
  expect(existsSync(join(installDir!, `${item!.sha256}.approval.json`))).toBe(true);
});

/** 보낸 파일을 지울 때도 접수 응답과 다시 읽은 전송 번호를 대조한다. */
async function registration(page: Page) {
  const item = (await files()).items.find((i) => i.state === 'missing' && !i.pendingUpload);
  if (!item) throw new Error('등록을 시험할 빈 파일 항목이 없습니다.');
  await page.goto('/admin/pretrained');
  const c = card(page, item);
  const upload = c.locator('.upload-block');
  const direct = c.locator('details').filter({ hasText: '서버에 직접 복사한 파일 승인' });
  const picker = upload.locator('input[type=file]');
  const input = upload.getByLabel('라이선스와 승인 근거');
  const problem = c.getByRole('alert');
  const discard = upload.getByRole('button', { name: '받은 파일 버리기', exact: true });
  const finish = upload.getByRole('button', { name: '해시 확인 후 승인' });
  const choose = upload.getByRole('button', { name: '파일 선택', exact: true });
  const pending = async () =>
    (await files()).items.find((i) => i.recipe === item.recipe)!.pendingUpload;
  const file = {
    name: item.fileName,
    mimeType: 'application/octet-stream',
    buffer: randomBytes(1024),
  };
  const close = async () => {
    await problem.getByRole('button', { name: '안내 닫기' }).click();
    await expect(problem).toHaveCount(0);
  };
  return {
    c,
    item,
    upload,
    direct,
    picker,
    input,
    problem,
    discard,
    finish,
    choose,
    pending,
    file,
    close,
  };
}

test('수신과 삭제의 응답이 불확실하면 받은 파일을 대조하고 조회만 다시 한다', async ({ page }) => {
  const errors: Error[] = [];
  page.on('pageerror', (e) => errors.push(e));
  const {
    item,
    picker,
    upload,
    problem,
    discard,
    finish,
    choose,
    input,
    direct,
    pending,
    file,
    close,
  } = await registration(page);
  const start = '**/server/pretrained/' + item.recipe + '/uploads';
  const remove = '**/server/pretrained/uploads/*';
  let posts = 0,
    deletes = 0;
  for (const step of ['공간 부족', '잘린 응답', '접수 누락']) {
    await page.route(start, (r) => {
      posts++;
      if (step === '공간 부족') return r.fulfill({ status: 507, body: '' });
      return r.fulfill({ body: step === '접수 누락' ? '{}' : '{' });
    });
    await picker.setInputFiles(file);
    await expect(problem).toContainText('파일을 얼마나 받았는지 확인하지 못했습니다.');
    await expect(problem).not.toContainText(/SyntaxError|JSON|Unexpected/);
    await expect(finish).toHaveCount(0);
    await expect(upload).not.toContainText(/NaN|파일을 모두 받았습니다/);
    if (step === '공간 부족')
      await expect(problem.getByRole('link')).toHaveAttribute('href', '/admin/storage');
    await close();
    expect(await pending()).toBeNull();
    await page.unroute(start);
  }
  expect(posts).toBe(3);
  await picker.setInputFiles(file);
  await expect(finish).toBeEnabled();
  await expect(discard).toBeEnabled();
  await page.reload();
  const original = await pending();
  const review = '파일을 대조한 내용입니다.';
  await input.fill(review);
  await direct.locator('summary').click();
  for (const step of ['공간 부족', '삭제 미반영', '응답 유실']) {
    let release!: () => void;
    const wait = new Promise<void>((resolve) => {
      release = resolve;
    });
    const before = deletes;
    await page.route(remove, async (r) => {
      if (r.request().method() !== 'DELETE') return r.continue();
      deletes++;
      await wait;
      if (step === '공간 부족') return r.fulfill({ status: 507, body: '' });
      if (step === '삭제 미반영') return r.fulfill({ status: 204 });
      expect((await r.fetch()).status()).toBe(204);
      return r.abort('connectionreset');
    });
    try {
      await discard.click();
      await expect.poll(() => deletes).toBe(before + 1);
      for (const field of [
        picker,
        finish,
        choose,
        input,
        direct.getByRole('button', { name: '서버 파일 확인 후 승인' }),
      ])
        await expect(field).toBeDisabled();
    } finally {
      release();
    }
    await expect(problem).toContainText('받은 부분을 버렸는지 확인하지 못했습니다.');
    await expect(problem).toContainText('현재 상태');
    if (step === '공간 부족')
      await expect(problem.getByRole('link')).toHaveAttribute('href', '/admin/storage');
    const read = page.waitForResponse((r) => r.url().endsWith('/server/pretrained'));
    await problem.getByRole('button', { name: '파일 상태 다시 읽기' }).click();
    await read;
    if (step === '응답 유실') {
      expect(await pending()).toBeNull();
      await expect(discard).toHaveCount(0);
      await expect(finish).toHaveCount(0);
    } else {
      expect(await pending()).toEqual(original);
      await expect(input).toHaveValue(review);
      await expect(discard).toBeEnabled();
    }
    await close();
    expect(deletes).toBe(before + 1);
    await page.unrouteAll({ behavior: 'wait' });
  }
  expect(errors).toEqual([]);
});

test('다른 전송으로 바뀌면 이전 전송의 승인 근거를 적용하지 않는다', async ({ page }) => {
  const { item, picker, pending, file, input, finish, discard, upload, problem } =
    await registration(page);
  await picker.setInputFiles(file);
  await expect(finish).toBeEnabled();
  await page.reload();
  await input.fill('처음 받은 자료만 확인했습니다.');
  const original = (await pending())!;
  const path = '/server/pretrained/uploads/';
  await api(path + original.uploadId, undefined, 'DELETE');
  const fileName = '다른 원본.bin';
  const started = await api<{ uploadId: string }>(
    '/server/pretrained/' + item.recipe + '/uploads',
    { fileName, sizeBytes: 33 },
  );
  expect(
    (
      await call(path + started.uploadId + '?offset=0', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/octet-stream' },
        body: randomBytes(33),
      })
    ).status,
  ).toBe(200);
  await discard.click();
  await expect(problem).toBeVisible();
  await expect(upload).toContainText(fileName);
  await expect(input).toHaveValue('');
  expect((await pending())?.uploadId).toBe(started.uploadId);
  await discard.click();
  await expect(finish).toHaveCount(0);
  await expect(picker).toBeEnabled();
  await expect(discard).toHaveCount(0);
  expect(await pending()).toBeNull();
});

test('승인 응답이 비었거나 실제 상태와 다르면 설치 성공으로 표시하지 않는다', async ({ page }) => {
  const { c, item, picker, input, finish, discard, direct, choose, problem, pending, file, close } =
    await registration(page);
  await picker.setInputFiles(file);
  await expect(finish).toBeEnabled();
  // 화면을 닫았다가 돌아온 상태에서 직접 복사 승인과 업로드 승인을 모두 열어 둔다.
  await page.reload();
  await direct.locator('summary').click();
  const review = '게시자와 사용 범위 확인';
  const path = '**/server/pretrained/uploads/*/complete';
  const installation = direct.getByRole('button', { name: '서버 파일 확인 후 승인' });
  await input.fill(review);
  const original = await pending();
  let requests = 0;
  for (const step of [
    '응답 중단',
    '빈 응답',
    '잘린 응답',
    '저장 공간',
    '다른 근거',
    '조회 불일치',
  ]) {
    let release!: () => void;
    const wait = new Promise<void>((resolve) => {
      release = resolve;
    });
    const before = requests;
    await page.route(path, async (route) => {
      requests++;
      expect(route.request().postDataJSON()).toEqual({ licenceNote: review, ifUnapproved: true });
      await wait;
      if (step === '응답 중단') return route.abort('connectionreset');
      if (step === '잘린 응답') return route.fulfill({ body: '{' });
      if (step === '저장 공간') return route.fulfill({ status: 507, body: '' });
      if (step === '빈 응답') return route.fulfill({ json: {} });
      const data = await files();
      Object.assign(
        data.items.find((i) => i.recipe === item.recipe)!,
        {
          state: 'approved',
          pendingUpload: null,
          approvedVia: 'upload',
          approvedAt: new Date().toISOString(),
          approvedBy: '관리자',
          sizeBytes: file.buffer.length,
          licenceNote: step === '다른 근거' ? '다른 검토' : review,
        },
      );
      return route.fulfill({ json: data });
    });
    try {
      await finish.click();
      await expect.poll(() => requests).toBe(before + 1);
      for (const field of [
        picker,
        choose,
        input,
        discard,
        installation,
        direct.getByLabel('라이선스와 승인 근거'),
      ])
        await expect(field).toBeDisabled();
    } finally {
      release();
    }
    await expect(problem).toContainText('이번 요청의 승인 결과를 확인하지 못했습니다.');
    if (step === '조회 불일치')
      await expect(problem).toContainText('승인 응답과 현재 파일 상태가 다릅니다.');
    await expect(problem).toContainText('설치되지 않음');
    await expect(problem).not.toContainText(/JSON|Unexpected|SyntaxError/);
    if (step === '저장 공간')
      await expect(problem.getByRole('link')).toHaveAttribute('href', '/admin/storage');
    await expect(page.getByText(/승인 기록을 남겼습니다/)).toHaveCount(0);
    await expect(input).toHaveValue(review);
    await expect(finish).toBeEnabled();
    expect(await pending()).toEqual(original);
    await close();
    expect(requests).toBe(before + 1);
    await page.unrouteAll({ behavior: 'wait' });
  }
  // 실제 서버도 임의의 파일은 해시를 대조한 뒤 거부한다.
  await finish.click();
  await expect(c.getByRole('alert')).toContainText('SHA-256');
  expect(await pending()).toBeNull();
  await expect(c).toContainText('설치되지 않음');
});

test('설치 명령과 이전 승인 기록에서 없는 항목을 구분한다', async ({ page }) => {
  const data = await files();
  const target = data.items[0]!;
  const c = card(page, target);
  let legacy = false;
  await page.route('**/server/pretrained', async (route) => {
    const receipt = {
      state: 'approved',
      pendingUpload: null,
      sizeBytes: 20,
      approvedAt: legacy ? null : '2026-01-01T12:34:56Z',
      approvedVia: legacy ? null : 'command',
      approvedBy: null,
      licenceNote: '게시자 표기와 사용 범위 확인',
    };
    return route.fulfill({ json: { ...data, items: [{ ...target, ...receipt }] } });
  });
  await page.goto('/admin/pretrained');
  await expect(c).toContainText(/\d\d:\d\d:56 \([^)]+\) · 승인자 기록 없음 · 설치 명령으로 등록/);
  await expect(c).toContainText('게시자 표기와 사용 범위 확인');
  await expect(c).not.toContainText('시각 기록 없음');
  legacy = true;
  await page.reload();
  await expect(c).toContainText('시각 기록 없음 · 승인자 기록 없음 · 등록 방법 기록 없음');
  await expect(c).toContainText('게시자 표기와 사용 범위 확인');
  await expect(c).not.toContainText('설치 명령으로 등록');
});

test('파일 승인이 겹치면 먼저 저장한 검토와 이번 요청을 구분한다', async ({ page }) => {
  const data = await files();
  const target = data.items[0]!;
  const c = card(page, target);
  const note = '이전 화면에서 작성한 검토';
  const saved = '먼저 확인한 근거';
  const status = { ...target, sizeBytes: 20, state: 'unapproved', pendingUpload: null };
  await page.route('**/server/pretrained', (route) =>
    route.fulfill({ json: { ...data, items: [status] } }),
  );
  let requests = 0;
  const payloads: unknown[] = [];
  await page.route('**/server/pretrained/*/approval', async (route) => {
    payloads.push(route.request().postDataJSON());
    if (++requests === 1) return route.fulfill({ status: 409, json: { code: 'approval_busy' } });
    Object.assign(status, {
      state: 'approved',
      approvedBy: '검토자',
      approvedVia: 'server_path',
      approvedAt: new Date().toISOString(),
      licenceNote: saved,
    });
    await route.fulfill({ status: 412, json: { code: 'approval_changed' } });
  });
  await page.goto('/admin/pretrained');
  const input = c.getByLabel('라이선스와 승인 근거');
  const submit = c.getByRole('button', { name: '해시 확인 후 승인' });
  const problem = c.getByRole('alert');
  await input.fill(note);
  await submit.click();
  await expect(problem).toContainText('같은 파일의 다른 승인 요청');
  await expect(input).toHaveValue(note);
  await problem.getByRole('button', { name: '파일 상태 다시 읽기' }).click();
  await expect(problem.getByRole('button', { name: '파일 상태 다시 읽기' })).toBeEnabled();
  expect(requests).toBe(1);
  await submit.click();
  await expect(problem).toContainText('먼저 저장된 승인 기록');
  await expect(problem).toContainText('이번 요청을 반영하지 않았습니다.');
  await expect(c).toContainText(saved);
  await expect(c).not.toContainText('승인 기록을 남겼습니다');
  await expect(submit).toHaveCount(0);
  await problem.getByRole('button', { name: '안내 닫기' }).click();
  await expect(problem).toHaveCount(0);
  await expect(c).toContainText(saved);
  expect(payloads).toEqual(Array(2).fill({ licenceNote: note, ifUnapproved: true }));
});

test('받은 파일을 지울 수 없으면 같은 전송을 찾아 정리하고 불일치한 파일의 승인을 권하지 않는다', async ({
  page,
}) => {
  const { picker, file, input, pending, upload, problem, discard, finish } =
    await registration(page);
  await picker.setInputFiles(file);
  await expect(finish).toBeEnabled();
  const original = await pending();
  const remove = '**/server/pretrained/uploads/*';
  const check = '**/server/pretrained/uploads/*/complete';
  let deletes = 0;
  await page.route(remove, (route) => {
    if (route.request().method() !== 'DELETE') return route.continue();
    deletes++;
    return route.fulfill({ status: 409, json: { code: 'upload_delete_failed' } });
  });
  await discard.click();
  await expect(problem).toContainText('받은 파일을 지우지 못했습니다.');
  await expect(problem).toContainText('설치 관리자');
  await expect(problem).not.toContainText('버렸는지 확인하지 못했습니다.');
  await problem.getByRole('button', { name: '파일 상태 다시 읽기' }).click();
  await expect(problem.getByRole('button', { name: '파일 상태 다시 읽기' })).toBeEnabled();
  expect(deletes).toBe(1);
  expect(await pending()).toEqual(original);
  await page.route(check, (route) =>
    route.fulfill({
      status: 422,
      json: {
        code: 'hash_mismatch',
        message: '받은 파일의 SHA-256이 다릅니다. 받은 파일을 지우지 못했습니다.',
      },
    }),
  );
  await input.fill('다른 파일입니다.');
  await finish.click();
  await expect(problem).toContainText('SHA-256');
  await expect(problem).toContainText('지우지 못했습니다.');
  await expect(upload).toContainText(file.name);
  await expect(upload).not.toContainText(/승인하면 등록이 끝납니다|파일을 모두 받았습니다/);
  await expect(finish).toHaveCount(0);
  await discard.click();
  await expect(problem).toContainText('받은 파일을 지우지 못했습니다.');
  await expect(finish).toHaveCount(0);
  expect(deletes).toBe(2);
  await page.unroute(remove);
  await page.unroute(check);
  await discard.click();
  await expect(discard).toHaveCount(0);
  await expect(problem).toHaveCount(0);
  expect(await pending()).toBeNull();
  // 버리는 동안에도 단추 이름은 바뀐다. 목록을 다시 읽고 파일 선택이 실제로 열린 뒤 올린다.
  await expect(picker).toBeEnabled();
  await picker.setInputFiles(file);
  await expect(finish).toBeEnabled();
  expect((await pending())!.uploadId).not.toBe(original!.uploadId);
  await discard.click();
  await expect(discard).toHaveCount(0);
});
