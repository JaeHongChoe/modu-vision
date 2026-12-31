import { resultInspection } from '../e2e/result-actions';
import { existsSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { expect, test, type Page } from '@playwright/test';
import type { InspectionRow, InspectionRun } from '../src/api/inspection';
import type { ModelResultsResponse, ModelsResponse, RoutingForecast } from '../src/api/generated';
import type { SegmentationResults } from '../src/api/segmentation';
import { scorePercentText } from '../src/domain/thresholdText';
import { listZip, readEntry } from '../src/domain/zip';
import { writeFolder, writeInspectionPhotos, writeSegmentationSet } from './images';
import { pretrainedPath } from '../src/messages.adminSetup';
import { chooseTask } from '../e2e/home';
import {
  answerNormal,
  api,
  backend,
  call,
  confirmScratchStart,
  holdResults,
  resultWhileMoving,
  token,
} from './site-helpers';
import { confirmKey } from '../e2e/confirm';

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
const inspectIn = () => process.env.MV_E2E_INSPECT_IN as string;
const inspectOut = () => process.env.MV_E2E_INSPECT_OUT as string;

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
  await page.locator('#main').getByRole('button', { name: '프로젝트 만들기', exact: true }).click();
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
  // CPU 학습은 1,200초 안에 끝나야 하고, 바쁜 서버에서 진행 중일 때만 그 4배까지 기다린다 (resultWhileMoving).
  test.setTimeout(5_100_000);
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));

  // 1. 시작 — 새 검사 유형
  await page.goto('/');
  await expect(page.getByRole('radio', { name: /^불량 영역 분할/ })).toBeEnabled();
  const projectId = await startProject(page, 'e2e 분할', '불량 영역 분할');
  expect((await api<{ task: string }>(`/projects/${projectId}`)).task).toBe('segmentation');

  // 2. 사진과 이름표 — 사진 24장과 짝인 LabelMe JSON (20장에 사각 결함)
  await expect(
    page.getByRole('heading', { name: '사진 폴더를 여기에 끌어다 놓으십시오' }),
  ).toBeVisible();
  await expect(
    page.getByText(/10장 이상 확인하고 그중 한 장 이상에 불량 영역을 칠해야 합니다/),
  ).toBeVisible();
  await pickFolder(page, writeSegmentationSet(work, 24, 4));
  const source = page.getByRole('dialog', { name: '이름표 가져오기' });
  await expect(source.getByRole('radio', { name: 'LabelMe', exact: true })).toBeChecked();
  await expect(source.getByRole('radio', { name: /^확인하지 않은 이름표로/ })).toBeChecked();
  await source.getByRole('radio', { name: /^확인한 이름표로/ }).check();
  await source.getByRole('button', { name: '미리보기', exact: true }).click();
  await expect(source).toContainText('확인 20장 · 미확인 4장');
  expect((await api<Page2>(`/projects/${projectId}/photos`)).items).toHaveLength(0);
  await source.getByRole('checkbox', { name: /이 사진 4장을 모두 확인/ }).check();
  await source.getByRole('button', { name: '설정을 적용해 다시 미리보기' }).click();
  await expect(source).toContainText('확인 24장 · 미확인 0장');
  await source.getByRole('button', { name: '가져오기', exact: true }).click();
  await expect(page.getByText(/사진 24장을 가져왔습니다/)).toBeVisible({ timeout: 90_000 });
  await expect(source.getByRole('status', { name: '가져오기를 마쳤습니다' })).toContainText(
    '확인 24장 · 미확인 0장',
  );
  await page.keyboard.press('Escape');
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
      json: {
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
      },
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

  // 상대의 저장 결과만 내려받을 때에는 내 복구본을 버리기로 정한다.
  const pending = page.getByRole('alert').filter({ hasText: '칠한 획 1개' });
  await expect(pending.getByRole('button', { name: '획 복원' })).toBeEnabled();
  await pending.getByRole('button', { name: '버리기', exact: true }).click();
  await expect(pending).toHaveCount(0);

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
  await expect(page.getByRole('button', { name: '학습', exact: true })).toBeEnabled();
  await page.getByRole('button', { name: /다음: 학습/ }).click();
  await expect(page).toHaveURL(/\/train$/);
  const setup = page
    .locator('details.adv')
    .filter({ hasText: '학습·검증·시험 비율은 첫 학습 전에만 정할 수 있습니다' });
  await expect(setup.locator('summary')).toBeVisible();
  await setup.locator('summary').click();
  await setup.getByRole('link', { name: '학습·검증·시험 비율 정하기' }).click();
  await expect(page.locator('#adv-split-0')).toBeFocused();
  await expect(page.locator('#adv-split-0')).toBeInViewport();
  await page.locator('.page-over').getByRole('link', { name: '학습', exact: true }).click();
  // 이동이 끝나기 전의 고급 화면에 있는 확인 상자를 누르지 않도록 기다린다
  await expect(page).toHaveURL(/\/train$/);
  await confirmScratchStart(page);
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await resultWhileMoving(page, 1_200_000);

  // 6. 결과: 서버가 보고한 판정과 자동 합격 보류를 그대로 보인다
  const { latestModelId } = await api<{ latestModelId: string }>(`/projects/${projectId}`);
  const facts = await api<SegmentationResults & ModelResultsResponse>(
    `/projects/${projectId}/models/${latestModelId}/results`,
  );
  // 이 시험 서버는 사전 학습을 서버 설정으로 끈다 (MODU_GETITUNE_PRETRAINED=0)
  expect(facts.pretrainedWeights).toEqual({ used: false, reason: 'server_disabled' });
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
  await page.locator('summary', { hasText: '종류별 표, 사진별 판정과 판정 기준' }).click();
  const h1 = page.locator('.verdict-hero h3').first();
  if (defects.length > 0)
    await expect(h1).toHaveText(
      `시험 불량 ${defects.length}장 중 ${defects.length - missed.length}장 검출`,
    );
  if (!tests.length && validation.length) {
    const hero = page.locator('.verdict-hero');
    const reading = hero.getByTestId('dense-reading');
    await expect(reading).toContainText(`검증 불량 사진 ${validation.length}장 중 ${hit}장`);
    await expect(hero.locator('.score')).toHaveCount(0);
    expect((await reading.boundingBox())!.width).toBeGreaterThan(
      (await hero.boundingBox())!.width * 0.9,
    );
    if ((await h1.innerText()).includes('서버 설정에서 사전 학습이 꺼져'))
      await expect(reading).not.toContainText('서버 설정에서 사전 학습이 꺼져');
  }
  // 서버가 운영 근거(operatingEvidence)를 주면 결과 화면은 자동 합격 블록으로 상태를 말한다.
  // 검출·분할은 학습·검증 사진으로 열리지 않으므로 새 모델은 늘 보류다.
  const operating = (facts as { operatingEvidence?: { status?: string } }).operatingEvidence;
  if (operating) {
    expect(operating.status).not.toBe('open');
    await expect(page.getByRole('region', { name: '자동 합격' })).toContainText('보류');
  } else if (facts.passEvidence.allowAutomaticPass)
    await expect(page.getByText('자동 합격 보류 중', { exact: true })).toHaveCount(0);
  else await expect(page.getByText('자동 합격 보류 중', { exact: true })).toBeVisible();
  const validationCount = facts.photos.length - tests.length;
  await expect(
    page.getByRole('heading', {
      level: 2,
      name:
        tests.length && validationCount
          ? `평가 사진 ${facts.photos.length}장 (시험 ${tests.length}장 · 검증 ${validationCount}장)`
          : `${tests.length ? '시험' : '검증'} 사진 ${facts.photos.length}장`,
      exact: true,
    }),
  ).toBeVisible();
  // 서버의 판정을 사진마다 그대로 보인다 (보류로 바뀐 판정은 기준 판정과 함께)
  for (const p of facts.photos) {
    const card = page.locator(`[data-photo="${p.photoId}"]`);
    await expect(card).toHaveCount(1);
  }
  const held = facts.photos.filter((p) => p.verdictAtThreshold !== p.verdict);
  for (const p of held) expect(p.verdictAtThreshold).toBe('OK'); // 보류가 바꾸는 것은 합격뿐이다
  const heldGood = held.filter((p) => !p.defective).length;
  if (heldGood)
    await expect(page.locator('.wrong-group.review')).toContainText(
      `자동 합격을 보류해 합격 후보 ${heldGood}장을 재검으로 보냈습니다.`,
    );
  const uncertain = facts.photos.filter((p) => p.verdictAtThreshold === 'REVIEW').length;
  const review = page.locator('.wrong-group.review');
  await expect(review.locator('[data-photo]')).toHaveCount(heldGood + uncertain);
  if (uncertain)
    await expect(review).toContainText(`영역 확률이 재검 구간에 든 사진은 ${uncertain}장입니다.`);
  // 검증 사진 모두 불량인 경우에는 이 묶음이 비어 있을 수 있다.
  if (heldGood + uncertain)
    await expect(review).toContainText(
      '사진을 확대해 정답 영역과 모델이 찾은 영역을 비교하십시오.',
    );
  else await expect(review).toHaveCount(0);
  // 따로 둔 시험 사진이 있을 때만 시험 결과로 이름을 붙인다.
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
  expect(facts.manifestDigest).toBeTruthy();
  expect(facts.photos.every((p) => Array.isArray(p.truthMaskClasses))).toBe(true);
  await expect(page.locator('button.ph-zoom img').first()).toHaveAttribute(
    'src',
    /\/evidence\/photos\/[^/]+\/thumbnail/,
  );
  const withPrediction = facts.photos.filter((p) => p.predictionUrl);
  expect(withPrediction.length).toBe(facts.photos.length);
  expect(facts.photos.every((p) => p.maskClasses && p.width && p.height)).toBe(true);
  const predictionImage = dialog.locator('img.mask-overlay');
  const both = dialog.getByText(/두 표시가 겹치지 않은 부분/);
  const firstId = await page.locator('button.ph-zoom').first().getAttribute('data-photo');
  const opened = facts.photos.find((row) => row.photoId === firstId)!;
  const blank = !opened.defective && opened.score === 0 && opened.falseRegions.length === 0;
  if (blank) {
    await expect(dialog).toContainText('모델이 찾은 영역 없음');
    await expect(dialog).not.toContainText('영역 확률 0%');
    if (opened.verdict === 'REVIEW')
      await expect(page.locator('article.wrong').first()).toContainText('모델이 찾은 영역 없음');
  }
  const empty = dialog.getByText('정답과 예측 마스크 모두 표시된 불량 영역이 없습니다.');
  await expect(dialog).toContainText('정답 마스크만 켰습니다.');
  await expect(both).toHaveCount(0);
  await dialog.getByRole('button', { name: '원본만 보기' }).click();
  await expect(predictionImage).toHaveCount(0);
  await expect(dialog).toContainText('정답과 예측 마스크를 모두 껐습니다.');
  await expect(both).toHaveCount(0);
  const opacity = dialog.getByRole('slider', { name: '진하기' });
  await expect(opacity).toBeDisabled();
  // 브라우저의 이미지 캐시에 들어가기 전 첫 요청을 끊는다.
  await page.route('**/overlays/*', (route) => route.abort('connectionreset'), { times: 1 });
  await dialog.getByRole('checkbox', { name: /모델이 찾은 영역 \(예측 마스크\)/ }).check();
  await expect(opacity).toBeEnabled();
  await opacity.fill('90');
  await expect(dialog.getByRole('alert')).toContainText('예측 마스크를 불러오지 못했습니다.');
  await expect(dialog).not.toContainText('예측 마스크만 켰습니다.');
  await expect(both).toHaveCount(0);
  await expect(predictionImage).toHaveCount(0);
  await dialog.getByRole('button', { name: '마스크 다시 불러오기' }).click();
  await expect(predictionImage).toBeVisible();
  await expect(predictionImage).toHaveCSS('opacity', '0.9');
  await expect(dialog).toContainText('예측 마스크만 켰습니다.');
  await expect(both).toHaveCount(0);
  await expect(predictionImage).toHaveClass(/striped/);
  await expect
    .poll(() => predictionImage.evaluate((i: HTMLImageElement) => i.complete && i.naturalWidth > 0))
    .toBe(true);
  await dialog.getByRole('button', { name: '겹침 모두 켜기' }).click();
  await expect(dialog.locator('.mask-compare canvas')).toBeVisible();
  await expect(blank ? empty : both).toBeVisible();
  await expect(blank ? both : empty).toHaveCount(0);
  await shot(page, 'seg-3-overlay', false);
  await dialog.getByRole('button', { name: '원본만 보기' }).click();
  await expect(predictionImage).toHaveCount(0);
  await dialog.getByRole('checkbox', { name: /모델이 찾은 영역 \(예측 마스크\)/ }).check();
  await dialog.getByRole('checkbox', { name: '불량 종류별 원래 색' }).check();
  await expect(predictionImage).not.toHaveClass(/striped/);
  await dialog.getByRole('button', { name: '겹침 모두 켜기' }).click();
  await expect(dialog.locator('.mask-compare canvas')).toBeVisible();

  if (blank) await expect(empty).toBeVisible();
  else await expect(dialog).toContainText('두 마스크의 종류별 색은 서로 다를 수 있습니다.');
  await expect(both).toHaveCount(0);
  let finishMask!: () => void;
  const gate = new Promise<void>((resolve) => {
    finishMask = resolve;
  });
  await page.route(
    '**/evidence/photos/*/mask',
    async (route) => {
      await gate;
      await route.abort('connectionreset');
    },
    { times: 1 },
  );
  await dialog.getByRole('button', { name: '다음 사진' }).click();
  await expect(dialog.getByText('정답 마스크를 불러오는 중…')).toBeVisible();
  await expect(dialog).not.toContainText('두 마스크의 종류별 색은 서로 다를 수 있습니다.');
  await expect(empty).toHaveCount(0);
  await expect(dialog.locator('.mask-compare canvas')).toHaveCount(0);
  await expect(predictionImage).toBeVisible();
  finishMask();
  await expect(dialog.getByRole('alert')).toContainText('정답 마스크를 불러오지 못했습니다.');
  await dialog.getByRole('button', { name: '마스크 다시 불러오기' }).click();
  await expect(dialog.locator('.mask-compare canvas')).toBeVisible();
  await expect(dialog.getByRole('alert')).toHaveCount(0);
  await page.keyboard.press('Escape');
  const marked = facts.photos.find((row) => row.defective)!;
  await page.locator(`button.ph-zoom[data-photo="${marked.photoId}"]`).click();
  await expect(dialog).toContainText('두 마스크의 종류별 색은 서로 다를 수 있습니다.');
  await dialog.getByRole('checkbox', { name: '불량 종류별 원래 색' }).uncheck();
  await expect(both).toBeVisible();
  await expect(empty).toHaveCount(0);
  await page.keyboard.press('Escape');

  // 기준 저장: 서버가 모델의 기존 점수로 다시 계산한다
  const slider = page.getByRole('slider', { name: '불합격 기준 (영역 확률)' });
  await slider.fill('80');
  const criteria = page.locator('.threshold-card');
  await expect(criteria).toContainText(
    tests.length ? '이 기준을 시험 사진에 적용하면' : '이 기준을 검증 사진에 적용하면',
  );
  await expect(criteria).toContainText('60% 이상 80% 미만은 재검, 60% 미만은 합격 후보입니다.');
  await page.getByRole('button', { name: '기준 저장' }).click();
  const change = page.getByRole('alertdialog', { name: '불합격 기준을 변경하시겠습니까?' });
  await expect(change).toContainText('합격 후보 범위가 넓어져 불량을 놓칠 수 있습니다.');
  await change.getByRole('button', { name: '취소' }).click();
  await expect(change).toBeHidden();
  await page.getByRole('button', { name: '기준 저장' }).click();
  const release = await holdResults(page); // 저장 알림은 새 결과를 기다리지 않는다
  await change.getByRole('button', { name: '변경한 기준 저장' }).click();
  await expect(page.getByText('판정 기준을 저장했습니다.')).toBeVisible();
  release();
  await expect
    .poll(
      async () =>
        (await api<{ reviewThreshold: number }>(`/projects/${projectId}`)).reviewThreshold,
    )
    .toBeCloseTo(0.8);
  await page.reload();
  await page.locator('summary', { hasText: '종류별 표, 사진별 판정과 판정 기준' }).click();
  await expect(page.getByRole('slider', { name: '불합격 기준 (영역 확률)' })).toHaveValue('80');
  if (Math.round(facts.threshold * 100) !== 80) {
    await expect(criteria).toContainText('저장된 평가는 학습 당시 기준');
    await expect(criteria).toContainText('현재 기준 80%에서 다시 계산한 결과입니다.');
  }

  await expect(page.getByRole('heading', { name: '단일 사진 판정', exact: true })).toBeVisible();
  await expect(page.locator('#testdrop')).toContainText(
    '학습 자료나 검사 기록에 추가되지 않습니다.',
  );
  // 단일 사진 판정에서 찾은 영역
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
    regions: { confidence: number; x: number; y: number }[];
  };
  await expect(page.locator('#testres .vbadge')).toHaveText(
    { OK: '합격', NG: '불합격', REVIEW: '재검' }[j.verdict] as string,
    { timeout: 60_000 },
  );
  await expect(page.locator('#testres')).toContainText('비운영 검사 · 현장 판정 아님');
  await expect(page.locator('#testres .mask-compare img.mask-overlay')).toBeVisible();
  const regions = page.getByRole('list', { name: '모델이 찾은 영역별 확률과 면적' });
  const ordered = [...j.regions].sort((a, b) => b.confidence - a.confidence);
  const choices = regions.getByRole('button');
  await expect(choices).toHaveCount(Math.min(ordered.length, 20));
  for (const [i, { confidence }] of ordered.slice(0, 20).entries()) {
    await expect(choices.nth(i)).toContainText(`영역 확률 ${scorePercentText(confidence)} ·`);
  }
  if (ordered[0]) {
    const outline = page.locator('#testres .mask-compare [data-highlighted] rect.line');
    await choices.first().click();
    await expect(choices.first()).toHaveAttribute('aria-pressed', 'true');
    await expect(outline).toHaveAttribute('x', String(ordered[0].x));
    await expect(outline).toHaveAttribute('y', String(ordered[0].y));
    await choices.first().click();
    await expect(outline).toHaveCount(0);
  }
  // 겹침 사진이 다 받아질 때까지 기다린다 (서버가 바쁘면 보이고 나서도 조금 걸린다)
  await expect
    .poll(() =>
      page
        .locator('#testres .mask-compare img.mask-overlay')
        .evaluate((i: HTMLImageElement) => i.complete && i.naturalWidth > 0),
    )
    .toBe(true);

  const expand = page.locator('#testres').getByRole('button', { name: 'new.png 크게 보기' });
  await expect(page.locator('#testres .judged-name')).toHaveText('new.png');
  await expand.press('Enter');
  await expect(dialog).toContainText('비운영 검사 · 현장 판정 아님');
  await expect(dialog.locator('.mask-overlay')).toBeVisible();
  await dialog.getByRole('button', { name: '100%', exact: true }).click();
  await expect(dialog.locator('.zs-coord')).toHaveAttribute('title', /원본 96 × 96 px/);
  const overlayToggle = dialog.getByRole('checkbox', { name: '모델이 찾은 영역 표시' });
  const sameImage = '표시할 영역이 없어 원본과 같습니다.';
  if (j.regions.length === 0) await expect(dialog).toContainText(sameImage);
  else await expect(dialog).not.toContainText(sameImage);
  await overlayToggle.uncheck();
  await expect(dialog).not.toContainText(sameImage);
  await expect(dialog.locator('.mask-overlay')).toHaveCount(0);
  await overlayToggle.check();
  await expect(dialog.locator('.mask-overlay')).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(expand).toBeFocused();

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
  // 모델 패키지는 운영 → 모델에 있다 (결과 확인의 다른 작업에는 없다)
  await expect(page.getByRole('button', { name: '모델 패키지' })).toHaveCount(0);
  // 이 서버는 사전 학습을 끄고 학습했다: 결과 화면은 운영 검사에 쓸 수 없다고 말하고 폴더 검사를 권하지 않는다.
  // 시험 삼아 하는 폴더 검사는 운영 → 폴더 검사에서 시작할 수 있다 (자동 합격은 보류된다).
  await expect(page.locator('.usebar')).toContainText(pretrainedPath.serverAdmin);
  await expect(page.getByRole('button', { name: '폴더 검사 시작', exact: true })).toHaveCount(0);
  // 맨 위의 "이 모델을 쓸 수 있는가"도 같은 말을 한다: 지정할 수 없는 모델을 지정할 수 있다고 하지 않는다
  const forecast = await api<RoutingForecast>(
    `/projects/${projectId}/models/${latestModelId}/routing-forecast`,
  );
  expect(forecast.evaluation?.photos).toBeGreaterThan(0);
  // 재검 예상량은 위에서 이미 펼친 상세 수치 안에 있다
  const workload = page.locator('[data-figure="review"]');
  await expect(workload).toBeVisible();
  if (forecast.modelUse?.noGoodPass) {
    // 양품을 하나도 합격으로 보지 못한 모델의 확인량은 성능처럼 보이는 숫자로 말하지 않는다
    await expect(workload).toContainText('양품을 가리지 못합니다');
    await expect(workload).not.toContainText('1,000장');
  } else if (forecast.evaluation?.good === 0) {
    await expect(workload).toContainText('예측 보류');
    await expect(workload).toContainText('양품이 없어 현장 재검량을 예측할 수 없습니다');
    await expect(page.getByTestId('routing-forecast')).not.toContainText(/하루 1,000장|95% 범위/);
  } else {
    await expect(workload).toContainText('불량 비율이 평가 사진과 같을 때');
    const ev = forecast.evaluation!;
    // 전체는 제 이름으로, 재검은 모델이 확신하지 못한 사진만 말한다
    const people =
      ev.heldPasses === 0
        ? `재검 ${ev.review}장`
        : `사람이 확인할 사진 ${ev.review}장(재검 ${ev.modelReview} + 보류한 합격 후보 ${ev.heldPasses})`;
    await expect(workload).toContainText(
      `${ev.photos}장 중 ${people} + 표본 약 ${ev.rejectSample}장`,
    );
    if (forecast.auditPercent > 0)
      await expect(workload).toContainText(
        '운영 모델로 지정하지 않은 모델을 쓰는 비운영 검사에서는 사람이 확인할 사진을 합격·불합격 후보 중에서 따로 뽑지 않습니다.',
      );
  }
  const use = page.getByTestId('decision-strip').locator('[data-figure="use"]');
  await expect(use.locator('[data-verdict]')).toHaveAttribute('data-verdict', 'improve');
  // 이유는 사전 학습 파일이거나, 위치까지 약한 모델이면 찾는 비율이다
  await expect(use).toContainText(
    /승인된 사전 학습 파일 없이 학습한 모델은 운영 검사에 사용할 수 없습니다\.|불량을 찾는 비율이 낮아/,
  );
  await page.goto(`/p/${projectId}/operate/inspect`);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('폴더 검사');
  await expect(page.getByText(pretrainedPath.serverAdmin).first()).toBeVisible();
  await expect(page.getByRole('link', { name: pretrainedPath.link })).toHaveCount(0);
  await expect(page.locator('.footbar')).toContainText('비운영 검사 · 현장 판정 아님');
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
  await expect(page).toHaveURL(/\/operate\/inspect\/[^/]+$/);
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
  expect(run.trial).toBe(true);
  await expect(page.getByText('비운영 검사 · 현장 판정 아님').first()).toBeVisible();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(
    // 판정이 모두 같으면 첫 줄이 그렇게 말한다
    run.reviewCount > 0
      ? '검사를 마쳤지만 확인할 사진이 남아 있습니다'
      : run.counts.OK === run.total
        ? '검사한 사진이 모두 합격입니다'
        : run.counts.NG === run.total
          ? '검사한 사진이 모두 불합격입니다'
          : '검사를 마쳤습니다',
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
  if (rows[0]?.threshold === 0.8) {
    await expect(page.getByText('재검: 60% 이상 80% 미만')).toBeVisible();
    await expect(page.getByText('합격 후보: 60% 미만')).toBeVisible();
  }
  await expect(page.getByText(/비운영 검사에서는 합격 후보도 재검합니다/)).toBeVisible();
  await shot(page, 'seg-4-inspection');
  // 보통의 검사: 불합격 사진을 열면 모델이 찾은 영역이 사진 위에 그려져 있다
  if (rows.some((r) => r.verdict === 'NG')) {
    await page.getByRole('radio', { name: /^불합격/ }).check({ force: true });
    await page.locator('table.run-table tbody tr').first().getByRole('button').click();
    const image = page.getByLabel('한 장씩 확인').locator('.review-image img.zs-photo').first();
    await expect(image).toBeVisible();
    await expect
      .poll(() => image.evaluate((i: HTMLImageElement) => i.complete && i.naturalWidth > 0))
      .toBe(true);
    await page.getByLabel('한 장씩 확인').scrollIntoViewIfNeeded();
    if (rows.find((row) => row.verdict === 'NG')?.regionDecisions?.length) {
      await expect(page.getByText(/^영역 1( · [^·]+)? · 아직 정하지 않음$/)).toBeVisible();
      const confirm = page.getByRole('button', { name: '영역 1 불량 확인' });
      await confirm.hover();
      await expect(
        page.locator('.review-image .zs-outlines [data-highlighted="1"] .line rect'),
      ).toBeVisible();
      await page.getByLabel('찾은 영역 표시').uncheck();
      await expect(confirm).toBeDisabled();
      await page.getByLabel('찾은 영역 표시').check();
      await expect(confirm).toBeEnabled();
    }
    await shot(page, 'seg-5-review-overlay', false);
  }

  // 서버 설정으로 끈 경우에는 관리자가 실제로 바꿀 설정을 표시한다.
  await page.goto(`/p/${projectId}/operate`);
  await expect(page.getByText(pretrainedPath.serverAdmin).first()).toBeVisible();
  await expect(
    page.getByText('운영 모델로 지정할 수 있는 모델이 없습니다', { exact: true }),
  ).toBeVisible();
  await expect(page.getByRole('link', { name: pretrainedPath.link })).toHaveCount(0);
  await page.getByRole('button', { name: '결과 확인으로' }).click();
  await expect(page.getByText(pretrainedPath.serverAdmin).first()).toBeVisible();
  await expect(page.getByRole('button', { name: '운영 모델로 지정…' })).toHaveCount(0);
  await page.goto(`/p/${projectId}/operate/model`);
  await expect(page.getByRole('button', { name: '운영 모델로 지정…' })).toHaveCount(0);
  await page.getByRole('button', { name: '지정 제한 확인…', exact: true }).first().click();
  const designation = page.getByRole('alertdialog');
  await expect(designation.getByText(pretrainedPath.serverAdmin)).toBeVisible();
  await expect(designation.getByLabel(/지정 사유/)).toBeDisabled();
  await expect(designation.getByLabel('지정 사유', { exact: true })).toHaveJSProperty(
    'required',
    false,
  );
  await expect(designation).not.toContainText(
    /지정하려면 사유|운영에 쓰려면 사유|지정 사유 \(필수\)/,
  );
  await designation.getByText('자세히: 바뀌는 것과 판정 기준').click();
  await expect(designation.getByRole('heading', { name: '바뀌는 것' })).toBeVisible();
  await expect(designation).not.toContainText(/사유를 적으십시오|지정 사유가 필요합니다/);
  await expect(designation).toContainText(
    '지정할 수 없는 모델은 사유를 입력하거나 저장할 수 없습니다.',
  );
  await expect(
    designation.getByRole('button', { name: '운영 모델로 지정', exact: true }),
  ).toBeDisabled();
  expect(
    await call(`/projects/${projectId}/models/${latestModelId}/active`, {
      method: 'PUT',
      json: { reason: '운영 확인' },
    }),
  ).toMatchObject({ status: 409, body: { code: 'pretrained_required' } });

  expect(errors).toEqual([]);
});

test('폴더 검사: 등록 폴더를 검사하고, 처리하지 못한 사진을 재검으로 남기며, 재검을 한 장씩 확정하고, 결과를 저장한다. 그리고 모델 패키지를 내려받는다', async ({
  page,
}) => {
  // 학습은 240초 안에 끝나야 하고, 바쁜 서버에서 진행 중일 때만 그 4배까지 기다린다 (resultWhileMoving).
  test.setTimeout(1_620_000);
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));

  // 모델: 양품/불량 분류 (양품 이름표는 제안한 이름을 확인해 저장한다)
  const projectId = await startProject(page, 'e2e 검사', '양품/불량 분류');
  await pickFolder(page, writeFolder(work, 10, ['양품', '불량']));
  await expect(page.getByText(/사진 20장을 가져왔습니다/)).toBeVisible({ timeout: 60_000 });
  await answerNormal(page, '양품');
  await page.getByRole('button', { name: /다음: 학습/ }).click();
  await confirmScratchStart(page);
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await resultWhileMoving(page, 240_000);
  const project = await api<{ latestModelId: string }>(`/projects/${projectId}`);
  const modelId = project.latestModelId;

  // 검사할 사진: 서버에 등록된 입력 폴더에 사진 40장과 열 수 없는 파일 하나
  writeInspectionPhotos(inspectIn(), 40, true);

  await (await resultInspection(page)).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('폴더 검사');
  await test.step('폴더를 바꾸면 이전 선택과 접수 확인 안내를 지우고, 전송 중에는 입력을 고정한다', async () => {
    const start = page.getByRole('button', { name: '검사 시작', exact: true });
    const server = page.getByRole('radio', { name: '서버 폴더' });
    const drop = page.locator('#inspection-drop');
    const invalid = { name: '목록.json', mimeType: 'application/json', buffer: Buffer.from('{}') };
    const incoming = join(work, '오전 촬영');
    mkdirSync(incoming, { recursive: true });
    writeInspectionPhotos(incoming, 3, false);
    await pickFolder(page, incoming);
    await expect(drop).toContainText('오전 촬영');
    await expect(drop).toContainText('사진 3장을 선택했습니다.');
    await expect(start).toBeEnabled();
    const invalidPick = page.waitForEvent('filechooser');
    await drop.getByRole('button', { name: '사진 선택' }).click();
    await (await invalidPick).setFiles(invalid);
    await expect(drop.getByRole('alert')).toContainText('검사할 수 있는 사진이 없습니다');
    await expect(drop).not.toContainText('오전 촬영');
    await expect(start).toBeDisabled();

    await pickFolder(page, incoming);
    let release!: () => void;
    const wait = new Promise<void>((resolve) => {
      release = resolve;
    });
    const target = '**/inspections/upload';
    await page.route(
      target,
      async (route) => {
        await wait;
        await route.abort();
      },
      { times: 4 },
    );
    const opening = page.waitForRequest(target);
    await start.click();
    await opening;
    try {
      await expect(server).toBeDisabled();
      for (const button of ['사진 선택', '폴더 선택', '선택 해제']) {
        const input = drop.getByRole('button', { name: button });
        await expect(input).toBeDisabled();
        await expect(input).toHaveCSS('cursor', 'not-allowed');
      }
    } finally {
      release();
    }
    const unknown = page.getByText(/검사가 시작되었는지 확인하지 못했습니다/);
    await expect(unknown).toBeVisible({ timeout: 30000 });
    await expect(page.getByText('검사를 시작하지 못했습니다.')).toHaveCount(0);
    await server.check();
    await expect(unknown).toHaveCount(0);
  });

  await test.step('선택한 서버 폴더가 없어지면 첫 폴더로 바꾸지 않는다', async () => {
    const registry = '/server/inspection-folders';
    const incoming = resolve(inspectIn(), '..', '..', 'folders-e2e', '사라질 입력');
    writeInspectionPhotos(incoming, 1, false);
    const registeredName = '사라질 입력 ' + '구분해야 하는 이름'.repeat(10) + ' 마지막';
    const folder = await call<{ id: string }>(registry, {
      method: 'POST',
      json: { name: registeredName, input: incoming },
    });
    expect(folder.status).toBeLessThan(300);
    await page.reload();
    await page.getByRole('radio', { name: '서버 폴더' }).check();
    const list = page.getByLabel('서버에 등록된 입력 폴더');
    await list.selectOption({ label: registeredName });
    const fullName = page.locator('.folder-selected');
    await expect(fullName).toBeVisible();
    await expect(fullName).toContainText(registeredName);
    expect(await fullName.evaluate((el) => el.scrollWidth <= el.clientWidth)).toBe(true);
    const start = page.getByRole('button', { name: '검사 시작', exact: true });
    await expect(start).toBeEnabled();
    expect((await call(registry + '/' + folder.body.id, { method: 'DELETE' })).status).toBeLessThan(
      300,
    );
    await start.click();
    await expect(
      page.getByText('등록 정보가 바뀌었으므로 폴더를 다시 선택하십시오.'),
    ).toBeVisible();
    await expect(list).toHaveValue('');
    await expect(fullName).toHaveCount(0);
    await expect(start).toBeDisabled();
    await expect(list.getByRole('option', { name: registeredName })).toHaveCount(0);
    await list.selectOption({ label: '라인 1 입고' });
    await expect(start).toBeEnabled();
    await expect(page.getByText('등록 정보가 바뀌었으므로 폴더를 다시 선택하십시오.')).toHaveCount(
      0,
    );
    await page.reload();
  });
  // 이 화면에는 판정 기준을 고르는 막대가 없다
  await expect(page.getByRole('slider')).toHaveCount(0);
  await page.getByRole('radio', { name: '서버 폴더' }).check();
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('라인 1 입고');
  const trial = '비운영 검사 · 현장 판정 아님';
  await expect(page.locator('.footbar')).toContainText(trial);
  await shot(page, 'inspect-1-start');
  await page.getByRole('radio', { name: '서버 폴더' }).check();
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('라인 1 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await expect(page).toHaveURL(/\/operate\/inspect\/[^/]+$/);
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
  await expect(counts).toContainText(`확인 대기 ${run.reviewCount}장`);
  await expect(counts).toContainText(`${run.counts.OK ?? 0}`);
  // 목록은 재검 → 불합격 → 합격 순서이고 번호는 서버의 사진 번호다
  const first = page.locator('table.run-table tbody tr').first();
  await expect(first).toContainText('재검');
  await expect(first).toContainText(trial);
  await expect(first.getByText(trial, { exact: true })).toHaveCSS('white-space', 'nowrap');
  await expect(page.getByText('사진을 열 수 없습니다.').first()).toBeVisible();
  // 서버가 접수 때 기록한 기준·출처·시각을 화면이 그대로 말한다
  expect(run.folder).toBe('라인 1 입고');
  expect(run.uploadedCount).toBeNull();
  expect(run.createdAt).toMatch(/^\d{4}-\d{2}-\d{2}T/);
  expect(run.policyRevision).toMatch(/^[0-9a-f]{64}$/);
  expect(run.policy).toMatchObject({ normalLabel: '양품' });
  await openFolds(page);
  await expect(
    page.getByText(/각 사진은 판정할 때의 운영 모델과 설정으로 판정합니다/),
  ).toBeVisible();
  await expect(page.getByText("서버 폴더 '라인 1 입고'").first()).toBeVisible();
  await expect(page.getByText('양품 이름표: 양품')).toBeVisible();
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
    const normalImage = page
      .getByLabel('한 장씩 확인')
      .locator('.review-image img.zs-photo')
      .first();
    await expect(normalImage).toBeVisible();
    await expect
      .poll(() => normalImage.evaluate((i: HTMLImageElement) => i.complete && i.naturalWidth > 0))
      .toBe(true);
    await page.getByLabel('한 장씩 확인').scrollIntoViewIfNeeded();
    // 분류 사진에는 테두리가 없다. O는 모델이 본 곳을 켜고 끈다.
    const map = page.getByRole('checkbox', { name: '모델이 본 곳 표시' });
    await expect(map).not.toBeChecked();
    await page.keyboard.press('?');
    await expect(page.getByRole('dialog')).toContainText('사진 보기');
    await expect(page.getByRole('dialog')).toContainText('모델 표시 숨기기·복원');
    await page.keyboard.press('Escape');
    await page.keyboard.press('o');
    await expect(map).toBeChecked();
    await page.keyboard.press('o');
    await expect(map).not.toBeChecked();
    await shot(page, 'inspect-3b-review-normal', false);
    await page.keyboard.press('Escape');
    await page.getByRole('radio', { name: /^재검·불합격/ }).check({ force: true });
  }

  // 한 장씩 확인: 재검부터. 다른 곳에서 먼저 확정되었다면 서버가 거절하고 화면은 이유를 알린 뒤 최신을 다시 읽는다.
  await page.getByRole('button', { name: '확인 시작' }).click();
  const review1 = page.getByLabel('한 장씩 확인');
  await expect(review1.getByRole('heading')).toContainText(trial);
  const selectedId = async () =>
    Number(/No\. (\d+)/.exec(await review1.getByRole('heading').innerText())?.[1]);
  const firstId = await selectedId();
  const stale = review.find((row) => row.id === firstId);
  if (!stale) throw new Error(`열린 사진 ${firstId}번이 재검 목록에 없습니다.`);
  const img = review1.locator('.review-image img.zs-photo').first();
  if (stale.name === 'broken.png') {
    // 열 수 없는 사진: 깨진 그림 없이 사진 영역에 이유만 말하고 재검 행은 그대로 남는다
    await expect(review1.getByRole('alert')).toContainText('사진을 불러오지 못했습니다.');
    await expect(review1.locator('.review-image img')).toHaveCount(0);
  } else {
    await expect(img).toBeVisible();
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
    json: { decision: 'NG' },
  });
  expect(staleDecision.status).toBe(200);
  // 화면은 확정 기록 번호 0을 들고 있다: 서버가 다른 곳의 확정을 알아보고 409로 거절한다
  // (모델이 불량으로 보았거나 판정하지 못한 사진의 합격은 한 번 더 눌러야 보낸다)
  if (stale.name === 'broken.png') {
    await review1.getByLabel('처리 불가 사유').fill('파일을 다시 받습니다.');
    await review1.getByRole('button', { name: '불합격으로 마감' }).click();
  } else {
    await expect(review1.getByRole('button', { name: '합격으로 확정', exact: true })).toBeEnabled();
    await confirmKey(page, 'p');
    if ((await page.locator('.decide-armed').count()) > 0) await confirmKey(page, 'Enter');
  }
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
    if (!target) throw new Error(`열린 사진 ${targetId}번이 확인 대기 목록에 없습니다.`);
    await expect(
      review1.getByRole('button', { name: '불합격으로 확정', exact: true }),
    ).toBeEnabled();
    await confirmKey(page, 'f');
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
      json: {
        decision: 'OK',
        revision,
        policyRevision,
      },
    });
    expect(failedOk.status).toBe(422);
    // 처리 불가 사유를 남겨 불합격으로 마감할 수 있습니다.
    const closureReason = '파일을 다시 받습니다.';
    const failedNg = await call<InspectionRow>(`${runPath}/photos/${brokenRow.id}/decision`, {
      method: 'POST',
      json: {
        decision: 'NG',
        revision,
        policyRevision,
        closureReason,
      },
    });
    expect(failedNg.status).toBe(200);
    expect(failedNg.body.closureReason).toBe(closureReason);
  }
  // 나머지를 모두 불합격으로 확정한다 (처리하지 못한 사진은 합격으로 확정할 수 없다)
  // 확정을 받을 사진이 남아 있는 동안만 누른다 (마지막 사진 뒤에는 확정을 받을 사진이 없다)
  for (let i = 0; i < pending.length + 1; i++) {
    const shown = page.locator('.review[data-confirm-photo]');
    const ready = await shown.waitFor({ timeout: 5_000 }).then(
      () => true,
      () => false,
    );
    if (!ready) break;
    await page.keyboard.press('f');
    await page.waitForTimeout(400);
  }
  await page.keyboard.press('Escape');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(
    /^(검사를 마쳤습니다|검사한 사진이 모두 불합격입니다)$/,
    { timeout: 30_000 },
  );
  const done = await api<InspectionRun>(runPath);
  expect(done.reviewCount).toBe(0);
  const decisions = (
    await api<{ items: InspectionRow[] }>(`${runPath}/photos?verdict=REVIEW&limit=100`)
  ).items;
  expect(decisions.every((r) => r.decision !== null && r.reviewer)).toBe(true);
  await shot(page, 'inspect-4-done');

  // 결과 파일(CSV): 자동 판정과 사람의 확정을 따로 담는다
  await openFolds(page);
  const [download] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('link', { name: '결과 파일(CSV) 내려받기' }).click(),
  ]);
  // 서버가 정한 이름이 쓰인다: 프로젝트_검사 시각_검사 이름_검사 결과.csv
  expect(download.suggestedFilename()).toMatch(
    /_\d{4}-\d{2}-\d{2}_\d{4}_폴더 검사 .+_검사 결과\.csv$/,
  );
  const csvPath = join(work, 'result.csv');
  await download.saveAs(csvPath);
  const csv = readFileSync(csvPath);
  expect(csv.subarray(0, 3)).toEqual(Buffer.from([0xef, 0xbb, 0xbf]));
  const lines = csv
    .toString('utf8')
    .replace(/^\uFEFF/, '')
    .trim()
    .split(/\r?\n/);
  expect(run.trial).toBe(true);
  await expect(
    page.getByRole('button', { name: '비운영 검사 보고서 · 현장 판정 아님' }),
  ).toBeVisible();
  await expect(page.locator('.outputs')).toContainText(trial);
  expect(download.suggestedFilename().startsWith(trial + '_')).toBe(true);
  // 시각 열 이름에 표시 시간대를 적는다 (저장은 UTC, 표시와 내보내기만 바꾼다)
  expect(lines[0]).toMatch(
    /^번호,사진,모델 분류,확신도,점수,자동 판정,사유,수정 판정,검토자,검토 시각,현재 판정,재검토 사유,검사 구분,당시 판정,지금 합격으로 내보내지 않는 이유,검토 시각\([A-Za-z_/+-]+\)$/,
  );
  expect(lines).toHaveLength(42);
  // 비운영 검사에는 합격 보류 사유가 없고, 마지막 열에는 같은 검토 시각을 한 번 더 적는다.
  for (const line of lines.slice(1)) {
    const cells = line.split(',');
    expect(cells.slice(-4)).toEqual([trial, '', '', cells[9]]);
  }
  expect(lines.find((l) => l.includes('broken.png'))).toContain('사진을 열 수 없습니다.');

  // 판정별 폴더로 복사: 보관 폴더에 새 하위 폴더가 생기고 합격·불합격·재검으로 나뉜다
  await page.getByLabel('판정별 복사 폴더').selectOption('검사 보관');
  await page.getByRole('button', { name: '복사', exact: true }).click();
  const copyLine = page.getByRole('status').filter({ hasText: '판정별 복사를 마쳤습니다' });
  await expect(copyLine).toContainText('모두 41장');
  await expect(copyLine).not.toContainText(/[0-9a-f]{32}/);
  // 등록한 결과 폴더에는 서버가 넣은 확인 파일이 함께 있다
  const written = readdirSync(inspectOut()).filter((d) => !d.startsWith('.'));
  expect(written).toContain('modu-vision-folder.txt');
  const snapshots = written.filter((d) => d !== 'modu-vision-folder.txt');
  expect(snapshots).toHaveLength(1);
  // 사람이 여는 폴더: 프로젝트_검사 시각_검사 이름_복사 시각 (32자 식별자가 아니다)
  expect(snapshots[0]).toMatch(
    /_\d{4}-\d{2}-\d{2}_\d{4}_폴더 검사 .+_복사 \d{4}-\d{2}-\d{2}_\d{6}$/,
  );
  await expect(copyLine).toContainText(snapshots[0] as string);
  const folders = readdirSync(join(inspectOut(), snapshots[0] as string));
  // 확정한 판정대로 합격·불합격·재검 폴더로 나뉜다 (남은 재검은 모두 불합격으로 확정했다)
  expect(folders.length).toBeGreaterThan(0);
  expect(folders.every((f) => ['합격', '불합격', '재검'].includes(f))).toBe(true);
  expect(folders).not.toContain('재검');
  const copied = folders.flatMap((f) => readdirSync(join(inspectOut(), snapshots[0] as string, f)));
  expect(copied).toHaveLength(41);
  expect(snapshots[0]?.startsWith(trial + '_')).toBe(true);
  expect(copied.every((photo) => photo.startsWith(trial + '_'))).toBe(true);

  // 검사 기록: 돌아가면 이 검사가 남아 있다
  await page.getByRole('button', { name: '검사 목록', exact: true }).click();
  await expect(page.getByRole('heading', { name: '검사 기록' })).toBeVisible();
  await expect(page.locator('.inspector-runs tbody tr')).toHaveCount(1);

  // 중지: 사진이 많은 폴더를 검사하다 멈추면 처리한 사진까지만 남는다
  writeInspectionPhotos(inspectIn(), 1500, false);
  await page.getByRole('radio', { name: '서버 폴더' }).check();
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('라인 1 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await expect(page).toHaveURL(/\/operate\/inspect\/[^/]+$/);
  const runId2 = /inspect\/([^/]+)$/.exec(page.url())?.[1] as string;
  await page.getByRole('button', { name: '검사 중지' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '중지', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toContainText('검사를 중지했', {
    timeout: 60_000,
  });
  expect(await page.locator('.toast').allTextContents()).not.toContain(
    '진행 중인 사진 한 장까지 기록한 뒤 멈춥니다.',
  );
  const stopped = await api<InspectionRun>(`/projects/${projectId}/inspections/${runId2}`);
  expect(stopped.state).toBe('aborted');
  expect(stopped.processed).toBeLessThan(stopped.total);
  await expect(page.getByText(/처리하지 못한 사진 [\d,]+장/).first()).toBeVisible();
  await expect(page.getByText(/판정과 재검 목록에 포함되지 않습니다/)).toBeVisible();
  await expect(page.locator('.run-counts b').last()).toHaveText(
    (stopped.total - stopped.processed).toLocaleString('ko-KR'),
  );
  if (stopped.reviewCount === 0)
    await expect(page.getByRole('button', { name: '확인 시작', exact: true })).toHaveCount(0);
  await shot(page, 'inspect-5-stopped');
  await openFolds(page);
  const omitted = (stopped.total - stopped.processed).toLocaleString('ko-KR');
  await expect(page.locator('.run-files')).toContainText(`미처리 ${omitted}장`);
  const [partialCsv] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('link', { name: '결과 파일(CSV) 내려받기' }).click(),
  ]);
  expect(partialCsv.suggestedFilename()).toContain(`${trial}_미처리 ${omitted}장_`);
  await page.getByRole('button', { name: '검사 목록', exact: true }).click();
  const stoppedRow = page
    .locator('.inspector-runs tbody tr')
    .filter({ hasText: `검사 번호 ${runId2.slice(0, 6)}` });
  await expect(stoppedRow).toContainText(`처리하지 못한 사진 ${omitted}장`);
  // 합격, 불합격, 재검 장수는 서버의 검사 요약과 같다
  await expect(stoppedRow.locator('td.num').last()).toHaveText(
    stopped.reviewCount.toLocaleString('ko-KR'),
  );

  // 모델 패키지: 서버가 만든 zip을 내려받고, 화면의 내용·규격·이용 안내가 zip 안의 파일과 같다
  await page.goto(`/p/${projectId}/operate/model/package`);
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
    trial: boolean;
    trialNotice: string;
    input_size: [number, number];
    classes: string[];
    policy: { threshold: number; defectThreshold: number; normal: string[] };
  };
  expect(meta.modelId).toBe(modelId);
  expect(meta.trial).toBe(true);
  expect(meta.trialNotice).toBe(trial);
  expect(await text('README.txt')).toContain(trial);
  expect(await text('README.txt')).toContain('패키지를 만들 때의 판정 기준');
  expect(meta.policy.normal.length).toBeGreaterThan(0);
  await expect(page.locator('.package-ready')).toContainText(
    `양품 종류는 ‘${meta.policy.normal.join('’, ‘')}’입니다.`,
  );
  await expect(page.locator('.package-ready')).toContainText('‘다시 만들기’를 누르십시오.');
  await expect(page.locator('.package-ready')).toContainText(trial);
  await expect(page.locator('.package-ready')).toContainText('출하 근거로 사용하지 마십시오.');
  expect(meta).not.toHaveProperty('training_provenance.team_data');
  expect(meta).not.toHaveProperty('training_provenance.version_dir');
  expect(zipDownload.suggestedFilename()).toBe(
    `model-${modelId.replace(/^job_/, '').slice(0, 6)}.zip`,
  );
  const table = page.getByRole('table', { name: '패키지에 들어 있는 파일' });
  for (const n of names) await expect(table).toContainText(n);
  expect(names).toContain('photo_format.py');
  const photoFormat = '사진의 밝기 단계와 장수 확인';
  expect(await text('README.txt')).toContain(photoFormat);
  await expect(table.getByRole('row').filter({ hasText: 'photo_format.py' })).toContainText(
    photoFormat,
  );
  await expect(page.getByText(`${meta.input_size[0]} × ${meta.input_size[1]} 픽셀`)).toBeVisible();
  await expect(
    page.getByText(`${Math.round(meta.policy.threshold * 10000) / 100}% (패키지를 만들 때의 값)`),
  ).toBeVisible();
  await expect(page.getByTestId('package-contract')).toContainText('양품 확신도 기준');
  await expect(page.getByTestId('package-contract')).toContainText(
    `${Math.round(meta.policy.defectThreshold * 10000) / 100}% 이상이면 불합격 후보`,
  );
  await expect(table).not.toContainText('기타');
  await expect(page.locator('.package-steps code')).toHaveText([
    'python -m pip install -r requirements.txt',
    'python predict.py photo.jpg',
  ]);
  const licence = (await text('LICENCE.txt')).trim();
  expect((await page.locator('pre.licence').innerText()).trim()).toBe(licence);
  await expect(page.getByText(/이용 허락을 뜻하지 않습니다/)).toBeVisible();
  await shot(page, 'package-2-ready');
  expect(existsSync(zipPath)).toBe(true);

  expect(errors).toEqual([]);
});
