import { expect, test, type Page } from '@playwright/test';
import { chooseTask } from '../e2e/home';
import {
  api,
  sleep,
  upload,
  call,
  confirmScratchStart,
  pickStrength,
  token,
  backend,
} from './site-helpers';
import { partImage } from './images';
import { blobPhoto, photosOf } from './label-photos';
import { request as httpRequest } from 'node:http';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';
import { resolve, join } from 'node:path';
import { mkdtempSync, writeFileSync } from 'node:fs';

// 첫 쓰기의 성공은 브라우저에 돌려주기 전에 확인한다. 마지막 화면과 저장 결과만 예상 실패다.
async function lose(page: Page, path: RegExp) {
  const codes: number[] = [];
  await page.route(path, async (route) => {
    if (codes.length || route.request().method() === 'GET') return route.continue();
    const response = await route.fetch();
    codes.push(response.status());
    await route.abort('connectionreset');
  });
  return async (status: number) => {
    await expect.poll(() => codes).toEqual([status]);
    await sleep(650);
  };
}
const button = (p: Page, name: string) => p.getByRole('button', { name, exact: true });
const project = async (task = 'classification') =>
  (await api<{ id: string }>('/projects', { name: '연결 ' + Date.now(), task })).id;

test('N1 프로젝트 만들기 응답을 잃고 같은 입력으로 다시 눌러도 한 건만 생긴다', async ({
  page,
}) => {
  await page.goto('/');
  await chooseTask(page, '양품/불량 분류');
  const name = '응답 확인 ' + Date.now();
  await page.getByLabel('프로젝트 이름').fill(name);
  const create = page
    .locator('#main')
    .getByRole('button', { name: '프로젝트 만들기', exact: true });
  const listed = async () =>
    (await api<{ items: { id: string; name: string }[] }>('/projects')).items.filter(
      (x) => x.name === name,
    );
  const sent: (string | undefined)[] = [];
  await page.route(/\/api\/v2\/projects$/, async (route) => {
    if (route.request().method() !== 'POST') return route.continue();
    sent.push(route.request().headers()['idempotency-key']);
    if (sent.length === 1) {
      const response = await route.fetch();
      expect(response.status()).toBe(201);
      return route.abort('connectionreset');
    }
    if (sent.length < 5) return route.fulfill({ status: 503, body: '<html>503</html>' });
    return route.continue();
  });
  await create.click();
  await expect(page.getByText(/프로젝트 만들기가 시작되었는지 확인하고 있습니다/)).toBeVisible();
  await expect(page.getByLabel('프로젝트 이름')).not.toBeEditable();
  await expect.poll(listed).toHaveLength(1);
  await expect(page.getByRole('alert').filter({ hasText: '확인하지 못했습니다' })).toBeVisible();
  expect(sent).toHaveLength(4);
  expect(sent[0]).toBeTruthy();
  await create.click();
  await expect(page).toHaveURL(new RegExp('/p/' + (await listed())[0]!.id + '/data'));
  expect(sent).toEqual(Array(5).fill(sent[0]));
  const rows = await listed();
  expect(rows).toHaveLength(1);
});
async function canvas(p: Page, task: string) {
  const id = await project(task);
  await api('/projects/' + id + '/labels', { name: '흠' });
  await upload(id, [{ name: 'x.png', buffer: blobPhoto(31).buffer }]);
  await p.goto('/p/' + id + '/data');
  return id;
}
async function stroke(p: Page, mask: boolean, offset: number) {
  const area = mask
    ? p.getByRole('application', { name: /마스크 편집 영역/ })
    : p.locator('.stage');
  await expect(area).toHaveAttribute('aria-busy', 'false');
  await area.scrollIntoViewIfNeeded();
  const b = (await area.boundingBox())!;
  await p.mouse.move(b.x + b.width * offset, b.y + b.height * 0.35);
  await p.mouse.down();
  await p.mouse.move(b.x + b.width * (offset + 0.12), b.y + b.height * 0.53, { steps: 7 });
  await p.mouse.up();
}

for (const mask of [true, false]) {
  test(
    mask
      ? 'N2 저장한 획의 응답만 끊겼을 때 사라졌다고 하지 않는다'
      : 'N3 같은 박스를 다시 보낼 때 다른 편집자가 고쳤다고 하지 않는다',
    async ({ page }) => {
      const id = await canvas(page, mask ? 'segmentation' : 'detection');
      const lost = await lose(page, mask ? /\/mask$/ : /\/annotation$/);
      await stroke(page, mask, 0.35);
      if (mask) await button(page, '저장').click();
      await lost(200);
      const retry = button(page, mask ? '저장' : '다시 저장');
      if ((await retry.isVisible()) && (await retry.isEnabled())) {
        await retry.click();
        await sleep(1200);
      }
      const [saved] = await photosOf(id);
      if (mask) expect(saved?.maskClasses).toEqual(['흠']);
      else expect(saved?.boxes).toHaveLength(1);
      const line = await page.locator('.save-line,[role=alert]').allTextContents();

      expect(line.join(' ')).not.toMatch(/다른 편집자|다른 곳에서 이 사진|사라졌으니/);
    },
  );
}

test('N4 삭제 응답이 끊겨도 지워진 사진은 선택 목록에 남지 않는다', async ({ page }) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '삭제 ' + Date.now(),
    task: 'classification',
    variant: 'goodbad',
    normalLabel: '양품',
  });
  await upload(id, [
    { name: 'a.png', path: '양품/a.png', buffer: partImage(12, false) },
    { name: 'b.png', path: '흠/b.png', buffer: partImage(13, true) },
  ]);
  await page.goto('/p/' + id + '/data');
  const first = page.locator('[id="bin-l:양품"] button.thumb');
  await first.click();
  const lost = await lose(page, /\/photos\//);
  await button(page, '삭제').click();
  await button(page, '영구 삭제').click();
  await lost(200);
  expect((await photosOf(id)).map((row) => row.name)).toEqual(['b.png']);
  await expect(page.getByText(/응답이 끊겨 사진 목록을 다시 읽었습니다/).first()).toBeVisible();
  await expect(page.locator('.selbar')).toHaveCount(0);
  await expect(first).toHaveCount(0, { timeout: 10000 });
});

test('N5 서버가 접수한 학습을 시작 실패로 단정하지 않는다', async ({ page }) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '접수 ' + Date.now(),
    task: 'classification',
    variant: 'goodbad',
    normalLabel: '양품',
  });
  const root = '/projects/' + id;
  await upload(
    id,
    Array.from({ length: 16 }, (_, i) => ({
      name: i + '.png',
      path: (i < 8 ? '양품' : '흠') + '/' + i + '.png',
      buffer: partImage(i + 300, i >= 8),
    })),
  );
  await page.goto('/p/' + id + '/train');
  await pickStrength(page, '빠르게');
  await confirmScratchStart(page);
  let job = '';
  const keys: (string | undefined)[] = [];
  page.on('request', (request) => {
    if (request.url().endsWith('/training') && request.method() === 'POST')
      keys.push(request.headers()['idempotency-key']);
  });
  await page.route(
    /\/training$/,
    async (r) => {
      const response = await r.fetch();
      if (response.status() === 202) job = (await response.json()).id;
      await r.abort('connectionreset');
    },
    { times: 1 },
  );
  let feedback: string;
  try {
    await button(page, '학습 시작').click();
    await expect.poll(() => job, { timeout: 10000 }).not.toBe('');
    const accepted = await api<{ state: string }>(root + '/jobs/' + job);
    expect(accepted.state).not.toMatch(/failed|cancelled|stopped/);
    await expect.poll(() => keys.length).toBe(2);
    expect(keys[0]).toBeTruthy();
    expect(keys[1]).toBe(keys[0]);
    await expect(page.getByText(/시작되었는지 확인하고 있습니다/)).toHaveCount(0);
    feedback = (await page.locator('[role=alert]').allTextContents()).join(' ');
  } finally {
    if (job) await call(root + '/jobs/' + job + '/cancel', { method: 'POST', json: {} });
  }
  expect(feedback).not.toContain('학습을 시작하지 못했습니다');
});
const model = 'job_browser_saved_evaluation';
// 기존 시험의 합성 분류 평가에 실제로 실행할 수 있는 작은 ONNX 그래프를 넣는다.
async function seeded() {
  const dir = process.env.MV_E2E_TMP!;
  const env = {
    ...process.env,
    VISION_AI_STUDIO_USER_DATA_DIR: join(dir, 'seed-data'),
    MODU_FLOW_TEMPLATE_DIR: join(dir, 'seed-flow'),
    MODU_SPLIT_MANIFEST_DIR: join(dir, 'seed-splits'),
    MODU_THUMBNAIL_CACHE_DIR: join(dir, 'seed-thumb'),
    MODU_INSPECTION_ROOTS: resolve(process.env.MV_E2E_INSPECT_IN!, '../..'),
    VISION_RESOURCE_LEASE_DB: undefined,
  };
  const { stdout } = await promisify(execFile)(
    (process.env.MV_E2E_PYTHON ?? process.env.VISION_AI_PYTHON)!,
    [
      '-c',
      `
from importlib import import_module
from pathlib import Path
import sys
from backend.tests.test_photo_hold_gap_2026_12_22 import red_mark_classifier
from backend.api.routes_project import _load_project_unfenced
fixture=import_module('web.e2e-http.model_use_fixture')
directory=Path(sys.argv[1])
pid=fixture.seed(directory,6,9,0,0)
project=_load_project_unfenced(next(directory.glob('*-'+pid)))
red_mark_classifier(Path(project['models_dir'])/fixture.MODEL)
fixture.record_files(project,fixture.MODEL)
print(pid)
`,
      join(dir, 'projects'),
    ],
    { cwd: resolve('..'), encoding: 'utf8', env },
  );
  return stdout.trim().split('\n').at(-1)!;
}
const active = async (id: string) =>
  api('/projects/' + id + '/models/' + model + '/active', { reason: '검사 준비' }, 'PUT');
const runs = async (id: string) =>
  (
    await api<{ items: { id: string; total: number; state: string }[] }>(
      '/projects/' + id + '/inspections',
    )
  ).items;
const rootOf = (id: string) => '/p/' + id + '/operate/inspect';

test('N6 재평가 응답을 잃고 다시 눌러도 같은 평가가 두 번 기록되지 않는다', async ({ page }) => {
  const id = await seeded();
  const list = () => api<{ id: string }[]>('/projects/' + id + '/models/' + model + '/evaluations');
  await page.goto('/p/' + id + '/result');
  await page.getByText('운영 모델과 평가 기록 보기', { exact: true }).click();
  const go = page
    .locator('.record-actions')
    .getByRole('button', { name: '현재 기준으로 다시 평가', exact: true });
  const keys: (string | undefined)[] = [];
  page.on('request', (request) => {
    if (/\/evaluations($|\?)/.test(request.url()) && request.method() === 'POST')
      keys.push(request.headers()['idempotency-key']);
  });
  const lost = await lose(page, /evaluations($|\?)/);
  await go.click();
  await lost(201);
  await expect.poll(list).toHaveLength(1);
  await expect.poll(() => keys.length).toBe(2);
  expect(keys[0]).toBeTruthy();
  expect(keys[1]).toBe(keys[0]);
  await expect(go).toBeEnabled({ timeout: 15000 });
  const saved = await list();
  expect(saved).toHaveLength(1);
});
async function drop(p: Page, target: string, n: number) {
  await p.locator(target).evaluate(
    (el, files) => {
      const dt = new DataTransfer();
      files.forEach((b, i) =>
        dt.items.add(
          new File([Uint8Array.from(atob(b), (c) => c.charCodeAt(0))], i + '.png', {
            type: 'image/png',
            lastModified: 1234,
          }),
        ),
      );
      // 다른 창에서 첫 사진을 넣으면 빈 칸이 사진 목록으로 바뀐다. 놓는 순간의 칸에 보낸다.
      const current = el.isConnected ? el : document.getElementById(el.id);
      if (!current) throw new Error('사진을 놓을 칸이 없습니다.');
      current.dispatchEvent(
        new DragEvent('drop', { dataTransfer: dt, bubbles: true, cancelable: true }),
      );
    },
    Array.from({ length: n }, (_, i) => partImage(701 + i, false).toString('base64')),
  );
}

for (const kind of ['folder', 'upload']) {
  test(
    kind === 'folder'
      ? 'N7 폴더 검사 접수 응답을 잃어도 중복 검사하지 않는다'
      : 'N8 사진을 끌어넣은 검사에서 접수 응답을 잃어도 중복 검사하지 않는다',
    async ({ page }) => {
      const id = await seeded();
      await active(id);
      const folder = '끊긴 응답 ' + Date.now();
      let registry = '';
      try {
        if (kind === 'folder') {
          const input = mkdtempSync(join(process.env.MV_E2E_INSPECT_IN!, '..', 'one-'));
          writeFileSync(join(input, 'a.png'), partImage(124, false));
          registry = (
            await api<{ id: string }>('/server/inspection-folders', { name: folder, input })
          ).id;
        }
        await page.goto(rootOf(id));
        if (kind === 'upload') await drop(page, '#inspection-drop', 2);
        else {
          await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
          await page.getByLabel('서버에 등록된 입력 폴더').selectOption(folder);
        }
        const go = button(page, '검사 시작');
        let uploads = 0;
        let lookups = 0;
        page.on('request', (request) => {
          if (request.url().endsWith('/inspections/upload')) uploads++;
          if (request.url().includes('/inspections?idempotencyKey=')) lookups++;
        });
        const lost = await lose(page, new RegExp('inspections/' + kind + '$'));
        await go.click();
        await lost(202);
        await expect.poll(() => runs(id)).toHaveLength(1);
        if ((await go.isVisible()) && (await go.isEnabled())) {
          await go.click();
          await sleep(1600);
        }
        await expect(page).toHaveURL(new RegExp('/inspect/' + (await runs(id))[0]!.id));
        await expect.poll(async () => (await runs(id))[0]?.total).toBe(kind === 'folder' ? 1 : 2);
        const records = await runs(id);
        expect(records[0]?.total).toBe(kind === 'folder' ? 1 : 2);
        expect(records).toHaveLength(1);
        if (kind === 'upload') expect([uploads, lookups]).toEqual([1, 1]);
      } finally {
        if (registry) await api('/server/inspection-folders/' + registry, undefined, 'DELETE');
      }
    },
  );
}

test('N9 프로젝트 생성 응답을 기다리며 고친 이름을 조용히 버리지 않는다', async ({ page }) => {
  await page.goto('/');
  await chooseTask(page, '양품/불량 분류');
  const name = page.getByLabel('프로젝트 이름');
  const first = '첫 입력 ' + Date.now(),
    next = first + ' 수정';
  await name.fill(first);
  let id = '';
  await page.route('**/api/v2/projects', async (route) => {
    if (route.request().method() !== 'POST') return route.continue();
    const response = await route.fetch();
    if (response.status() === 201) id = (await response.json()).id;
    await sleep(10000);
    await route.fulfill({ response });
  });
  await page.locator('#main').getByRole('button', { name: '프로젝트 만들기', exact: true }).click();
  await expect.poll(() => id).not.toBe('');
  const editable = await name.isEditable();
  if (editable) {
    await name.fill(next);
    await expect(name).toHaveValue(next);
  }
  await sleep(10600);
  const row = await api<{ name: string }>('/projects/' + id);
  const kept = (await name.isVisible()) && (await name.inputValue()) === next;
  const warned = await page
    .getByRole('alert')
    .filter({ hasText: /이름|변경/ })
    .count();
  expect(!editable || kept || row.name === next || warned > 0).toBe(true);
});

test('N10 감시를 이미 시작한 폴더에 시작 실패를 알리지 않는다', async ({ page }) => {
  const id = await seeded();
  await active(id);
  const input = mkdtempSync(join(process.env.MV_E2E_INSPECT_IN!, '..', 'watch-'));
  const folder = '감시 확인 ' + Date.now();
  const registry = await api<{ id: string }>('/server/inspection-folders', { name: folder, input });
  let message: string;
  try {
    await page.goto(rootOf(id) + '/watch');
    await page.getByLabel('서버에 등록된 입력 폴더').selectOption(folder);
    const lost = await lose(page, /inspections\/watch$/);
    await button(page, '실시간 검사 시작').click();
    await lost(202);
    await expect.poll(async () => (await runs(id)).map((r) => r.state)).toEqual(['running']);
    await expect(page).toHaveURL(new RegExp('/inspect/' + (await runs(id))[0]!.id));
    message = (await page.getByRole('alert').allTextContents()).join(' ');
  } finally {
    for (const run of await runs(id))
      await call('/projects/' + id + '/inspections/' + run.id + '/cancel', {
        method: 'POST',
        json: {},
      });
    await expect
      .poll(async () =>
        (await runs(id)).every(
          (r) => !['accepted', 'running', 'stopping', 'paused'].includes(r.state),
        ),
      )
      .toBeTruthy();
    await api('/server/inspection-folders/' + registry.id, undefined, 'DELETE');
  }
  expect(message).not.toContain('실시간 검사를 시작하지 못했습니다');
});

test('N11 마감 저장이 끊겨 같은 사진을 다시 열면 사유가 남는다', async ({ page }) => {
  const id = await seeded();
  await active(id);
  const root = '/projects/' + id;
  const form = new FormData();
  for (let k = 0; k < 2; k++)
    form.append('files', new Blob([new Uint8Array([137, 80, 78, 71])]), 'part-' + k + '.png');
  const result = await call<{ id: string }>(root + '/models/' + model + '/inspections/upload', {
    method: 'POST',
    body: form,
  });
  expect(result.status).toBe(202);
  const run = result.body.id;
  const path = root + '/inspections/' + run;
  await expect
    .poll(async () => (await api<{ state: string }>(path)).state)
    .toMatch(/^(completed|needs_review|failed)$/);
  await page.goto(rootOf(id) + '/' + run);
  await button(page, '확인 시작').first().click();
  const reason = page.getByLabel('처리 불가 사유');
  const note = '촬영 중 빛이 꺼져 다시 촬영합니다.';
  const heading = page.locator('.review h2 .mono');
  await expect(heading).toHaveText('No. 1');
  await reason.fill(note);
  let interrupted = false;
  await page.route(
    '**/decision',
    (r) => {
      interrupted = true;
      return r.abort('connectionreset');
    },
    { times: 1 },
  );
  await button(page, '불합격으로 마감').click();
  await expect.poll(() => interrupted).toBe(true);
  await sleep(800);
  const reopen = page.locator('.unsaved-decisions button').first();
  if ((await heading.innerText()).trim() !== 'No. 1') await reopen.click();
  await expect(heading).toHaveText('No. 1');
  await expect(reason).toBeVisible();
  const { items } = await api<{ items: { id: number; decision: string | null }[] }>(
    path + '/photos',
  );
  expect(items.find((r) => r.id === 1)?.decision).toBeNull();
  const text = await reason.inputValue();
  expect(text).toBe(note);
});

test('판정의 답을 잃으면 한 번 물어 저장된 판정은 저장된 것으로, 저장되지 않은 판정만 실패로 보인다', async ({
  page,
}) => {
  const id = await seeded();
  await active(id);
  const root = '/projects/' + id;
  const form = new FormData();
  for (let k = 0; k < 3; k++)
    form.append('files', new Blob([new Uint8Array([137, 80, 78, 71])]), 'part-' + k + '.png');
  const result = await call<{ id: string }>(root + '/models/' + model + '/inspections/upload', {
    method: 'POST',
    body: form,
  });
  expect(result.status).toBe(202);
  const path = root + '/inspections/' + result.body.id;
  await expect
    .poll(async () => (await api<{ state: string }>(path)).state)
    .toMatch(/^(completed|needs_review|failed)$/);
  await page.goto(rootOf(id) + '/' + result.body.id);
  await button(page, '확인 시작').first().click();
  const heading = page.locator('.review h2 .mono');
  const unsaved = page.locator('.unsaved-decisions:not(:empty)');
  const close = async (photo: string) => {
    await expect(heading).toHaveText(photo);
    await page.getByLabel('처리 불가 사유').fill('다시 촬영합니다.');
    await button(page, '불합격으로 마감').click();
  };
  const decisionOf = async (photo: number) =>
    (await api<{ items: { id: number; decision: string | null }[] }>(path + '/photos')).items.find(
      (r) => r.id === photo,
    )?.decision;
  // 첫 판정은 서버에 저장되지만 답은 붙들렸다가 끊긴다. 둘째 판정은 서버에 닿지 않는다.
  let release!: () => void;
  const held = new Promise<void>((resolve) => {
    release = resolve;
  });
  let sent = 0;
  await page.route('**/decision', async (route) => {
    sent += 1;
    if (sent === 1) {
      expect((await route.fetch()).status()).toBe(200);
      await held;
    }
    await route.abort('connectionreset');
  });
  const asks = (photo: number) => (r: { url(): string; request(): { method(): string } }) => {
    const url = new URL(r.url());
    return url.pathname.endsWith('/photos') && url.searchParams.get('after') === String(photo - 1);
  };
  await close('No. 1');
  await expect.poll(() => decisionOf(1)).toBe('NG');
  await expect(unsaved).toHaveCount(0);
  const answered = page.waitForResponse(asks(1));
  release();
  await answered;
  await expect(page.locator('.review-last')).toContainText('서버에 기록했습니다');
  await sleep(800);
  await expect(unsaved).toHaveCount(0);
  await expect(page.getByText('서버에 연결하지 못했습니다')).toHaveCount(0);
  expect(sent).toBe(1);

  await close('No. 2');
  await expect(unsaved).toContainText('No. 2');
  await expect(unsaved).not.toContainText('No. 1');
  expect(await decisionOf(2)).toBeNull();
  await sleep(800);
  expect(sent).toBe(2);
});

test('첫 묶음이 절반만 전송된 뒤 다시 보내면 300장이 한 번씩 들어간다', async ({ page }) => {
  const id = await project();
  await page.goto('/p/' + id + '/data');
  let cut = false;
  await page.route(
    /\/imports\?/,
    async (route) => {
      const req = route.request();
      const data = req.postDataBuffer()!;
      const headers = req.headers();
      const url = new URL(req.url());
      const target = new URL(url.pathname + url.search, backend());
      // 처음부터 길이를 알린 뒤 브라우저의 실제 multipart 본문 중 절반만 보낸다.
      await new Promise<void>((resolve, reject) => {
        const send = httpRequest(target, {
          method: 'POST',
          headers: {
            'Content-Type': headers['content-type']!,
            'Content-Length': data.length,
            'Idempotency-Key': headers['idempotency-key']!,
            'X-Vision-Token': token(),
          },
        });
        send.on('error', (e) => {
          if (!cut) reject(e);
        });
        send.write(data.subarray(0, Math.floor(data.length / 2)), () =>
          setTimeout(() => {
            cut = true;
            send.destroy();
            resolve();
          }, 120),
        );
      });
      await route.abort('connectionreset');
    },
    { times: 1 },
  );
  await drop(page, '#dropzone', 300);
  await expect(page.getByText(/사진 300장을 가져왔습니다|전송 실패/).first()).toBeVisible({
    timeout: 50000,
  });
  expect(cut).toBe(true);
  const retry = page.getByRole('button', { name: /다시 보내기/ }).first();
  if (await retry.isVisible()) await retry.click();
  const saved = async () => {
    const data = await api<{ counts: { total: number }; duplicateCount: number }>(
      '/projects/' + id + '/photos?limit=1',
    );
    return [data.counts.total, data.duplicateCount];
  };
  await expect.poll(saved, { timeout: 60000 }).toEqual([300, 0]);
});

test('N13 박스 저장 응답이 끊긴 뒤 이어 그린 박스를 잃지 않는다', async ({ page }) => {
  const id = await canvas(page, 'detection');
  const lost = await lose(page, /\/annotation$/);
  await stroke(page, false, 0.25);
  await lost(200);
  const boxes = page.locator('.stage button.box');
  await expect(boxes).toHaveCount(1);
  await stroke(page, false, 0.6);
  await expect(boxes).toHaveCount(2);
  await expect.poll(async () => (await photosOf(id))[0]?.boxes?.length).toBe(2);
  await expect(boxes).toHaveCount(2);
});
test('N14 마스크 저장 응답이 끊긴 뒤 이어 칠한 다른 종류의 획을 잃지 않는다', async ({ page }) => {
  const id = await project('segmentation');
  for (const name of ['흠', '찍힘']) await api('/projects/' + id + '/labels', { name });
  await upload(id, [{ name: 'x.png', buffer: blobPhoto(31).buffer }]);
  await page.goto('/p/' + id + '/data');
  const lost = await lose(page, /\/mask$/);
  await page.getByRole('button', { name: /^흠 \(\d번 키\)$/ }).click();
  await stroke(page, true, 0.25);
  await button(page, '저장').click();
  await lost(200);
  expect((await photosOf(id))[0]?.maskClasses).toEqual(['흠']);
  const kind = page.getByRole('button', { name: /^찍힘 \(\d번 키\)$/ });
  await kind.click();
  await stroke(page, true, 0.64);
  await expect(page.getByText(/저장 전 [12]획/)).toBeVisible();
  await button(page, '저장').click();
  await expect.poll(async () => (await photosOf(id))[0]?.maskClasses).toEqual(['흠', '찍힘']);
});

test('두 창에서 같은 학습을 중지해도 해당 작업 하나만 멈춘다', async ({ page }) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '두 창 중지 ' + Date.now(),
    task: 'classification',
    variant: 'goodbad',
    normalLabel: '양품',
  });
  const root = '/projects/' + id;
  await upload(
    id,
    Array.from({ length: 18 }, (_, i) => ({
      name: i + '.png',
      path: (i < 9 ? '양품' : '흠') + '/' + i + '.png',
      buffer: partImage(i + 144, i >= 9),
    })),
  );
  await page.goto('/p/' + id + '/train');
  await pickStrength(page, '빠르게');
  await confirmScratchStart(page);
  const launched = page.waitForResponse(
    (r) => r.url().endsWith('/training') && r.request().method() === 'POST',
  );
  await button(page, '학습 시작').click();
  const job = (await (await launched).json()).id;
  const path = root + '/jobs/' + job;
  let release!: () => void;
  const held = new Promise<void>((r) => (release = r));
  let sent = 0;
  try {
    const other = await page.context().newPage();
    await other.goto('/p/' + id + '/train');
    for (const view of [page, other]) {
      await view.route('**/cancel', async (route) => {
        sent++;
        await held;
        await route.continue();
      });
      await button(view, '학습 중지').click({ timeout: 5000 });
      await button(view, '중지').click({ timeout: 3000 });
    }
    await expect.poll(() => sent, { timeout: 4000 }).toBe(2);
    release();
    await expect
      .poll(async () => (await api<{ state: string }>(path)).state, { timeout: 18000 })
      .toBe('stopped');
    for (const view of [page, other]) {
      await expect(view.locator('h1')).toContainText('학습을 중지했습니다', { timeout: 5000 });
    }
  } finally {
    release();
    if ((await api<{ state: string }>(path)).state !== 'stopped')
      await call(path + '/cancel', { method: 'POST', json: {} });
  }
});

test('N15 첫 묶음을 받은 뒤 서버와 연결이 끊겨도 남은 사진을 다시 보낼 수 있다', async ({
  page,
}) => {
  const id = await project();
  const root = '/projects/' + id;
  const read = () =>
    api<{ counts: { total: number }; duplicateCount: number }>(root + '/photos?limit=1');
  await page.goto('/p/' + id + '/data');
  let offline = false,
    accepted = 0;
  await page.route(new RegExp('/api/v2/projects/' + id + '(?:[/?]|$)'), async (route) => {
    if (offline)
      return route.fulfill({
        status: 503,
        contentType: 'text/html',
        body: '<html>Service unavailable</html>',
      });
    if (accepted || !route.request().url().includes('/imports?')) return route.continue();
    const response = await route.fetch();
    accepted = response.status();
    offline = true;
    await route.abort('connectionreset');
  });
  await drop(page, '#dropzone', 300);
  await expect.poll(() => accepted).toBe(202);
  await expect.poll(async () => (await read()).counts.total).toBe(25);
  await sleep(6500);
  offline = false;
  const reload = button(page, '다시 시도').first();
  if (await reload.isVisible()) await reload.click();
  await expect(page.locator('#dropzone')).toBeVisible();
  await sleep(1500);
  const resume = page.getByRole('button', { name: /다시 보내기/ }).first();
  await expect(resume).toBeVisible();
  await expect(page.getByText('저장 여부를 확인할 파일 300개')).toBeVisible();
  await expect(page.getByText('0장 추가 완료 · 300장 전송 실패')).toHaveCount(0);
  await drop(page, '#dropzone', 300);
  await expect(page.getByText(/같은 사진을 다시 선택하셨습니다/).first()).toBeVisible();
  await expect
    .poll(async () => (await read()).counts.total, { timeout: 60000 })
    .toBeGreaterThanOrEqual(300);
  await sleep(1200);
  const stored = await read();
  expect([stored.counts.total, stored.duplicateCount]).toEqual([300, 0]);
});

test('N16 다른 창에서 300장을 더 가져온 뒤 돌아오면 두 창의 사진 수가 맞는다', async ({ page }) => {
  const id = await project();
  const other = await page.context().newPage();
  for (const view of [page, other]) await view.goto('/p/' + id + '/data');
  for (const view of [page, other]) {
    await drop(view, '#dropzone', 300);
    await expect(view.getByText(/사진 300장을 가져왔습니다/).first()).toBeVisible({
      timeout: 60000,
    });
  }
  const data = await api<{ counts: { total: number }; duplicateCount: number }>(
    '/projects/' + id + '/photos?limit=1',
  );
  expect(data.counts.total).toBe(600);
  expect(data.duplicateCount).toBe(300);
  // 장수는 사진 위의 한 줄이 늘 말한다. 찾기의 목록은 '도구'를 펼쳤을 때만 있다.
  await expect(other.locator('#main .summary')).toContainText('이름표 없음 600');
  await page.bringToFront();
  await expect(page.locator('#main .summary')).toContainText('이름표 없음 600', { timeout: 12000 });
});

test('사진이 그대로인 탭에 돌아오면 판 번호만 한 번 확인한다', async ({ page }) => {
  const id = await project();
  await page.goto('/p/' + id + '/data');
  await expect(page.locator('#dropzone')).toBeVisible();
  await page.waitForLoadState('networkidle');
  const requests: string[] = [];
  page.on('request', (request) => {
    if (request.url().includes('/projects/' + id + '/photos'))
      requests.push(request.headers().prefer ?? 'full');
  });
  const check = page.waitForResponse(
    (r) => r.url().endsWith('/photos/counts') && r.status() === 204,
    { timeout: 10000 },
  );
  await page.evaluate(() => {
    window.dispatchEvent(new Event('blur'));
    window.dispatchEvent(new Event('focus'));
    document.dispatchEvent(new Event('visibilitychange'));
  });
  await check;
  await sleep(500);
  expect(requests).toEqual(['return=minimal']);
});

for (const mask of [false, true]) {
  test(`저장 응답과 첫 재조회가 모두 끊긴 뒤에도 이어 그린 ${mask ? '획을' : '박스를'} 저장한다`, async ({
    page,
  }) => {
    const id = await canvas(page, mask ? 'segmentation' : 'detection');
    const lost = await lose(page, mask ? /\/mask$/ : /\/annotation$/);
    await stroke(page, mask, 0.25);
    await page.route('**/photos/counts', (r) => r.abort('connectionreset'), { times: 1 });
    if (mask) await button(page, '저장').click();
    await lost(200);
    if (mask)
      await expect(
        page.locator('.save-line').getByText('마스크 저장 여부를 확인하지 못했습니다'),
      ).toBeVisible();
    else await expect(button(page, '다시 저장')).toBeVisible();
    await stroke(page, mask, 0.65);
    if (mask) await button(page, '저장').click();
    await expect.poll(async () => (await photosOf(id))[0]?.revision).toBe(2);
    if (!mask) expect((await photosOf(id))[0]?.boxes).toHaveLength(2);
    await expect(page.locator('.save-line[role=alert]')).toHaveCount(0);
  });
}

test('SV20 같은 불합격의 다른 마감 사유를 다시 확인하며 판정을 덧쓰지 않는다', async ({ page }) => {
  const id = await seeded();
  await active(id);
  const root = '/projects/' + id;
  const form = new FormData();
  for (let k = 0; k < 2; k++)
    form.append('files', new Blob([new Uint8Array([137, 80, 78, 71])]), 'part-' + k + '.png');
  const result = await call<{ id: string }>(root + '/models/' + model + '/inspections/upload', {
    method: 'POST',
    body: form,
  });
  expect(result.status).toBe(202);
  const path = root + '/inspections/' + result.body.id;
  await expect
    .poll(async () => (await api<{ state: string }>(path)).state)
    .toMatch(/^(completed|needs_review|failed)$/);
  await page.goto(rootOf(id) + '/' + result.body.id);
  await button(page, '확인 시작').first().click();
  await expect(page.locator('.review h2 .mono')).toHaveText('No. 1');
  await page.getByLabel('처리 불가 사유').fill('파일을 다시 받습니다.');
  let sent = 0;
  await page.route('**/decision', async (route) => {
    if (++sent === 1) {
      const other = await call(path + '/photos/1/decision', {
        method: 'POST',
        json: { ...route.request().postDataJSON(), closureReason: '다시 촬영합니다.' },
      });
      expect(other.status).toBe(200);
    }
    await route.abort('connectionreset');
  });
  await button(page, '불합격으로 마감').click();
  const notice = page.locator('.unsaved-decisions[role="status"]:not(:empty)').first();
  await expect(notice).toContainText('저장되지 않은 판정이 1장');
  await expect(page.locator('.review-last')).not.toContainText('서버에 기록했습니다');
  await notice.getByRole('button', { name: /다시 확인/ }).click();
  await expect(page.locator('.review')).toContainText('처리 불가 사유 · 다시 촬영합니다.');
  await expect(notice).toHaveCount(0);
  expect(sent).toBe(1);
});
