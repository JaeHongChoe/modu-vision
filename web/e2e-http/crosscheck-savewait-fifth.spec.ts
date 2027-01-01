import { execFile } from 'node:child_process';
import { mkdtempSync, writeFileSync } from 'node:fs';
import { join, resolve } from 'node:path';
import { promisify } from 'node:util';
import { expect, test, type Page } from '@playwright/test';
import { partImage } from './images';
import { blobPhoto, photosOf } from './label-photos';
import { api } from './site-helpers';

// 저장 대기 다섯 번째 읽기. 예상 실패의 이유는 test.fail에 적는다.
type Shot = { name: string; mimeType: string; buffer: Buffer };
const files: Shot[] = Array.from({ length: 26 }, (_, i) => ({
  name: `p${i}.png`,
  mimeType: 'image/png',
  buffer: blobPhoto(i + 1).buffer,
}));
async function choose(page: Page) {
  const chooser = page.waitForEvent('filechooser');
  await page
    .getByRole('button', { name: /^사진 (선택|더 넣기)$/ })
    .first()
    .click();
  await (await chooser).setFiles(files);
}

/** 26장 중 25장이 저장되고 답을 잃었다. 취소한 뒤 같은 26장을 다시 골라 접수 내역을 읽은 데까지 간다. */
async function partlyStored(page: Page, slow: boolean) {
  const { id } = await api<{ id: string }>('/projects', { task: 'detection', name: '남은 한 장' });
  await page.addInitScript((late) => {
    Object.defineProperty(File.prototype, 'lastModified', { get: () => 1_700_000_000_000 });
    if (late) File.prototype.arrayBuffer = () => new Promise<ArrayBuffer>(() => undefined);
  }, slow);
  await page.goto(`/p/${id}/data`);
  let release!: () => void;
  const held = new Promise<void>((done) => {
    release = done;
  });
  let asked = 0;
  await page.route(/\/jobs\/[^/?]+$/, async (route) => {
    if (++asked > 2) return route.continue();
    await held;
    return route.abort('connectionreset');
  });
  try {
    await choose(page);
    await expect.poll(() => asked).toBe(1);
    await expect.poll(async () => (await photosOf(id)).length).toBe(25);
    await page.getByRole('button', { name: '업로드 취소' }).click();
    release();
    await expect(page.getByRole('button', { name: '사진 목록 다시 읽기' })).toBeVisible();
    await choose(page);
  } finally {
    release();
  }
  return id;
}

for (const how of ['닫기', '다른 화면'] as const)
  test(`SV32 저장된 25장을 확인한 안내에서 ${how}(으)로 나간 뒤 같은 26장을 고르면 묻지 않고 두 번 넣지 않는다`, async ({
    page,
  }) => {
    const id = await partlyStored(page, how === '닫기');
    const panel = page.locator('.upload.warn');
    const resume = panel.getByRole('button', { name: /이어서 보내기/ });
    if (how === '닫기') {
      await expect(panel).toContainText('비교를 계속하고 있습니다', { timeout: 15_000 });
      await expect(resume).toBeEnabled();
      await panel.getByRole('button', { name: '닫기', exact: true }).click();
      await expect(panel).toHaveCount(0);
    } else {
      await expect(panel.getByRole('button', { name: /1장 보내기/ })).toBeEnabled();
      await expect(resume).toBeEnabled();
      await page.locator('a[href="/"]').first().click();
      await expect(page).toHaveURL(/\/$/);
      await expect(page.getByRole('region', { name: '사진 업로드' })).toHaveCount(0);
      await page.goBack();
      await expect(page).toHaveURL(new RegExp(`/p/${id}/data`));
    }
    expect(await photosOf(id)).toHaveLength(25);
    await choose(page);
    // 앞선 전송을 다시 제시하거나, 새 전송이 끝난다.
    const outcome = async () =>
      (await resume.isVisible()) ? '물음' : (await photosOf(id)).length > 26 ? '중복' : '';
    await expect.poll(outcome, { timeout: 30_000 }).not.toBe('');
    const seen = await outcome();
    test.fail(true, '확인한 묶음을 잊어 저장된 25장까지 안내 없이 새 번호로 보낸다');
    expect(seen).toBe('물음');
  });

test('SV35 비교가 늦어진 안내가 떠도 1366x768에서 아래 줄이 창 밖으로 밀리지 않는다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await partlyStored(page, true);
  await expect(page.locator('.upload.warn')).toContainText('비교를 계속하고 있습니다', {
    timeout: 15_000,
  });
  const next = page.locator('.footbar').getByRole('button', { name: '다음: 학습' });
  await expect(next).toHaveCount(1);
  const box = (await next.boundingBox())!;
  test.fail(true, '안내가 네 줄로 늘어 아래 줄의 단추가 창 아래로 잘린다');
  expect(box.y + box.height).toBeLessThanOrEqual(768);
});

const model = 'job_browser_saved_evaluation';
/** crosscheck-badnet의 준비와 같다: 실제로 실행되는 작은 ONNX 모델이 있는 합성 프로젝트 */
async function seeded() {
  const dir = process.env.MV_E2E_TMP!;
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
    {
      cwd: resolve('..'),
      encoding: 'utf8',
      env: {
        ...process.env,
        VISION_AI_STUDIO_USER_DATA_DIR: join(dir, 'seed-data'),
        MODU_FLOW_TEMPLATE_DIR: join(dir, 'seed-flow'),
        MODU_SPLIT_MANIFEST_DIR: join(dir, 'seed-splits'),
        MODU_THUMBNAIL_CACHE_DIR: join(dir, 'seed-thumb'),
        MODU_INSPECTION_ROOTS: resolve(process.env.MV_E2E_INSPECT_IN!, '../..'),
        VISION_RESOURCE_LEASE_DB: undefined,
      },
    },
  );
  return stdout.trim().split('\n').at(-1)!;
}
const activate = (id: string) =>
  api(`/projects/${id}/models/${model}/active`, { reason: '검사 준비' }, 'PUT');

/** 첫 요청은 서버에 닿기 전에 끊기고 그 사이 기준이 바뀐다. 그 뒤는 실제 서버가 답한다. */
async function refusedLater(page: Page, path: RegExp, change: () => Promise<unknown>) {
  const sent: { key: string; url: string; status?: number; code?: string }[] = [];
  await page.route(path, async (route) => {
    if (route.request().method() !== 'POST') return route.continue();
    const row: (typeof sent)[number] = {
      key: route.request().headers()['idempotency-key']!,
      url: route.request().url(),
    };
    sent.push(row);
    if (sent.length === 1) {
      await change();
      return route.abort('connectionreset');
    }
    const response = await route.fetch();
    row.status = response.status();
    if (!response.ok()) row.code = ((await response.json()) as { code?: string }).code;
    return route.fulfill({ response });
  });
  return sent;
}

for (const wording of [false, true])
  test(
    wording
      ? 'SV34 기준을 다시 읽은 뒤에는 같은 요청 번호로 확인한다고 하지 않는다'
      : 'SV28 폴더 검사 시작의 답을 잃고 실제 서버가 기준 변경으로 거절하면, 바뀐 기준을 읽고 다음 누름에 한 번 시작한다',
    async ({ page }) => {
      const id = await seeded();
      const input = mkdtempSync(join(process.env.MV_E2E_INSPECT_IN!, '..', 'fifth-'));
      writeFileSync(join(input, 'a.png'), partImage(124, false));
      const folder = '바뀐 기준 ' + Date.now();
      const registry = await api<{ id: string }>('/server/inspection-folders', {
        name: folder,
        input,
      });
      const runs = async () =>
        (
          await api<{ items: { id: string; trial: boolean; state: string }[] }>(
            `/projects/${id}/inspections`,
          )
        ).items;
      try {
        await page.goto(`/p/${id}/operate/inspect`);
        await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
        await page.getByLabel('서버에 등록된 입력 폴더').selectOption(folder);
        const sent = await refusedLater(page, /inspections\/folder$/, () => activate(id));
        const go = page.getByRole('button', { name: '검사 시작', exact: true });
        await go.click();
        const told = page.getByRole('alert').filter({ hasText: '다시 보낸 요청은 거절되었습니다' });
        await expect(told).toBeVisible();
        expect(sent[1]).toMatchObject({
          key: sent[0]!.key,
          status: 409,
          code: 'inspection_policy_changed',
        });
        expect(await runs()).toHaveLength(0);
        const text = await told.innerText();
        await expect(go).toBeEnabled();
        await go.click();
        await expect.poll(async () => (await runs()).length).toBe(1);
        await expect(page).toHaveURL(new RegExp('/inspect/' + (await runs())[0]!.id));
        expect((await runs())[0]!.trial).toBe(false);
        expect(sent).toHaveLength(3);
        if (!wording) return;
        const same = sent[2]!.key === sent[0]!.key;
        test.fail(true, '같은 요청 번호로 확인한다고 하고 새 번호로 새 검사를 시작한다');
        expect(text.includes('같은 요청 번호로 확인합니다')).toBe(same);
      } finally {
        // 검사가 쓰는 동안에는 서버가 폴더 등록을 지우지 않는다.
        await expect
          .poll(
            async () =>
              (await runs()).some((r) => ['accepted', 'running', 'stopping'].includes(r.state)),
            { timeout: 60_000 },
          )
          .toBe(false);
        await api('/server/inspection-folders/' + registry.id, undefined, 'DELETE');
      }
    },
  );

for (const lost of [false, true])
  test(
    lost
      ? 'SV33 다시 평가의 답을 잃고 실제 서버가 검사 영역 변경으로 거절해도 최신 영역을 다시 읽는다'
      : '다시 평가가 검사 영역 변경으로 바로 거절되면 최신 영역을 다시 읽는다',
    async ({ page }) => {
      const id = await seeded();
      await activate(id);
      const region = (expectedRevision: number, size: number) =>
        api(
          `/projects/${id}/inspection-region`,
          {
            expectedRevision,
            exclude: [
              {
                kind: 'rect',
                points: [
                  [0, 0],
                  [size, size],
                ],
                handling: 'review',
              },
            ],
          },
          'PUT',
        );
      await region(0, 0.1);
      await page.goto(`/p/${id}/settings/region`);
      const go = page.getByRole('button', { name: '운영 모델 다시 평가' });
      await expect(go).toBeEnabled();
      let sent: { key: string; url: string; status?: number; code?: string }[];
      if (lost) sent = await refusedLater(page, /\/evaluations\?/, () => region(1, 0.2));
      else {
        await region(1, 0.2);
        sent = await refusedLater(page, /\/no-such-path$/, async () => undefined);
      }
      let refused = 0;
      let reread = 0;
      page.on('response', (r) => {
        if (r.request().method() === 'POST' && r.url().includes('/evaluations?') && !r.ok())
          refused = r.status();
        if (refused && r.request().method() === 'GET' && r.url().endsWith('/inspection-region'))
          reread++;
      });
      await go.click();
      await expect.poll(() => refused, { timeout: 30_000 }).toBe(409);
      if (lost) expect(sent[1]).toMatchObject({ key: sent[0]!.key, code: 'region_changed' });
      await expect(go).toBeEnabled();
      await page.waitForTimeout(3000);
      if (lost) test.fail(true, '최신 영역을 읽지 않아 다시 눌러도 옛 판으로 같은 거절을 받는다');
      expect(reread).toBeGreaterThan(0);
      const next = page.waitForRequest(
        (r) => r.method() === 'POST' && r.url().includes('/evaluations?'),
      );
      await go.click();
      expect((await next).url()).toContain('expectedRegionRevision=2');
    },
  );
