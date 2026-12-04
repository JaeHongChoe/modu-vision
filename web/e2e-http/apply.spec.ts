import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { expect, test, type Page } from '@playwright/test';
import type { InspectionRow, InspectionRun } from '../src/api/inspection';
import type { ModelResultsResponse, ModelsResponse } from '../src/api/generated';
import type { SegmentationResults } from '../src/api/segmentation';
import { listZip, readEntry } from '../src/domain/zip';
import { writeFolder, writeInspectionPhotos, writeSegmentationSet } from './images';
import { chooseTask } from '../e2e/home';

/** 판정 기준과 보관·보고서는 확인할 사진이 남아 있으면 접혀 있다. 펼쳐서 본다. */
const openFolds = async (page: Page) => {
  await page.locator('details.run-fold').first().waitFor({ state: 'attached' });
  await page.evaluate(() =>
    document
      .querySelectorAll('details.run-fold')
      .forEach((d) => ((d as HTMLDetailsElement).open = true)),
  );
};

/**
 * 진짜 백엔드(/api/v2)와 HTTP 어댑터로 걷는 영역 분할, 폴더 검사, 모델 패키지.
 * 사진은 모두 시험이 만든 합성 PNG이고, 폴더 검사의 입력·보관 폴더는 global-setup이 서버에 등록한 임시 폴더다.
 */
const DOCS = resolve(fileURLToPath(new URL('../docs', import.meta.url)));
const backend = () => process.env.MV_E2E_BACKEND_URL as string;
const token = () => process.env.MV_E2E_BACKEND_TOKEN as string;
const inspectIn = () => process.env.MV_E2E_INSPECT_IN as string;
const inspectOut = () => process.env.MV_E2E_INSPECT_OUT as string;

const call = async <T>(
  path: string,
  init: RequestInit = {},
): Promise<{ status: number; body: T }> => {
  const res = await fetch(`${backend()}/api/v2${path}`, {
    ...init,
    headers: {
      'X-Vision-Token': token(),
      ...(init.body ? { 'Content-Type': 'application/json' } : {}),
    },
  });
  const text = await res.text();
  let body: unknown;
  try {
    body = JSON.parse(text);
  } catch {
    body = text;
  }
  return { status: res.status, body: body as T };
};
const api = async <T>(path: string): Promise<T> => {
  const r = await call<T>(path);
  if (r.status >= 400) throw new Error(`${path} → ${r.status}`);
  return r.body;
};

const shot = async (page: Page, name: string, fullPage = true) => {
  if (fullPage) await page.evaluate(() => window.scrollTo(0, 0));
  for (const scheme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.screenshot({
      path: join(DOCS, `http-${name}-${scheme}.png`),
      fullPage,
      animations: 'disabled',
    });
  }
  await page.emulateMedia({ colorScheme: 'light' });
};

let work: string;
test.beforeAll(() => {
  mkdirSync(DOCS, { recursive: true });
  work = mkdtempSync(join(tmpdir(), 'mv-web-http-apply-'));
});
test.afterAll(() => rmSync(work, { recursive: true, force: true }));

async function startProject(page: Page, name: string, task: string) {
  await page.goto('/');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('오늘');
  await chooseTask(page, task);
  await page.getByLabel('프로젝트 이름').fill(name);
  await page.locator('#main').getByRole('button', { name: '시작', exact: true }).click();
  await expect(page).toHaveURL(/\/p\/[^/]+\/data$/);
  return /\/p\/([^/]+)\//.exec(page.url())?.[1] as string;
}

async function pickFolder(page: Page, folder: string) {
  const chooser = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: '폴더 선택' }).click();
  await (await chooser).setFiles(folder);
}

const stage = (page: Page) => page.getByRole('application', { name: /마스크 편집 영역/ });

async function drag(page: Page, from: [number, number], to: [number, number]) {
  // 위쪽 줄이 늘어도 편집 영역이 화면 아래로 밀려 나가지 않게 먼저 보이는 곳으로 가져온다
  await stage(page).scrollIntoViewIfNeeded();
  const box = await stage(page).boundingBox();
  if (!box) throw new Error('편집 영역이 없습니다');
  await page.mouse.move(box.x + box.width * from[0], box.y + box.height * from[1]);
  await page.mouse.down();
  await page.mouse.move(box.x + box.width * to[0], box.y + box.height * to[1], { steps: 6 });
  await page.mouse.up();
}

type ServerPhotoRow = {
  id: string;
  name: string;
  revision: number;
  reviewed: boolean;
  maskClasses: string[];
  maskUrl: string;
};
type Page2 = {
  items: ServerPhotoRow[];
  counts: {
    photosPerClass: Record<string, number>;
    reviewed: number;
    total: number;
    ready: boolean;
  };
};

test('영역 분할: LabelMe를 올려 마스크를 고치고, 다른 곳에서 바뀌면 충돌을 알리며, 학습·결과·새 사진 판정·폴더 검사까지 걷는다', async ({
  page,
}) => {
  test.setTimeout(1_500_000);
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));

  // 1. 시작 — 새 검사 유형
  await page.goto('/');
  await expect(page.getByRole('radio', { name: /^결함 영역 분할/ })).toBeEnabled();
  const projectId = await startProject(page, 'e2e 분할', '결함 영역 분할');
  expect((await api<{ task: string }>(`/projects/${projectId}`)).task).toBe('segmentation');

  // 2. 사진과 이름표 — 사진 24장과 짝인 LabelMe JSON (20장에 사각 결함)
  await expect(
    page.getByRole('heading', { name: '사진 폴더를 여기에 끌어다 놓으십시오' }),
  ).toBeVisible();
  await pickFolder(page, writeSegmentationSet(work, 24, 4));
  await expect(page.getByText(/사진 24장을 가져왔습니다/)).toBeVisible({ timeout: 90_000 });
  await expect(page.getByText('확인한 사진 24 / 24장')).toBeVisible();
  await expect(stage(page)).toHaveAttribute('aria-busy', 'false', { timeout: 30_000 });
  const list = await api<Page2>(`/projects/${projectId}/photos?limit=100`);
  expect(list.items).toHaveLength(24);
  expect(list.counts.photosPerClass).toEqual({ pit: 10, dent: 10 });
  expect(list.counts.ready).toBe(true);
  await expect(page.locator('.footbar .why')).toContainText('학습할 수 있습니다');
  // 불량 종류 칩 (프로젝트의 종류 순서)
  await expect(page.getByRole('button', { name: /^pit \(\d번 키\)$/ })).toBeVisible();
  await expect(page.getByRole('button', { name: /^dent \(\d번 키\)$/ })).toBeVisible();

  // 3. 마스크 편집: 서버가 그린 마스크가 겹쳐 보이고, 브러시로 칠해 저장한다
  const target = list.items.find((p) => p.name.startsWith('s02')) as ServerPhotoRow; // 결함 없는 사진
  expect(target.maskClasses).toEqual([]);
  await page.getByRole('button', { name: new RegExp(target.name) }).click();
  await expect(stage(page)).toHaveAttribute('aria-busy', 'false');
  await expect(page.getByText('칠한 영역이 없습니다.')).toBeVisible();
  const before = await fetch(`${backend()}/api/v2/projects/${projectId}/photos/${target.id}/mask`, {
    headers: { 'X-Vision-Token': token() },
  }).then((r) => r.arrayBuffer());
  await stage(page).focus();
  await page.keyboard.press('1');
  await page.keyboard.press('b');
  await drag(page, [0.3, 0.3], [0.55, 0.5]);
  await expect(page.getByText(/저장 전 1획/)).toBeVisible();
  await shot(page, 'seg-1-editor');
  await page.keyboard.press('Control+s');
  await expect(page.getByText('저장했습니다.')).toBeVisible();
  const saved = (await api<Page2>(`/projects/${projectId}/photos?limit=100`)).items.find(
    (p) => p.id === target.id,
  ) as ServerPhotoRow;
  expect(saved.revision).toBe(target.revision + 1);
  expect(saved.maskClasses).toEqual(['pit']);
  const after = await fetch(`${backend()}/api/v2/projects/${projectId}/photos/${target.id}/mask`, {
    headers: { 'X-Vision-Token': token() },
  }).then((r) => r.arrayBuffer());
  expect(Buffer.from(after).equals(Buffer.from(before))).toBe(false);
  // 서버의 새 마스크를 다시 읽어 칠한 영역으로 보인다
  await expect(page.getByText(/칠한 종류: pit/)).toBeVisible();

  // 4. 다른 곳에서 같은 사진의 마스크가 먼저 바뀌면 충돌을 알리고 최신을 다시 읽는다 (조용히 덮어쓰지 않는다)
  await page.keyboard.press('b');
  await drag(page, [0.6, 0.6], [0.8, 0.8]);
  await expect(page.getByText(/저장 전 1획/)).toBeVisible();
  const other = await call<{ photo: { revision: number } }>(
    `/projects/${projectId}/photos/${target.id}/mask`,
    {
      method: 'PUT',
      body: JSON.stringify({
        revision: saved.revision,
        reviewed: true,
        base: 'current',
        strokes: [
          {
            kind: 'rectangle',
            cls: 'dent',
            points: [
              [2, 2],
              [10, 10],
            ],
          },
        ],
      }),
    },
  );
  expect(other.status).toBe(200);
  await page.keyboard.press('Control+s');
  await expect(
    page.getByText(/다른 곳에서 이 사진의 마스크를 먼저 수정했습니다/).first(),
  ).toBeVisible();
  await expect(page.getByText(/저장 전/)).toHaveCount(0);
  const latest = (await api<Page2>(`/projects/${projectId}/photos?limit=100`)).items.find(
    (p) => p.id === target.id,
  ) as ServerPhotoRow;
  expect(latest.revision).toBe(saved.revision + 1); // 우리 저장은 서버에 반영되지 않았다
  await expect(page.getByText(/칠한 종류: pit, dent/)).toBeVisible();

  // 이름표 내보내기: 서버가 원본 좌표의 인덱스 PNG와 LabelMe JSON을 준다 (확인한 사진)
  const [pngDownload] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('button', { name: '마스크 PNG' }).click(),
  ]);
  const pngFile = join(work, 'exported-mask.png');
  await pngDownload.saveAs(pngFile);
  expect(readFileSync(pngFile).subarray(1, 4).toString('latin1')).toBe('PNG');
  expect(pngDownload.suggestedFilename()).toMatch(/\.mask\.png$/);
  const [jsonDownload] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('button', { name: 'LabelMe JSON' }).click(),
  ]);
  const jsonFile = join(work, 'exported-labelme.json');
  await jsonDownload.saveAs(jsonFile);
  const labelme = JSON.parse(readFileSync(jsonFile, 'utf8')) as {
    shapes: { label: string }[];
    imageWidth: number;
  };
  expect(labelme.shapes.length).toBeGreaterThan(0);
  expect(labelme.imageWidth).toBeGreaterThan(0);

  // 5. 학습
  await page.getByRole('button', { name: /다음: 학습/ }).click();
  await expect(page).toHaveURL(/\/train$/);
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await expect(page).toHaveURL(/\/result$/, { timeout: 1_200_000 });

  // 6. 결과: 서버가 보고한 판정과 자동 합격 보류를 그대로 보인다
  const { latestModelId } = await api<{ latestModelId: string }>(`/projects/${projectId}`);
  const facts = await api<SegmentationResults & ModelResultsResponse>(
    `/projects/${projectId}/models/${latestModelId}/results`,
  );
  expect(facts.pretrainedWeights).toEqual({ used: false, reason: 'disabled' });
  const records = await api<ModelsResponse>(`/projects/${projectId}/models`);
  expect(records.items.find((m) => m.id === latestModelId)?.pretrainedWeights).toEqual(
    facts.pretrainedWeights,
  );
  const validation = facts.photos.filter((p) => p.split === 'val' && p.defective);
  const hit = validation.filter((p) => Object.values(p.perClass).some((c) => c.found > 0)).length;
  expect(facts.validationRecall?.photo).toEqual({
    hit,
    total: validation.length,
    rate: validation.length ? hit / validation.length : null,
  });
  const tests = facts.photos.filter((p) => p.split === 'test');
  const defects = tests.filter((p) => p.defective);
  const missed = defects.filter((p) => p.verdictAtThreshold === 'OK');
  const h1 = page.getByRole('heading', { level: 1 });
  if (defects.length > 0)
    await expect(h1).toHaveText(
      `시험 불량 ${defects.length}장 중 ${defects.length - missed.length}장 검출`,
    );
  // 서버가 운영 근거(operatingEvidence)를 주면 결과 화면은 자동 합격 블록으로 상태를 말한다.
  // 검출·분할은 학습·검증 사진으로 열리지 않으므로 새 모델은 늘 보류다.
  const operating = (facts as { operatingEvidence?: { status?: string } }).operatingEvidence;
  if (operating) {
    expect(operating.status).not.toBe('open');
    await expect(page.getByRole('region', { name: '자동 합격' })).toContainText('보류');
  } else if (facts.passEvidence.allowAutomaticPass)
    await expect(page.getByText('자동 합격 보류 중')).toHaveCount(0);
  else await expect(page.getByText('자동 합격 보류 중')).toBeVisible();
  // 서버의 판정을 사진마다 그대로 보인다 (보류로 바뀐 판정은 기준 판정과 함께)
  for (const p of facts.photos) {
    const card = page.locator(`[data-photo="${p.photoId}"]`);
    await expect(card).toHaveCount(1);
  }
  const held = facts.photos.filter((p) => p.verdictAtThreshold !== p.verdict);
  for (const p of held) expect(p.verdictAtThreshold).toBe('OK'); // 보류가 바꾸는 것은 합격뿐이다
  // 새 기본 학습은 시험 사진을 따로 두지 않고 검증으로 모델을 고른다.
  await expect(
    page.getByRole('table', {
      name: tests.length > 0 ? '불량 종류별 따로 둔 시험 결과' : '불량 종류별 검증 결과',
    }),
  ).toBeVisible();
  await shot(page, 'seg-2-result');

  // 크게 보기: 정답 마스크를 겹친다 (서버의 마스크 PNG를 읽어 그린다)
  await page.locator('button.ph-zoom').first().click();
  const dialog = page.getByRole('dialog');
  await expect(dialog.locator('.mask-compare canvas')).toBeVisible();
  await expect(dialog.getByRole('checkbox', { name: /정답 영역/ })).toBeChecked();
  // 서버가 사진별 예측 마스크(투명 PNG)와 정답에 맞은 영역을 준다: 겹치고, 원본만 볼 수도 있다
  const withPrediction = facts.photos.filter((p) => p.predictionUrl);
  expect(withPrediction.length).toBe(facts.photos.length);
  expect(facts.photos.every((p) => p.maskClasses && p.width && p.height)).toBe(true);
  await dialog.getByRole('checkbox', { name: /모델이 찾은 영역 \(예측 마스크\)/ }).check();
  const predictionImage = dialog.locator('img.mask-overlay');
  await expect(predictionImage).toBeVisible();
  await expect
    .poll(() => predictionImage.evaluate((i: HTMLImageElement) => i.complete && i.naturalWidth > 0))
    .toBe(true);
  await shot(page, 'seg-3-overlay', false);
  await dialog.getByRole('button', { name: '원본만 보기' }).click();
  await expect(dialog.locator('img.mask-overlay')).toHaveCount(0);
  await page.keyboard.press('Escape');

  // 기준 저장: 서버가 모델의 기존 점수로 다시 계산한다
  const slider = page.getByRole('slider', { name: '불합격 기준 (영역 확률)' });
  await slider.fill('80');
  await page.getByRole('button', { name: '기준 저장' }).click();
  await expect(page.getByText('판정 기준을 저장했습니다.')).toBeVisible();
  await expect
    .poll(
      async () =>
        (await api<{ reviewThreshold: number }>(`/projects/${projectId}`)).reviewThreshold,
    )
    .toBeCloseTo(0.8);
  await page.reload();
  await expect(page.getByRole('slider', { name: '불합격 기준 (영역 확률)' })).toHaveValue('80');

  // 새 사진 판정: 모델이 찾은 영역
  const upload = writeSegmentationSet(join(work, 'judge'), 8, 0);
  const prediction = page.waitForResponse((r) => r.url().endsWith('/predict'));
  await page.locator('#testdrop').evaluate(
    (el, b64) => {
      const file = new File([Uint8Array.from(atob(b64), (c) => c.charCodeAt(0))], 'new.png', {
        type: 'image/png',
      });
      const dt = new DataTransfer();
      dt.items.add(file);
      el.dispatchEvent(
        new DragEvent('drop', { dataTransfer: dt, bubbles: true, cancelable: true }),
      );
    },
    readFileSync(join(upload, 's07.png')).toString('base64'),
  );
  const j = (await (await prediction).json()) as {
    verdict: string;
    verdictAtThreshold: string;
    overlayUrl: string;
    regions: unknown[];
  };
  await expect(page.locator('#testres .vbadge')).toHaveText(
    { OK: '합격', NG: '불합격', REVIEW: '재검' }[j.verdict] as string,
    { timeout: 60_000 },
  );
  await expect(page.locator('#testres .mask-compare img.mask-overlay')).toBeVisible();
  // 겹침 사진이 다 받아질 때까지 기다린다 (서버가 바쁘면 보이고 나서도 조금 걸린다)
  await expect
    .poll(() =>
      page
        .locator('#testres .mask-compare img.mask-overlay')
        .evaluate((i: HTMLImageElement) => i.complete && i.naturalWidth > 0),
    )
    .toBe(true);

  // 7. 현장 적용: 분할 모델도 서버가 패키지를 만든다 (분할 좌표 모듈 포함). 폴더 검사는 사진을 올려서 한다.
  const segPackage = await fetch(
    `${backend()}/api/v2/projects/${projectId}/models/${facts.modelId}/package`,
    { headers: { 'X-Vision-Token': token() } },
  );
  expect(segPackage.status).toBe(200);
  const segEntries = listZip(new Uint8Array(await segPackage.arrayBuffer())) ?? [];
  expect(segEntries.map((e) => e.name)).toEqual(
    expect.arrayContaining(['model.onnx', 'segmentation_geometry.py']),
  );
  await page.locator('details.other-actions > summary').click();
  await expect(page.getByRole('button', { name: '모델 패키지' })).toBeVisible();
  await page.getByRole('button', { name: '폴더 검사 시작' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('폴더 검사');
  await page.getByRole('radio', { name: '내 컴퓨터의 사진' }).check({ force: true });
  const chooser = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: '사진 선택' }).click();
  await (
    await chooser
  ).setFiles(
    readdirSync(upload)
      .filter((f) => f.endsWith('.png'))
      .slice(0, 6)
      .map((f) => join(upload, f)),
  );
  await expect(page.getByText('사진 6장을 선택했습니다.')).toBeVisible();
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await expect(page).toHaveURL(/\/result\/inspect\/[^/]+$/);
  const runId = /inspect\/([^/]+)$/.exec(page.url())?.[1] as string;
  await expect
    .poll(
      async () => (await api<InspectionRun>(`/projects/${projectId}/inspections/${runId}`)).state,
      { timeout: 180_000 },
    )
    .toMatch(/completed|failed/);
  const run = await api<InspectionRun>(`/projects/${projectId}/inspections/${runId}`);
  expect(run.state).toBe('completed');
  expect(run.processed).toBe(6);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(
    run.reviewCount > 0 ? '검사를 마쳤지만 확인할 사진이 남아 있습니다' : '검사를 마쳤습니다',
  );
  // 서버가 행에 준 기준을 이 검사가 쓴 판정 기준으로 보인다
  await openFolds(page);
  const rows = (
    await api<{ items: InspectionRow[] }>(
      `/projects/${projectId}/inspections/${runId}/photos?limit=50`,
    )
  ).items;
  expect(rows).toHaveLength(6);
  if (typeof rows[0]?.threshold === 'number')
    await expect(page.getByText(/불합격: 영역 확률 \d+% 이상/)).toBeVisible();
  await shot(page, 'seg-4-inspection');
  // 보통의 검사: 불합격 사진을 열면 모델이 찾은 영역이 사진 위에 그려져 있다
  if (rows.some((r) => r.verdict === 'NG')) {
    await page.getByRole('radio', { name: /^불합격/ }).check({ force: true });
    await page.locator('table.run-table tbody tr').first().getByRole('button').click();
    const image = page.getByLabel('한 장씩 확인').locator('.heat-image img').first();
    await expect(image).toBeVisible();
    await expect
      .poll(() => image.evaluate((i: HTMLImageElement) => i.complete && i.naturalWidth > 0))
      .toBe(true);
    await page.getByLabel('한 장씩 확인').scrollIntoViewIfNeeded();
    await shot(page, 'seg-5-review-overlay', false);
  }

  expect(errors).toEqual([]);
});

test('폴더 검사: 등록 폴더를 검사하고, 처리하지 못한 사진을 재검으로 남기며, 재검을 한 장씩 확정하고, 결과를 저장한다. 그리고 모델 패키지를 내려받는다', async ({
  page,
}) => {
  test.setTimeout(900_000);
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));

  // 모델: 양품/불량 분류 (정상 이름표를 서버가 이름으로 알아본다)
  const projectId = await startProject(page, 'e2e 검사', '양품/불량 분류');
  await pickFolder(page, writeFolder(work, 10, ['양품', '불량']));
  await expect(page.getByText(/사진 20장을 가져왔습니다/)).toBeVisible({ timeout: 60_000 });
  await page.getByRole('button', { name: /다음: 학습/ }).click();
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await expect(page).toHaveURL(/\/result$/, { timeout: 240_000 });
  const project = await api<{ latestModelId: string }>(`/projects/${projectId}`);
  const modelId = project.latestModelId;

  // 검사할 사진: 서버에 등록된 입력 폴더에 사진 40장과 열 수 없는 파일 하나
  writeInspectionPhotos(inspectIn(), 40, true);

  await page.getByRole('button', { name: '폴더 검사 시작' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('폴더 검사');
  // 이 화면에는 판정 기준을 고르는 막대가 없다
  await expect(page.getByRole('slider')).toHaveCount(0);
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await expect(page.getByLabel('서버에 등록된 입력 폴더')).toHaveValue('라인 1 입고');
  await shot(page, 'inspect-1-start');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await expect(page).toHaveURL(/\/result\/inspect\/[^/]+$/);
  const runId = /inspect\/([^/]+)$/.exec(page.url())?.[1] as string;
  const runPath = `/projects/${projectId}/inspections/${runId}`;
  await expect(page.getByRole('heading', { level: 1 })).toContainText(
    '검사를 마쳤지만 확인할 사진이 남아 있습니다',
    {
      timeout: 180_000,
    },
  );

  // 서버의 숫자와 화면이 같다. 열 수 없는 파일은 합격이 아니라 재검(이유 포함)이다.
  const run = await api<InspectionRun>(runPath);
  expect(run).toMatchObject({ state: 'completed', total: 41, processed: 41, modelId });
  const review = (
    await api<{ items: InspectionRow[] }>(`${runPath}/photos?verdict=REVIEW&limit=100`)
  ).items;
  const broken = review.find((r) => r.name === 'broken.png');
  expect(broken?.reason).toBe('unreadable');
  expect(run.reviewCount).toBeGreaterThanOrEqual(1);
  const counts = page.getByRole('group', { name: '판정별 사진 수' });
  await expect(counts).toContainText(`재검 대기 ${run.reviewCount}장`);
  await expect(counts).toContainText(`${run.counts.OK ?? 0}`);
  // 목록은 재검 → 불합격 → 합격 순서이고 번호는 서버의 사진 번호다
  const first = page.locator('table.run-table tbody tr').first();
  await expect(first).toContainText('재검');
  await expect(page.getByText('사진을 열 수 없습니다.').first()).toBeVisible();
  // 서버가 접수 때 기록한 기준·출처·시각을 화면이 그대로 말한다
  expect(run.folder).toBe('라인 1 입고');
  expect(run.uploadedCount).toBeNull();
  expect(run.createdAt).toMatch(/^\d{4}-\d{2}-\d{2}T/);
  expect(run.policyRevision).toMatch(/^[0-9a-f]{64}$/);
  expect(run.policy).toMatchObject({ normalLabel: '양품' });
  await openFolds(page);
  await expect(page.getByText(/접수한 시점에 고정된 기준입니다/)).toBeVisible();
  await expect(page.getByText("서버 폴더 '라인 1 입고'").first()).toBeVisible();
  await expect(page.getByText('정상 이름표: 양품')).toBeVisible();
  // 서버가 줄인 사진: 열 수 있는 사진은 섬네일이 보이고, 열 수 없는 사진은 깨진 그림 대신 이유를 말한다
  const rowImages = page.locator('table.run-table img.run-thumb');
  await expect(rowImages.first()).toBeVisible();
  await expect
    .poll(() =>
      rowImages.first().evaluate((i: HTMLImageElement) => i.complete && i.naturalWidth > 0),
    )
    .toBe(true);
  await expect(page.getByRole('img', { name: '이 사진을 열 수 없습니다.' }).first()).toBeVisible();
  await shot(page, 'inspect-2-run');
  // 판정으로 거르기
  await page.getByRole('radio', { name: /^불합격/ }).check({ force: true });
  if ((run.counts.NG ?? 0) > 0)
    await expect(page.locator('table.run-table tbody tr').first()).toContainText('불합격');
  if ((run.counts.OK ?? 0) > 0) {
    await page.getByRole('radio', { name: /^합격/ }).check({ force: true });
    await expect(page.locator('table.run-table tbody tr').first()).toContainText('합격');
  }
  await page.getByRole('radio', { name: /^재검·불합격/ }).check({ force: true });

  // 보통의 검사: 합격·불합격·재검이 섞인 목록과, 열 수 있는 사진의 한 장씩 확인
  await page.getByRole('radio', { name: /^전체/ }).check({ force: true });
  await expect(page.locator('table.run-table tbody tr').nth(5)).toBeVisible();
  await shot(page, 'inspect-2b-list-mixed');
  const normal = (run.counts.NG ?? 0) > 0 ? /^불합격/ : (run.counts.OK ?? 0) > 0 ? /^합격/ : null;
  if (normal) {
    await page.getByRole('radio', { name: normal }).check({ force: true });
    await page.locator('table.run-table tbody tr').first().getByRole('button').click();
    const normalImage = page.getByLabel('한 장씩 확인').locator('.heat-image img').first();
    await expect(normalImage).toBeVisible();
    await expect
      .poll(() => normalImage.evaluate((i: HTMLImageElement) => i.complete && i.naturalWidth > 0))
      .toBe(true);
    await page.getByLabel('한 장씩 확인').scrollIntoViewIfNeeded();
    await shot(page, 'inspect-3b-review-normal', false);
    await page.keyboard.press('Escape');
    await page.getByRole('radio', { name: /^재검·불합격/ }).check({ force: true });
  }

  // 한 장씩 확인: 재검부터. 다른 곳에서 먼저 확정되었다면 서버가 거절하고 화면은 이유를 알린 뒤 최신을 다시 읽는다.
  await page.getByRole('button', { name: '확인 시작' }).click();
  const review1 = page.getByLabel('한 장씩 확인');
  const selectedId = async () =>
    Number(/No\. (\d+)/.exec(await review1.getByRole('heading').innerText())?.[1]);
  const firstId = await selectedId();
  const stale = review.find((row) => row.id === firstId);
  if (!stale) throw new Error(`열린 사진 ${firstId}번이 재검 목록에 없습니다.`);
  const img = review1.locator('.heat-image img').first();
  await expect(img).toBeVisible();
  if (stale.name === 'broken.png') {
    // 열 수 없는 사진: 사진 영역에 이유를 말하고 재검 행은 그대로 남는다
    await expect(review1.getByRole('alert')).toContainText('사진을 불러오지 못했습니다.');
  } else {
    // 서버가 줄여 그린 미리 보기(2048 px)가 오면 다 받은 것이다
    await expect
      .poll(() => img.evaluate((i: HTMLImageElement) => i.complete && i.naturalWidth > 0), {
        timeout: 30_000,
      })
      .toBe(true);
  }
  await page.getByLabel('한 장씩 확인').scrollIntoViewIfNeeded();
  await shot(page, 'inspect-3-review', false);
  expect(stale.decisionRevision).toBe(0);
  const staleDecision = await call(`${runPath}/photos/${stale.id}/decision`, {
    method: 'POST',
    body: JSON.stringify({ decision: 'NG' }),
  });
  expect(staleDecision.status).toBe(200);
  // 화면은 확정 기록 번호 0을 들고 있다: 서버가 다른 곳의 확정을 알아보고 409로 거절한다
  await page.keyboard.press('p');
  await expect(
    page.getByText(/다른 곳에서 먼저 확정되거나 되돌려져 기록하지 않았습니다/).first(),
  ).toBeVisible({ timeout: 15_000 });
  // 서버에는 먼저 기록한 불합격이 그대로 있다 (조용히 덮어쓰지 않았다)
  const decided = (
    await api<{ items: InspectionRow[] }>(`${runPath}/photos?verdict=REVIEW&limit=100`)
  ).items.find((r) => r.id === stale.id);
  expect(decided?.decision).toBe('NG');

  // 남은 재검을 키보드로 확정한다: 되돌리기는 서버에 기록하지 않고, 확정은 4초 뒤 기록한다.
  const pending = (
    await api<{ items: InspectionRow[] }>(`${runPath}/photos?verdict=REVIEW&limit=100`)
  ).items.filter((r) => r.decision === null);
  if (pending.length > 0) {
    await expect(review1.getByRole('heading')).toBeVisible();
    // 지금 보이는 사진이 재검 대기가 아니면 다음 대기 사진으로 간다
    for (let i = 0; i < 80; i++) {
      const txt = (await review1.getByRole('heading').innerText()).match(/No\. (\d+)/)?.[1];
      if (pending.some((r) => String(r.id) === txt)) break;
      await page.keyboard.press('ArrowRight');
    }
    const targetId = await selectedId();
    const target = pending.find((row) => row.id === targetId);
    if (!target) throw new Error(`열린 사진 ${targetId}번이 재검 대기 목록에 없습니다.`);
    await page.keyboard.press('f');
    await expect(page.getByText('불합격으로 확정해 서버에 기록했습니다.').first()).toBeVisible();
    const recorded = (
      await api<{ items: InspectionRow[] }>(`${runPath}/photos?verdict=REVIEW&limit=100`)
    ).items.find((r) => r.id === target.id);
    expect(recorded).toMatchObject({ decision: 'NG', decisionRevision: 1 });
    expect(recorded?.reviewer).toBeTruthy();
    // 방금 확정을 되돌린다: 서버에 감사 기록(되돌림)으로 남고 기록 번호가 올라간다
    await page.keyboard.press('z');
    await expect(
      page.getByText(/확정을 되돌렸습니다\. 이 사진은 다시 재검 대기이며/).first(),
    ).toBeVisible();
    await expect
      .poll(async () => {
        const row = (
          await api<{ items: InspectionRow[] }>(`${runPath}/photos?verdict=REVIEW&limit=100`)
        ).items.find((r) => r.id === target.id);
        return [row?.decision, row?.decisionRevision];
      })
      .toEqual([null, 2]);
    // 오래된 기록 번호나 검사 기준으로는 되돌릴 수 없다 (서버가 409)
    const policyRevision = (await api<InspectionRun>(runPath)).policyRevision;
    const staleUndo = await call(
      `${runPath}/photos/${target.id}/decision?revision=1&policyRevision=${policyRevision}`,
      { method: 'DELETE' },
    );
    expect(staleUndo.status).toBe(409);
    const wrongPolicy = await call(
      `${runPath}/photos/${target.id}/decision?revision=2&policyRevision=${'0'.repeat(64)}`,
      { method: 'DELETE' },
    );
    expect(wrongPolicy.status).toBe(409);
    // 처리하지 못한 사진(열 수 없는 파일)은 합격으로 확정할 수 없다 (서버가 422). 먼저 확정한 불합격을 되돌려 재검 대기로 만든다.
    const brokenRow = (
      await api<{ items: InspectionRow[] }>(`${runPath}/photos?verdict=REVIEW&limit=100`)
    ).items.find((r) => r.id === broken?.id) as InspectionRow;
    let revision = brokenRow.decisionRevision;
    if (brokenRow.decision !== null) {
      const undone = await call<InspectionRow>(
        `${runPath}/photos/${brokenRow.id}/decision?revision=${revision}&policyRevision=${policyRevision}`,
        { method: 'DELETE' },
      );
      expect(undone.status).toBe(200);
      revision = undone.body.decisionRevision;
    }
    const failedOk = await call(`${runPath}/photos/${brokenRow.id}/decision`, {
      method: 'POST',
      body: JSON.stringify({
        decision: 'OK',
        revision,
        policyRevision,
      }),
    });
    expect(failedOk.status).toBe(422);
    // 불합격으로는 확정할 수 있다
    const failedNg = await call(`${runPath}/photos/${brokenRow.id}/decision`, {
      method: 'POST',
      body: JSON.stringify({
        decision: 'NG',
        revision,
        policyRevision,
      }),
    });
    expect(failedNg.status).toBe(200);
  }
  // 나머지를 모두 불합격으로 확정한다 (처리하지 못한 사진은 합격으로 확정할 수 없다)
  for (let i = 0; i < pending.length + 1; i++) {
    await page.keyboard.press('f');
    await page.waitForTimeout(400);
  }
  await page.keyboard.press('Escape');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('검사를 마쳤습니다', {
    timeout: 30_000,
  });
  const done = await api<InspectionRun>(runPath);
  expect(done.reviewCount).toBe(0);
  const decisions = (
    await api<{ items: InspectionRow[] }>(`${runPath}/photos?verdict=REVIEW&limit=100`)
  ).items;
  expect(decisions.every((r) => r.decision !== null && r.reviewer)).toBe(true);
  await shot(page, 'inspect-4-done');

  // 결과 파일(CSV): 기계 판정과 사람의 확정을 따로 담는다
  await openFolds(page);
  const [download] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('link', { name: '결과 파일(CSV) 내려받기' }).click(),
  ]);
  const csvPath = join(work, 'result.csv');
  await download.saveAs(csvPath);
  const csv = readFileSync(csvPath);
  expect(csv.subarray(0, 3)).toEqual(Buffer.from([0xef, 0xbb, 0xbf]));
  const lines = csv
    .toString('utf8')
    .replace(/^\uFEFF/, '')
    .trim()
    .split(/\r?\n/);
  expect(lines[0]).toBe(
    'id,name,prediction,confidence,score,verdict,reason,decision,reviewer,reviewedAt',
  );
  expect(lines).toHaveLength(42);
  expect(lines.find((l) => l.includes('broken.png'))).toContain('unreadable');

  // 판정별 폴더로 복사: 보관 폴더에 새 하위 폴더가 생기고 합격·불합격·재검으로 나뉜다
  await page.getByRole('button', { name: '복사', exact: true }).click();
  await expect(page.getByText(/'검사 보관' 폴더에 복사했습니다\./)).toBeVisible();
  const snapshots = readdirSync(inspectOut()).filter((d) => !d.startsWith('.'));
  expect(snapshots).toHaveLength(1);
  const folders = readdirSync(join(inspectOut(), snapshots[0] as string));
  // 확정한 판정대로 합격·불합격·재검 폴더로 나뉜다 (남은 재검은 모두 불합격으로 확정했다)
  expect(folders.length).toBeGreaterThan(0);
  expect(folders.every((f) => ['합격', '불합격', '재검'].includes(f))).toBe(true);
  expect(folders).not.toContain('재검');
  const copied = folders.flatMap((f) => readdirSync(join(inspectOut(), snapshots[0] as string, f)));
  expect(copied).toHaveLength(41);

  // 검사 기록: 돌아가면 이 검사가 남아 있다
  await page.getByRole('button', { name: '← 검사 목록' }).click();
  await expect(page.getByRole('heading', { name: '검사 기록' })).toBeVisible();
  await expect(page.locator('.run-item')).toHaveCount(1);

  // 중지: 사진이 많은 폴더를 검사하다 멈추면 처리한 사진까지만 남는다
  writeInspectionPhotos(inspectIn(), 1500, false);
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await expect(page).toHaveURL(/\/result\/inspect\/[^/]+$/);
  const runId2 = /inspect\/([^/]+)$/.exec(page.url())?.[1] as string;
  await page.getByRole('button', { name: '검사 중지' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '중지', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toContainText('검사를 중지했', {
    timeout: 60_000,
  });
  const stopped = await api<InspectionRun>(`/projects/${projectId}/inspections/${runId2}`);
  expect(stopped.state).toBe('aborted');
  expect(stopped.processed).toBeLessThan(stopped.total);
  await expect(page.getByText(/처리하지 못한 사진 \d+장/).first()).toBeVisible();
  await shot(page, 'inspect-5-stopped');

  // 모델 패키지: 서버가 만든 zip을 내려받고, 화면의 내용·규격·이용 안내가 zip 안의 파일과 같다
  await page.goto(`/p/${projectId}/result/package`);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('모델 패키지');
  await shot(page, 'package-1-idle');
  await page.getByRole('button', { name: '패키지 만들기' }).click();
  await expect(page.getByRole('heading', { name: '패키지를 만들었습니다' })).toBeVisible({
    timeout: 120_000,
  });
  const [zipDownload] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('link', { name: 'zip 내려받기' }).click(),
  ]);
  const zipPath = join(work, 'package.zip');
  await zipDownload.saveAs(zipPath);
  const bytes = new Uint8Array(readFileSync(zipPath));
  const entries = listZip(bytes) ?? [];
  const names = entries.map((e) => e.name);
  expect(names).toEqual(
    expect.arrayContaining([
      'model.onnx',
      'metadata.json',
      'LICENCE.txt',
      'requirements.txt',
      'README.txt',
      'predict.py',
    ]),
  );
  const file = (n: string) => entries.find((e) => e.name === n);
  const text = async (n: string) =>
    new TextDecoder().decode(await readEntry(bytes, file(n) as never));
  const meta = JSON.parse(await text('metadata.json')) as {
    modelId: string;
    input_size: [number, number];
    classes: string[];
    policy: { threshold: number };
  };
  expect(meta.modelId).toBe(modelId);
  expect(zipDownload.suggestedFilename()).toBe(`${modelId}.zip`);
  const table = page.getByRole('table', { name: '패키지에 들어 있는 파일' });
  for (const n of names) await expect(table).toContainText(n);
  await expect(page.getByText(`${meta.input_size[0]} × ${meta.input_size[1]} 픽셀`)).toBeVisible();
  await expect(
    page.getByText(`${Math.round(meta.policy.threshold * 100)}% (내려받은 순간의 값)`),
  ).toBeVisible();
  const licence = (await text('LICENCE.txt')).trim();
  expect((await page.locator('pre.licence').innerText()).trim()).toBe(licence);
  await expect(page.getByText(/이용 허락을 뜻하지 않습니다/)).toBeVisible();
  await shot(page, 'package-2-ready');
  expect(existsSync(zipPath)).toBe(true);

  expect(errors).toEqual([]);
});
