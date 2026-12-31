import { mkdirSync, mkdtempSync, renameSync, rmdirSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test, type Locator, type Page } from '@playwright/test';
import type { InspectionRun } from '../src/api/inspection';
import type { ModelList } from '../src/api/training';
import { partImage } from './images';
import { api, fixture, releaseFolder, trainFast, until, upload } from './site-helpers';

/** 화면이 적는 수와 상태가 같은 화면의 표, 서버의 답과 맞는가 (docs/rebuild/page-numbers-2026-12-30.md) */
const MODEL = 'job_browser_saved_evaluation';
const seeded = async (kind: string) =>
  (JSON.parse(await fixture('page_numbers_fixture', kind)) as { id: string }).id;

async function capture(page: Page, name: string, target: Locator) {
  const dir = process.env.MV_CAPTURE_DIR;
  if (!dir) return;
  mkdirSync(dir, { recursive: true });
  for (const [width, height] of [
    [1366, 768],
    [1920, 1080],
  ] as const) {
    await page.setViewportSize({ width, height });
    await target.evaluate((node) => node.scrollIntoView({ block: 'center' }));
    await page.screenshot({ path: join(dir, `${name}-${width}.png`), animations: 'disabled' });
  }
}

test('N1 세 모델의 비교 결론은 견준 두 모델의 수만 말하고 제외한 모델을 밝힌다', async ({
  page,
}) => {
  const id = await seeded('comparison');
  await page.goto(`/p/${id}/operate/model`);
  const boxes = page.getByRole('checkbox', { name: /비교에 넣기/ });
  await expect(boxes).toHaveCount(3);
  for (let i = 0; i < 3; i++) await boxes.nth(i).check();
  const answer = page.waitForResponse((r) => r.url().endsWith('/models/compare'));
  const compare = page.getByRole('button', { name: '선택한 모델 비교' });
  await expect(compare).toBeEnabled();
  await compare.click();
  // 시험 사진을 비교에 쓰기 전에 묻는 창은 기록에 따라 뜬다.
  const ask = page.getByRole('button', { name: '시험 사진을 사용해 비교' });
  const table = page.locator('.comparison-summary');
  await expect(ask.or(table).first()).toBeVisible();
  if (await ask.isVisible()) await ask.click();
  const { models } = (await (await answer).json()) as {
    models: { missed: number; falseRejects: number; review: number }[];
  };
  expect(models.map((m) => [m.missed, m.falseRejects, m.review]).sort()).toEqual([
    [0, 5, 0],
    [1, 0, 6],
    [1, 0, 6],
  ]);
  await expect(table.locator('tbody tr')).toHaveCount(3);
  await expect(table.locator('tbody tr').last()).toContainText('양품 5장을 모두 불량으로 봄');
  const said = page.getByTestId('compare-conclusion');
  await expect(said).not.toContainText('모든 모델이');
  await expect(said).toContainText('모델을 제외하고 나머지 2개를 비교했습니다.');
  await expect(said).toContainText('놓친 불량은 이 2개 모델이 모두 불량 5장 중 1장으로 같습니다.');
  // 6장은 모두 이 버전이 보류한 합격 후보다. 순서와 결론은 모델이 확신하지 못한 사진으로 말하고(R739), 표가 6장을 적는다.
  await expect(said).toContainText(
    '모델이 확신하지 못한 사진은 이 2개 모델이 모두 0장으로 같습니다.',
  );
  for (const at of [0, 1])
    await expect(
      table.locator('tbody tr').nth(at).getByText('재검 0 + 보류한 합격 후보 6', { exact: true }),
    ).toBeVisible();
  await capture(page, 'n1-comparison', said);
});

test('N9 모델 목록의 놓친 불량은 상태를 정한 평가의 불량 장수와 함께 있다', async ({ page }) => {
  const id = await seeded('anomaly');
  const { items } = await api<ModelList>(`/projects/${id}/models`);
  const item = items.find((m) => m.id === MODEL)!;
  expect(item.metrics.test).toMatchObject({ total: 10, missed: 1 });
  expect(item.modelUse).toMatchObject({
    code: 'not_usable',
    split: 'val',
    total: 10,
    missed: 1,
    defects: 2,
    good: 8,
  });
  await page.goto(`/p/${id}/operate/model`);
  const row = page.getByRole('table', { name: '완료한 모델' }).locator('tbody tr').first();
  await expect(row).toContainText('검증 사진 10장');
  await expect(row).toContainText('1 / 2장');
  await expect(row).toContainText('1 / 8장');
  await expect(row).not.toContainText('시험 사진 10장');
  await capture(page, 'n9-models', row);
});

test('N3 N4 변화 감지는 이전 모델만 판정한 기간과 지정 전의 집계를 기록이나 모델이 없다고 하지 않는다', async ({
  page,
}) => {
  const id = await seeded('designated');
  let behind = false;
  await page.route('**/drift?days=30', async (route) => {
    const response = await route.fetch();
    const report = await response.json();
    if (behind) report.activeModelId = null;
    else {
      report.days.forEach((d: { otherModels: number }) => (d.otherModels = 0));
      report.days.at(-3).otherModels = 1001;
    }
    await route.fulfill({ response, json: report });
  });
  await page.goto(`/p/${id}/operate/drift`);
  const facts = page.locator('.drift-facts');
  await expect(facts.locator('li').filter({ hasText: '이전 모델' })).toContainText('1,001장');
  await expect(facts.locator('.big')).toHaveText('현재 모델 0장 검사');
  await expect(page.locator('#main')).not.toContainText('검사한 기록이 없습니다');
  await capture(page, 'n3-previous', facts);

  behind = true;
  await page.reload();
  await expect(page.getByText('운영 모델이 바뀌어 상태를 다시 확인하고 있습니다.')).toBeVisible();
  await expect(page.locator('#main')).not.toContainText('운영 모델이 아직 없습니다');
  await capture(page, 'n4-behind', page.locator('#main'));
  await page.unrouteAll({ behavior: 'ignoreErrors' });
});

test('V9 V10 V11 변화 감지는 빠진 장수, 이전 모델의 집계, 읽지 못한 기록을 기록 없음이나 현재 모델의 수로 적지 않는다', async ({
  page,
}) => {
  const id = await seeded('designated');
  type Day = Record<string, unknown>;
  let change: (report: { activeModelId: string; days: Day[] }) => void;
  await page.route('**/drift?days=30', async (route) => {
    const response = await route.fetch();
    const report = await response.json();
    for (const day of report.days) Object.assign(day, { volume: 0, otherModels: 0 });
    change(report);
    await route.fulfill({ response, json: report });
  });
  const main = page.locator('#main');
  const open = async (how: typeof change) => {
    change = how;
    await page.goto('about:blank');
    await page.goto(`/p/${id}/operate/drift`);
  };
  await open(() => {});
  await expect(main).toContainText('최근 30일 동안 검사한 기록이 없습니다');

  await open((report) => report.days.forEach((day) => delete day.otherModels));
  await expect(main).toContainText('이전 모델이 판정한 사진 수는 아직 확인하지 못했습니다');
  await expect(main).not.toContainText('검사한 기록이 없습니다');

  await open((report) => (report.days.at(-9)!.unreadableRecords = 3));
  await expect(main).toContainText('판정 기록 중 3건을 읽지 못했습니다');
  await expect(main).not.toContainText('검사한 기록이 없습니다');

  await open((report) => {
    report.days.at(-9)!.unreadableRecords = 3;
    report.days.at(-1)!.volume = 4;
  });
  await expect(main).toContainText('4장 검사');
  await expect(main).toContainText('앞선 날의 판정 기록 3건을 읽지 못했습니다');

  await open((report) => {
    report.activeModelId = 'job_before';
    Object.assign(report.days.at(-1)!, { volume: 7, otherModels: 2 });
  });
  await expect(main).toContainText('운영 모델이 바뀌어 상태를 다시 확인하고 있습니다.');
  await expect(main).not.toContainText(/7장|현재 모델 \d/);
  await expect(main).not.toContainText('검사한 기록이 없습니다');
  await page.unrouteAll({ behavior: 'ignoreErrors' });
});

test('N2 멈춘 입력은 검사 목록이 실행 중으로 남아 있어도 받는 중이 아니다', async ({ page }) => {
  test.setTimeout(1_200_000);
  const name = '멈춘 입력';
  const { id } = await api<{ id: string }>('/projects', { name, task: 'classification' });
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
  const input = mkdtempSync(join(root, 'stopped-'));
  const { id: folder } = await api<{ id: string }>('/server/inspection-folders', { name, input });
  let run = '';
  try {
    const started = await api<{ id: string }>(`/projects/${id}/models/${model}/inspections/watch`, {
      folder: name,
    });
    run = `/projects/${id}/inspections/${started.id}`;
    const read = () => api<InspectionRun>(run);
    await until('실시간 검사', read, (r) => r.state === 'running');
    const panel = page.locator('.watch-panel .pill').first();
    await page.goto(`/p/${id}/operate/inspect/${started.id}`);
    await expect(panel).toHaveText('받는 중');

    // 서버가 실제로 보낸 '실행 중' 답을 잡아 두고, 그 사이에 입력을 멈춘다.
    const kept = new Map<string, { status: number; body: string }>();
    const lists = (url: URL) =>
      url.pathname.endsWith('/inspections') || url.pathname.endsWith('/' + started.id);
    let holding = true;
    for (const url of [`/projects/${id}/inspections?archive=available`, run])
      kept.set(url.split('?')[0]!, { status: 200, body: JSON.stringify(await api(url)) });
    await page.route(lists, async (route) => {
      const path = new URL(route.request().url()).pathname.replace('/api/v2', '');
      const old = holding && route.request().method() === 'GET' ? kept.get(path) : undefined;
      if (old) await route.fulfill({ ...old, contentType: 'application/json' });
      else await route.fallback();
    });
    renameSync(input, input + '-away');
    mkdirSync(input);
    await until(
      '멈춤',
      () => api<{ watches: { id: string; state: string }[] }>(`/projects/${id}/operations-status`),
      (s) => s.watches.some((w) => w.id === started.id && w.state === 'stopped'),
    );
    // `수신 확인 중`은 첫 조회 중에도 나온다. 운영 상태의 답을 받은 뒤의 말을 본다.
    const status = page.waitForResponse((r) => r.url().endsWith('/operations-status'));
    await page.reload();
    await (await status).finished();
    await page.evaluate(
      () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))),
    );
    await expect(panel).toHaveText('수신 확인 중');
    await expect(page.locator('#main')).not.toContainText('받는 중');
    await capture(page, 'n2-run', panel);
    await page.goto(`/p/${id}/operate/inspect`);
    await expect(page.getByText('수신 확인 중').first()).toBeVisible();
    await expect(page.locator('#main')).not.toContainText('받는 중');
    await capture(page, 'n2-list', page.getByText('수신 확인 중').first());
    await page.goto(`/p/${id}/operate`);
    const inputs = page.getByRole('region', { name: '입력', exact: true });
    await expect(inputs).toContainText('수신 확인 중');
    await expect(inputs).not.toContainText('받는 중');
    await capture(page, 'n2-overview', inputs);
    // 두 답이 같아지면 멈춤이라고 한다.
    holding = false;
    await expect(inputs).toContainText('멈춤');
    await expect(inputs).not.toContainText('수신 확인 중');
  } finally {
    await page.unrouteAll({ behavior: 'ignoreErrors' });
    try {
      rmdirSync(input);
      renameSync(input + '-away', input);
    } catch {
      /* 멈추기 전에 실패했다 */
    }
    // 멈춘 입력도 폴더를 쥐고 있다. 중지한 뒤에 등록을 지운다.
    if (run) await api(run + '/cancel', {});
    await releaseFolder(folder, run);
  }
});
