import { mkdirSync, mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { expect, test, type Page } from '@playwright/test';
import type { ModelList } from '../src/api/training';
import type { ModelTimingStatus, TrainingCurves } from '../src/api/trainingInsight';
import { colourImage, writeFolder } from './images';
import { answerNormal, confirmScratchStart, resultWhileMoving } from './site-helpers';

/**
 * 진짜 백엔드의 학습 곡선과 한 장 처리 시간 (경쟁 제품 비교 b6·a5).
 * - 자동 학습(빠른 분류)은 회차 없이 한 번에 맞추므로 곡선 대신 그 까닭을 말한다.
 * - 고급 설정으로 회차를 거듭한 학습은 회차별 학습 손실과 검증한 회차의 점수를 남기고, 화면을 다시 읽어도 남아 있다.
 * - 학습이 끝나면 서버가 처리 시간을 재어 모델에 남기고, 화면은 늘 잰 장치와 사진 크기를 함께 보인다.
 * 사진은 모두 시험이 만든 합성 PNG다.
 */
const CAPTURE = process.env.MV_CAPTURE_DIR;
const backend = () => process.env.MV_E2E_BACKEND_URL as string;
const token = () => process.env.MV_E2E_BACKEND_TOKEN as string;

const api = async <T>(path: string): Promise<T> => {
  const res = await fetch(`${backend()}/api/v2${path}`, { headers: { 'X-Vision-Token': token() } });
  if (!res.ok) throw new Error(`${path} → ${res.status}`);
  return (await res.json()) as T;
};

const shot = async (page: Page, name: string) => {
  if (!CAPTURE) return;
  mkdirSync(CAPTURE, { recursive: true });
  for (const scheme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.screenshot({ path: join(CAPTURE, `http-${name}-${scheme}.png`), fullPage: true });
  }
  await page.emulateMedia({ colorScheme: 'light' });
};

/** 사전 학습 파일 없이 사진 20장으로 배우는 데 필요한 회차. 회차가 적으면 남길 회차가 없어 실패로 끝난다. */
const ROUNDS = 60;
const ko = (n: number) => n.toLocaleString('ko-KR');

let work: string;
test.beforeAll(() => {
  work = mkdtempSync(join(tmpdir(), 'mv-web-http-curves-'));
});
test.afterAll(() => rmSync(work, { recursive: true, force: true }));

test.use({ actionTimeout: 90_000 });

test('학습 곡선은 끝난 뒤에도 남고, 처리 시간은 잰 장치·사진 크기와 함께 모델 목록·패키지 화면에 보인다', async ({
  page,
}) => {
  test.setTimeout(3_360_000);
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await page.setViewportSize({ width: 1366, height: 900 });
  const main = page.locator('#main');

  await page.goto('/');
  await page.locator('.taskcard').getByText('양품/불량 분류', { exact: true }).click();
  await page.getByLabel('프로젝트 이름').fill('e2e 학습 곡선');
  await main.getByRole('button', { name: '프로젝트 만들기', exact: true }).click();
  await expect(page).toHaveURL(/\/p\/[^/]+\/data$/);
  const projectId = /\/p\/([^/]+)\//.exec(page.url())?.[1] as string;
  const chooser = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: '폴더 선택' }).click();
  await (await chooser).setFiles(writeFolder(work, 10, ['정상', '불량'], false, 410, colourImage));
  await expect(page.getByText(/사진 20장을 가져왔습니다/)).toBeVisible({ timeout: 60_000 });
  await answerNormal(page, '정상');
  await expect(page.getByLabel('양품 이름표', { exact: true })).toHaveValue('정상');
  await page.getByRole('button', { name: /다음: 학습/ }).click();
  expect(await api(`/projects/${projectId}`)).toMatchObject({ normalLabel: '정상' });
  await confirmScratchStart(page);
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await resultWhileMoving(page, 240_000);
  await expect(page).toHaveURL(/\/result$/);

  // 1) 자동 학습(빠른 분류): 회차가 없다고 말한다
  await page.goto(`/p/${projectId}/train`);
  const none = main.locator('details.curves-panel');
  await none.getByText('학습 곡선 · 최근 학습에는 없음', { exact: true }).click();
  await expect(none.getByLabel('볼 학습')).toContainText('자동 학습 · 완료');
  await expect(none.getByText(/한 번에 맞추는 방식이어서 회차별 곡선이 없습니다/)).toBeVisible();

  await expect(none).not.toContainText('모델 목록의 검증 칸');
  const savedValidation = none.locator('details').filter({ hasText: '저장된 검증 결과 보기' });
  // 학습 화면이 먼저 청한 모델 목록을 함께 받을 수 있다. 첫 답을 보고 접은 뒤 새 요청을 거절한다.
  const toggle = savedValidation.locator('summary');
  const metrics = savedValidation.getByText(/검증 [0-9]+장/);
  await toggle.click();
  await expect(metrics).toBeVisible();
  await toggle.click();
  await expect(metrics).toHaveCount(0);
  const modelRoute = '**/projects/' + projectId + '/models*';
  let refused = false;
  await page.route(modelRoute, (route) => {
    refused = true;
    return route.abort();
  });
  await toggle.click();
  await expect(savedValidation.getByRole('alert')).toBeVisible();
  expect(refused).toBe(true);
  await expect(metrics).toHaveCount(0);
  await page.unroute(modelRoute);
  await savedValidation.getByRole('button', { name: '다시 시도' }).click();
  const candidates = (await api<ModelList>(`/projects/${projectId}/models`)).items;
  const selected = none.getByRole('combobox', { name: '후보' });
  const jobId = (await selected.count()) ? await selected.inputValue() : candidates[0]?.id;
  const validation = candidates.find((m) => m.id === jobId)?.metrics.val;
  expect(validation?.total).toBeGreaterThan(0);
  expect(validation?.missed).not.toBeNull();
  await expect(savedValidation).toContainText(`검증 ${ko(validation!.total!)}장`);
  await expect(savedValidation).toContainText(`놓친 불량 ${ko(validation!.missed!)}장`);
  await expect(savedValidation).toContainText(
    '같은 사진을 놓친 불량과 재검에 함께 셀 수 있습니다.',
  );
  await expect(savedValidation).toContainText('시험 사진이나 현장 검사 결과와 다를 수 있습니다.');

  const card = main
    .locator('.curves-panel')
    .filter({ has: page.getByRole('heading', { name: '학습 곡선' }) });
  // 2) 고급 설정으로 여러 회차 학습: 회차마다 손실과 검증 점수, 검증 사진 판정
  await page.goto(`/p/${projectId}/train/advanced/settings`);
  await confirmScratchStart(page);
  await main.locator('.model-card[title*="efficientnet_b0"]').click();
  await main.getByText('학습 설정 바꾸기').click();
  await main.getByLabel('최대 회차').fill(String(ROUNDS));
  await main.getByLabel('개선 없이 기다릴 회차').fill('50');
  await main.getByLabel('학습률').fill('0.01');
  await main.getByLabel('입력 크기', { exact: true }).selectOption('128');
  await main.getByLabel('한 번에 보는 사진 수').fill('4');
  await main.getByRole('button', { name: '이 설정으로 학습' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('모델 학습 중');
  await resultWhileMoving(page, 480_000);
  await expect(page).toHaveURL(/\/result$/);
  const models = (await api<ModelList>(`/projects/${projectId}/models`)).items;
  const trained = models[0]?.id as string; // 최신 순
  const curves = await api<TrainingCurves>(`/projects/${projectId}/trainings/${trained}/curves`);
  const series = curves.series[0];
  expect(series).toMatchObject({ method: 'epochs', state: 'done', totalEpochs: ROUNDS });
  expect(series?.points.map((p) => p.epoch)).toEqual(
    Array.from({ length: ROUNDS }, (_, i) => i + 1),
  );
  expect(series?.points.every((p) => typeof p.trainLoss === 'number')).toBe(true);
  // 검증한 회차에는 엔진의 검증 점수와 검증 사진 판정 수가 함께 있다 (엔진은 몇 회차마다만 검증할 수 있다)
  const validated = series?.points.filter((p) => typeof p.missed === 'number') ?? [];
  expect(validated.length).toBeGreaterThan(0);
  expect(validated.every((p) => typeof p.accuracy === 'number')).toBe(true);
  expect(validated.at(-1)?.epoch).toBe(ROUNDS);

  await page.goto(`/p/${projectId}/train`);
  await expect(card.getByLabel('볼 학습')).toContainText('고급 설정 학습 · 완료');
  await expect(card.getByTestId('curve-progress')).toHaveText(`${ROUNDS}회 중 ${ROUNDS}회 기록`);
  await expect(card.getByRole('slider', { name: /검증 점수 그림/ })).toBeVisible();
  await expect(card.getByRole('slider', { name: /검증 사진 판정 그림/ })).toBeVisible();
  if (validated.length < ROUNDS)
    await expect(
      card.getByText(
        `학습 ${ROUNDS}회 중 ${validated.length}번 검증했습니다. 마지막 검증은 ${ROUNDS}회차입니다.`,
        { exact: false },
      ),
    ).toBeVisible();
  await expect(
    card.getByText(
      `${ROUNDS}회차에는 불량 3장과 양품 3장으로 검증했습니다. 오분류는 판정 기준을 적용하기 전, 확신도가 가장 높은 이름표로 집계합니다.`,
      { exact: true },
    ),
  ).toBeVisible();
  const definitions = card.locator('details').filter({ hasText: '검증 점수 읽는 법' });
  await definitions.locator('summary').click();
  await expect(definitions).toContainText('이름표를 맞힌 사진의 비율');
  await expect(definitions).not.toContainText('mAP');
  await expect(definitions).toContainText('놓친 불량');
  await definitions.locator('summary').click();
  const loss = card.getByRole('slider', { name: /손실 그림/ });
  await loss.focus();
  await page.keyboard.press('Home');
  await expect(loss).toHaveAttribute('aria-valuetext', /^1회차 · 학습 손실 [\d.]+/);
  await card.getByText('회차별 값을 표로 보기').first().click();
  await expect(card.locator('.cc-table').first().locator('tbody tr')).toHaveCount(ROUNDS);
  await shot(page, 'curves-finished');
  // 다시 읽어도 그대로 (서버가 보관한 기록)
  await page.reload();
  await expect(card.getByTestId('curve-progress')).toHaveText(`${ROUNDS}회 중 ${ROUNDS}회 기록`);

  // 3) 처리 시간: 학습이 끝나면 서버가 재어 둔다
  await expect
    .poll(
      async () =>
        (await api<ModelTimingStatus>(`/projects/${projectId}/models/${trained}/timing`)).timing
          ?.photos ?? 0,
      { timeout: 120_000 },
    )
    .toBeGreaterThan(0);
  const timing = (await api<ModelTimingStatus>(`/projects/${projectId}/models/${trained}/timing`))
    .timing!;
  expect(timing.source).toBe('measurement');
  expect(timing.medianMs).toBeGreaterThan(0);
  expect(timing.device.kind).toMatch(/^(cpu|gpu)$/);
  const photo = `사진 ${ko(timing.photoSize.width)}×${ko(timing.photoSize.height)}`;

  await page.goto(`/p/${projectId}/operate/model`);
  const table = page.getByRole('table', { name: '완료한 모델' });
  const row = table.locator('tbody tr').first();
  await row.getByRole('button', { name: '평가·설정 보기' }).click();
  const facts = main.getByTestId('model-timing');
  await expect(facts).toContainText(' ms');
  await expect(facts).toContainText(photo.replace('사진 ', ''));
  await expect(facts).toContainText(timing.device.kind === 'gpu' ? 'GPU' : 'CPU');
  await expect(facts).toContainText(
    `${ko(timing.photos)}장 (준비 판정 ${ko(timing.warmup)}장 제외)`,
  );
  await facts.getByRole('button', { name: '다시 측정' }).click();
  await expect(page.getByText('처리 시간을 다시 쟀습니다.')).toBeVisible({ timeout: 60_000 });
  await main.getByText('이 모델의 학습 곡선').first().click();
  await expect(main.getByTestId('curve-progress').first()).toHaveText(
    `${ROUNDS}회 중 ${ROUNDS}회 기록`,
  );
  await shot(page, 'model-timing');

  // 4) 패키지 화면: 운영 모델을 지정하지 않았으면 최근 모델의 패키지를 만든다
  await page.goto(`/p/${projectId}/operate/model/package`);
  await page.getByRole('button', { name: '패키지 만들기' }).click();
  const pkg = main.getByTestId('model-timing');
  await expect(pkg.getByRole('heading', { level: 2, name: '한 장 처리 시간' })).toBeVisible({
    timeout: 120_000,
  });
  await expect(pkg).toContainText('이 패키지를 만든 모델을 이 서버에서 잰 값입니다.');
  await expect(pkg.locator('dd').first()).toContainText(' ms');
  await shot(page, 'package-timing');
  expect(errors).toEqual([]);
});
