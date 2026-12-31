import { mkdirSync, mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { expect, test, type Page } from '@playwright/test';
import type { ModelComparison, ModelList, SearchJob } from '../src/api/training';
import { colourImage, writeFolder } from './images';
import { designate } from '../e2e/designate';
import {
  answerNormal,
  confirmScratchStart,
  resultWhileMoving,
  untilWhileMoving,
} from './site-helpers';
import { reviewText } from '../src/domain/reviewCount';

/**
 * 진짜 백엔드로 걷는 고급 학습: 카탈로그, 고급 설정으로 학습, 이어 학습과 서버의 거절 이유, 모델 목록·기록된 설정·비교,
 * 사용할 모델 지정, 후보 시험(진행, 새로 고침 뒤 복구, 중지). 사진은 모두 시험이 만든 합성 PNG다.
 * (GPU 메모리 거절은 CUDA에서만 일어나서 이 CPU 서버에서는 가짜 어댑터 시험이 확인한다.)
 */
const CAPTURE = process.env.MV_CAPTURE_DIR;
const backend = () => process.env.MV_E2E_BACKEND_URL as string;
const token = () => process.env.MV_E2E_BACKEND_TOKEN as string;

const api = async <T>(path: string): Promise<T> => {
  const res = await fetch(`${backend()}/api/v2${path}`, { headers: { 'X-Vision-Token': token() } });
  if (!res.ok) throw new Error(`${path} → ${res.status}`);
  return (await res.json()) as T;
};

const shot = async (page: Page, name: string, fullPage = true) => {
  if (!CAPTURE) return;
  mkdirSync(CAPTURE, { recursive: true });
  if (fullPage) await page.evaluate(() => window.scrollTo(0, 0));
  for (const scheme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.screenshot({
      path: join(CAPTURE, `http-${name}-${scheme}.png`),
      fullPage,
      animations: 'disabled',
    });
  }
  await page.emulateMedia({ colorScheme: 'light' });
};

let work: string;
test.beforeAll(() => {
  work = mkdtempSync(join(tmpdir(), 'mv-web-http-train-'));
});
test.afterAll(() => rmSync(work, { recursive: true, force: true }));

test.use({ actionTimeout: 90_000 });

const advanced = (page: Page) => page.locator('#main');

test('고급 학습: 설정으로 학습하고, 이어 학습의 거절 이유를 보며, 모델을 비교·지정하고, 후보 시험을 복구·중지한다', async ({
  page,
}) => {
  // 기본·고급·이어 학습과 후보 시험이 각각 진행되는 동안 허용하는 시간에 화면 검증 시간을 더합니다.
  test.setTimeout(4 * 4 * 600_000 + 600_000);
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));

  // 기본 버튼으로 첫 모델 (정상/불량)
  await page.goto('/');
  await page.locator('.taskcard').getByText('양품/불량 분류', { exact: true }).click();
  await page.getByLabel('프로젝트 이름').fill('e2e 고급 학습 (여러 후보)');
  await page.locator('#main').getByRole('button', { name: '프로젝트 만들기', exact: true }).click();
  await expect(page).toHaveURL(/\/p\/[^/]+\/data$/);
  const projectId = /\/p\/([^/]+)\//.exec(page.url())?.[1] as string;
  const chooser = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: '폴더 선택' }).click();
  await (await chooser).setFiles(writeFolder(work, 160, ['정상', '불량'], false, 100, colourImage));
  await expect(page.getByText(/사진 320장을 가져왔습니다/)).toBeVisible({ timeout: 120_000 });
  await answerNormal(page, '정상');
  await page.getByRole('button', { name: /다음: 학습/ }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('학습 시작');
  // 기본 버튼은 그대로이고 권장 표시가 보인다
  await expect(page.getByRole('button', { name: '학습 시작', exact: true })).toBeEnabled();
  await confirmScratchStart(page);
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await resultWhileMoving(page, 600_000);
  await expect(page).toHaveURL(/\/result$/);
  const first = (await api<ModelList>(`/projects/${projectId}/models`)).items;
  const project = await api<{ latestSearchId: string; latestModelId: string }>(
    `/projects/${projectId}`,
  );
  const initialSearch = await api<SearchJob>(
    `/projects/${projectId}/jobs/${project.latestSearchId}`,
  );
  expect(initialSearch).toMatchObject({ automatic: true, state: 'done', maxRuns: 2 });
  expect(initialSearch.candidates.map((c) => c.error ?? c.state)).toEqual(['done', 'done']);
  expect(first.map((m) => m.id).sort()).toEqual(
    initialSearch.candidates.map((c) => c.jobId).sort(),
  );
  expect(first).toHaveLength(2);
  const older = project.latestModelId;
  expect(older).toBe(initialSearch.selectedModelId);
  await expect(
    page.getByText('운영 모델이 없어 자동 학습에서 선택한 모델을 표시합니다.'),
  ).toBeVisible();
  await page.goto(`/p/${projectId}/operate/model`);
  const candidates = advanced(page).locator('table.model-table tbody tr');
  await expect(candidates).toHaveCount(2);
  await expect(candidates.getByText('후보', { exact: true })).toHaveCount(2);
  // 후보 시험이 고른 모델도 저절로 운영 모델이 되지 않는다: 자동 학습에서 선택한 모델로 표시한다
  await expect(candidates.getByText('운영 중', { exact: true })).toHaveCount(0);
  await expect(candidates.nth(first.findIndex((m) => m.id === older))).toContainText(
    '자동 학습에서 선택',
  );
  await expect(candidates.getByText('최근 학습')).toHaveCount(0);
  const hideCandidates = page.getByRole('checkbox', { name: /다른 후보 숨기기/ });
  const reveal = page.getByText(
    '‘다른 후보 숨기기’를 해제하면 같은 기호의 모델을 비교할 수 있습니다.',
  );
  await expect(reveal).toHaveCount(0);
  await hideCandidates.check();
  await expect(candidates).toHaveCount(1);
  await expect(reveal).toBeVisible();
  await expect(candidates).toContainText([`번호 ${older.replace(/^job_/, '').slice(0, 6)}`]);
  await page.reload();
  await expect(hideCandidates).toBeChecked();
  await hideCandidates.uncheck();
  await expect(candidates).toHaveCount(2);
  await expect(reveal).toHaveCount(0);

  // 카탈로그를 서버가 준 그대로 그린다 (모델 수·이름·범위)
  await page.goto(`/p/${projectId}/train/advanced/settings`);
  await confirmScratchStart(page);
  const catalogue = await api<{
    default: string;
    models: { model: string; ranges: Record<string, number[]>; pretrainedChoices: boolean[] }[];
  }>(`/projects/${projectId}/training/catalogue`);
  const cards = advanced(page).locator('.model-card');
  await expect(cards).toHaveCount(catalogue.models.length);
  await expect(cards.getByText('기본', { exact: true })).toHaveCount(1);
  const fast = cards.filter({ has: page.getByText('빠른 분류', { exact: true }) });
  await fast.click();
  await expect(advanced(page).getByText('선택한 모델 · 빠른 분류')).toBeVisible();
  await expect(advanced(page).getByText('이 모델은 학습 설정이 고정되어 있습니다.')).toBeVisible();
  await expect(advanced(page).getByText('학습 설정 바꾸기')).toHaveCount(0);
  await advanced(page).getByText('이전 모델에서 이어 학습').click();
  await expect(
    advanced(page).getByText(/선택한 모델은 이어 학습을 지원하지 않습니다/),
  ).toBeVisible();
  await expect(advanced(page).getByLabel('이어 학습할 모델')).toHaveCount(0);
  await advanced(page).getByText('이전 모델에서 이어 학습').click();
  const efficientNet = advanced(page).locator('.model-card[title*="efficientnet_b0"]');
  await efficientNet.click();
  await expect(advanced(page).getByText('선택한 모델 · 분류 경량형')).toBeVisible();
  // 자동 학습이 후보를 비교할 때 이 모델의 처리 시간을 쟀다: 카드는 서버의 기록과 같은 값을 보인다
  const { measuredTimes } = await api<{ measuredTimes: Record<string, { medianMs: number }> }>(
    `/projects/${projectId}/training/estimate?measuredTimes=true`,
  );
  expect(measuredTimes.efficientnet_b0).toBeDefined();
  const median = measuredTimes.efficientnet_b0!.medianMs.toLocaleString('ko-KR', {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  });
  await expect(efficientNet).toContainText(`이 서버에서 측정한 판정 시간 ${median} ms/장`);
  await expect(efficientNet).toContainText('사전 학습 파일 사용 시');
  await expect(efficientNet).toContainText('가중치 허락 확인 필요');
  const choices = catalogue.models.find((m) => m.model === 'efficientnet_b0')?.pretrainedChoices;
  if (!choices?.includes(true))
    await expect(advanced(page)).toContainText(
      '현재 설정에서는 이 모델에 사전 학습 가중치를 사용하지 않습니다.',
    );
  const pauseCheck = async () => {
    let resume!: () => void;
    const gate = new Promise<void>((resolve) => {
      resume = resolve;
    });
    await page.route(
      '**/training/preflight',
      async (route) => {
        await gate;
        await route.continue();
      },
      { times: 1 },
    );
    return resume;
  };
  const check = advanced(page).getByRole('button', { name: '시작 전 점검', exact: true });
  const clear = advanced(page).getByRole('button', { name: '설정 비우기' });
  const train = advanced(page).getByRole('button', { name: '이 설정으로 학습', exact: true });
  const checked = advanced(page).getByText('시작 전 점검 결과');
  // 점검만 요청했다. 학습 시작처럼 표시하지 않고, 모델 교체·초기화 뒤에는 이전 결과를 숨긴다.
  const finishCheck = await pauseCheck();
  try {
    await check.click();
    await expect(
      advanced(page).getByRole('button', { name: '서버가 점검하는 중…' }),
    ).toBeDisabled();
    await expect(train).toBeDisabled();
    await expect(clear).toBeEnabled();
  } finally {
    finishCheck();
  }
  await expect(checked).toBeVisible();
  await clear.click();
  await expect(checked).toHaveCount(0);
  await check.click();
  await expect(checked).toBeVisible();
  await efficientNet.click();
  await expect(checked).toHaveCount(0);
  // 이용 허락 경고는 구역에 한 번이고, 모델마다는 상태 표시만 있다
  await expect(advanced(page).getByText(/이용 허락이 확정되지 않았습니다/)).toHaveCount(1);
  await expect(advanced(page).getByText('가중치 허락 확인 필요').first()).toBeVisible();
  await advanced(page).getByText('학습 설정 바꾸기').click();
  const epochs = catalogue.models.find((m) => m.model === 'efficientnet_b0')?.ranges
    .epochs as number[];
  await expect(advanced(page).getByText(`허용 범위 ${epochs[0]} ~ ${epochs[1]}`)).toBeVisible();
  await shot(page, 'train-1-advanced');

  // 고급 설정으로 학습: 서버가 기록한 설정이 화면에서 고른 값과 같다
  await advanced(page).getByLabel('최대 회차').fill('5');
  await advanced(page).getByLabel('입력 크기', { exact: true }).selectOption('128');
  await advanced(page).getByLabel('한 번에 보는 사진 수').fill('4');
  await advanced(page).getByLabel('사진 변형(증강)').selectOption('none');
  // 시작 요청은 점검부터 접수까지 입력을 고정한다.
  const finishStart = await pauseCheck();
  try {
    await train.click();
    await expect(advanced(page).getByRole('button', { name: '학습 전 점검 중…' })).toBeDisabled();
    await expect(check).toBeDisabled();
    await expect(clear).toBeDisabled();
    await expect(advanced(page).getByLabel('최대 회차')).toBeDisabled();
    await expect(cards.first().getByRole('radio')).toBeDisabled();
  } finally {
    finishStart();
  }
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('모델 학습 중');
  await resultWhileMoving(page, 600_000);
  await expect(page).toHaveURL(/\/result$/);
  const second = (await api<ModelList>(`/projects/${projectId}/models`)).items;
  expect(second).toHaveLength(first.length + 1);
  const advancedModel = second[0]?.id as string; // 최신 순
  const recorded = await api<{
    trainingOptions: Record<string, unknown>;
    splitCounts: Record<string, number>;
  }>(`/projects/${projectId}/models/${advancedModel}/results`);
  expect(recorded.trainingOptions).toMatchObject({
    epochs: 5,
    inputSize: 128,
    batchSize: 4,
    augmentation: 'none',
  });

  // 모델 목록: 최신 순, 같은 분할 기호, 기록된 설정
  await page.goto(`/p/${projectId}/operate/model`);
  const rows = advanced(page).locator('table.model-table tbody tr');
  await expect(rows).toHaveCount(second.length);
  const originalRow = rows.nth(second.findIndex((m) => m.id === older));
  await expect(rows.first()).toContainText('묶음 A');
  await expect(originalRow).toContainText('묶음 A');
  await advanced(page).getByRole('button', { name: '평가·설정 보기' }).first().click();
  const recordedBox = advanced(page).locator('.recorded');
  await expect(recordedBox).toContainText('최대 회차');
  await expect(recordedBox).toContainText('5');
  await expect(recordedBox).toContainText(`학습 ${recorded.splitCounts.train}장`);
  // 자동 학습에서 고른 후보의 설정도 다시 열 수 있다.
  await advanced(page).getByRole('button', { name: '평가·설정 접기' }).click();
  await originalRow.getByRole('button', { name: '평가·설정 보기' }).click();
  await expect(advanced(page).locator('.recorded').first()).toBeVisible();

  await originalRow.getByRole('button', { name: '평가·설정 접기' }).click();

  // 비교: 미검을 첫 칸으로, 검증/시험 숫자 구분, 서버 숫자와 같다
  await advanced(page)
    .getByRole('checkbox', { name: /비교에 넣기/ })
    .nth(0)
    .check();
  await originalRow.getByRole('checkbox', { name: /비교에 넣기/ }).check();
  let refreshed = false;
  page.on('response', (response) => {
    if (
      response.url().endsWith(`/projects/${projectId}/models`) &&
      response.request().method() === 'GET' &&
      response.ok()
    )
      refreshed = true;
  });
  const compared = page.waitForResponse((r) => r.url().endsWith('/models/compare'));
  await advanced(page).getByRole('button', { name: '선택한 모델 비교' }).click();
  const cmp = (await (await compared).json()) as ModelComparison;
  const table = advanced(page).getByRole('table', { name: '모델별 비교' });
  await expect(table).toBeVisible({ timeout: 120_000 });
  await expect(advanced(page)).toContainText(
    cmp.usedForSelection
      ? '검증 사진 기준 (모델을 고르는 데 쓰인 숫자)'
      : '시험 사진 기준 (모델을 고르는 데 쓰지 않은 숫자)',
  );
  expect(cmp.models).toHaveLength(2);
  // 비교 중 얻은 처리 시간은 이전 측정 기록이 없는 모델에 한해 저장된다.
  if (cmp.models.some((m) => m.timing)) {
    await expect.poll(() => refreshed).toBe(true);
    const updated = await api<ModelList>(`/projects/${projectId}/models`);
    for (const m of cmp.models.filter((m) => m.timing)) {
      const item = updated.items.find((i) => i.id === m.modelId);
      expect(item?.timing?.photos).toBeGreaterThan(0);
    }
  }
  for (const m of cmp.models)
    await expect(
      table.locator('tbody tr', { hasText: `번호 ${m.modelId.replace(/^job_/, '').slice(0, 6)}` }),
    ).toContainText(String(m.review));
  for (const m of cmp.models) {
    const row = table.locator('tbody tr', {
      hasText: `번호 ${m.modelId.replace(/^job_/, '').slice(0, 6)}`,
    });
    await expect(row).toContainText(
      m.timing ? '이 비교에서 측정' : '이 비교의 처리 시간 기록 없음',
    );
  }
  await shot(page, 'train-2-models');

  // 운영 모델 지정: 확인 창을 거쳐 서버에 기록되고 결과·검사가 그 모델을 쓴다
  await designate(page, originalRow.getByRole('button', { name: '운영 모델로 지정…' }));
  await expect(page.getByText('운영 모델을 지정했습니다.', { exact: false })).toBeVisible();
  expect((await api<{ activeModelId: string }>(`/projects/${projectId}`)).activeModelId).toBe(
    older,
  );
  await page.reload();
  await hideCandidates.check();
  const operating = page.locator('table.model-table tr.in-use');
  await expect(operating).toHaveCount(1);
  await expect(operating).toContainText(`번호 ${older.replace(/^job_/, '').slice(0, 6)}`);
  await expect(operating).toContainText('운영 중');
  await expect(operating.getByText('후보', { exact: true })).toHaveCount(0);
  // 운영 모델과 새 학습 모델이 다르면 학습에서 두 모델을 함께 연다.
  await page
    .getByRole('navigation', { name: /단계/ })
    .getByRole('button', { name: '학습', exact: true })
    .click();
  await expect(page.getByRole('button', { name: '새 모델 결과 보기' })).toBeVisible();
  await page.getByRole('button', { name: '학습 모델 비교' }).click();
  await expect(operating.getByRole('checkbox')).toBeChecked();
  await expect(
    rows.nth(second.findIndex((m) => m.id === advancedModel)).getByRole('checkbox'),
  ).toBeChecked();
  await expect(page.getByRole('button', { name: '선택한 모델 비교' })).toBeEnabled();
  await page.goto(`/p/${projectId}/result`);
  await expect(page.locator('.result-title')).toContainText('운영 중');
  // 새 모델을 권하는 동안 결과 화면은 운영 모델로 도는 검사를 지정 옆에 두지 않는다. 검사는 운영 현황에서 시작한다.
  const useActions = page.locator('.usebar');
  await expect(useActions.getByRole('button', { name: '운영 모델로 지정…' })).toBeVisible();
  await expect(useActions.getByRole('button', { name: '폴더 검사 시작' })).toHaveCount(0);
  await page
    .getByRole('navigation', { name: /단계/ })
    .getByRole('button', { name: '운영', exact: true })
    .click();
  await page.locator('#main').getByRole('button', { name: '폴더 검사 시작' }).first().click();
  await expect(page).toHaveURL(/\/operate\/inspect/);
  await expect(page.locator('.model-note')).toContainText('운영 중');
  await page.goto(`/p/${projectId}/operate/model/package`);
  await page.getByRole('button', { name: '패키지 만들기' }).click();
  const [zip] = await Promise.all([
    page.waitForEvent('download', { timeout: 120_000 }),
    page.getByRole('link', { name: 'zip 내려받기' }).click({ timeout: 120_000 }),
  ]);
  expect(zip.suggestedFilename()).toBe(`model-${older.replace(/^job_/, '').slice(0, 6)}.zip`);

  // 이어 학습: 다른 모델 종류에서는 서버가 시작 전에 이유를 말한다. 같은 종류에서는 이어서 학습한다.
  await page.goto(`/p/${projectId}/train/advanced/settings`);
  await confirmScratchStart(page);
  const names = catalogue.models.map((m) => m.model);
  const other = names.find((n) => n !== second[0]?.model && n !== catalogue.default) ?? names[1];
  if (other) {
    const otherCard = advanced(page).locator(`.model-card[title*="${other}"]`);
    if (!(await otherCard.isVisible()))
      await advanced(page)
        .getByText(/실험용 모델 \d+개 보기/)
        .click();
    await otherCard.click();
    await advanced(page).getByText('학습 설정 바꾸기').click();
    await advanced(page).getByLabel('최대 회차').fill('1');
    await advanced(page).getByText('이전 모델에서 이어 학습').click();
    await advanced(page).getByLabel('이어 학습할 모델').selectOption(advancedModel);
    await advanced(page).getByRole('button', { name: '이 설정으로 학습' }).click();
    // 학습 접수는 바로 끝나고 이어 학습의 계약 점검은 작업 안에서 한다: 작업이 서버의 이유로 실패한다.
    await expect(page).toHaveURL(new RegExp(`/p/${projectId}/train$`));
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('학습에 실패했습니다', {
      timeout: 120_000,
    });
    // 서버가 남긴 한국어 까닭이 실패 상자의 원인 줄에 그대로 보인다
    await expect(page.locator('#main .training-cause')).toContainText('이전 모델');
    await shot(page, 'train-3-refused');
    await page.goto(`/p/${projectId}/train/advanced/settings`);
    await confirmScratchStart(page);
    expect((await api<ModelList>(`/projects/${projectId}/models`)).items).toHaveLength(
      second.length,
    );
  }
  await page.reload();
  await efficientNet.click();
  // 이어 학습은 같은 모델 종류와 같은 입력 크기여야 한다 (앞의 고급 모델은 128)
  await advanced(page).getByText('학습 설정 바꾸기').click();
  await advanced(page).getByLabel('입력 크기', { exact: true }).selectOption('128');
  await advanced(page).getByLabel('최대 회차').fill('1');
  // 이어받은 모델을 거의 그대로 둔다. 기본 학습률의 한 회차는 기계에 따라 구분하지 못하는 모델로 끝난다.
  await advanced(page).getByLabel('학습률').fill('0.000001');
  await advanced(page).getByText('이전 모델에서 이어 학습').click();
  await advanced(page).getByLabel('이어 학습할 모델').selectOption(advancedModel);
  await advanced(page).getByRole('button', { name: '이 설정으로 학습' }).click();
  // 모델 없이 끝나면 기다리지 않고 화면이 적은 이유로 실패한다
  const outcome = async () =>
    /\/result\/model\/[^/]+$/.test(new URL(page.url()).pathname)
      ? 'result'
      : (await page.locator('#main .training-cause').allInnerTexts()).join(' ') || 'waiting';
  await expect.poll(outcome, { timeout: 600_000 }).not.toBe('waiting');
  expect(await outcome()).toBe('result');
  const third = (await api<ModelList>(`/projects/${projectId}/models`)).items;
  expect(third).toHaveLength(second.length + 1);
  expect(new URL(page.url()).pathname).toBe(`/p/${projectId}/result/model/${third[0]?.id}`);
  expect((await api<{ activeModelId: string }>(`/projects/${projectId}`)).activeModelId).toBe(
    older,
  );
  const warmRecord = await api<{ trainingOptions: { warmStart?: string } }>(
    `/projects/${projectId}/models/${third[0]?.id}/results`,
  );
  expect(warmRecord.trainingOptions.warmStart).toBeTruthy();

  // 후보 시험: 예산을 먼저 보이고, 시작하면 진행을 보이고, 새로 고쳐도 latestSearchId로 되살아난다
  await page.goto(`/p/${projectId}/train/advanced/search`);
  await confirmScratchStart(page);
  const search = advanced(page).getByRole('region', { name: '후보 시험' });
  await expect(search.getByText('후보 2개를 차례로 학습합니다.')).toBeVisible();
  await search.getByRole('button', { name: '후보 시험 시작' }).click();
  await expect(search.getByRole('heading', { name: '후보 시험 진행 중' })).toBeVisible({
    timeout: 30_000,
  });
  const running = (await api<{ latestSearchId: string }>(`/projects/${projectId}`)).latestSearchId;
  expect(running).toMatch(/^search_/);
  await expect(search.locator('.candidate').first()).toContainText(/학습 중|완료|대기/);
  await shot(page, 'train-4-search-running', false);
  await page.reload();
  const recovered = advanced(page).getByRole('region', { name: '후보 시험' });
  await expect(recovered.getByText('이전에 시작한 후보 시험입니다.')).toBeVisible({
    timeout: 30_000,
  });
  await expect(
    recovered.getByRole('heading', { name: /후보 시험(을 마쳤습니다| 진행 중)/ }),
  ).toBeVisible();
  const done = await untilWhileMoving(
    '후보 시험',
    () => api<SearchJob>(`/projects/${projectId}/jobs/${running}`),
    (job) => ['done', 'failed', 'stopped'].includes(job.state),
    (job) =>
      job.candidates
        .map(({ state, progress }) =>
          [state, progress?.stage, progress?.epoch, progress?.step].join('|'),
        )
        .join(','),
    600_000,
  );
  await expect(recovered.getByRole('heading', { name: '후보 시험을 마쳤습니다' })).toBeVisible({
    timeout: 30_000,
  });
  expect(done.state).toBe('done');
  expect(done.usedForSelection).toBe(true);
  // 화면의 후보 숫자는 서버의 검증 숫자이고, 고른 후보가 표시된다
  for (const c of done.candidates)
    if (c.validation)
      await expect(recovered).toContainText(
        c.validation.missed === null
          ? `검증: 오분류 ${c.validation.wrong == null ? '미측정' : `${c.validation.wrong}장`} · ${reviewText(c.validation)}`
          : `검증: 불량을 양품으로 오분류 ${c.validation.missed}장 · 과검출 ${c.validation.falseRejects == null ? '미측정' : `${c.validation.falseRejects}장`} · ${reviewText(c.validation)}`,
      );
  await expect(recovered.locator('.candidate.sel')).toHaveCount(1);
  await expect(recovered).toContainText(/이 숫자는 검증 사진으로 구한 것이며/);
  await shot(page, 'train-5-search-done');
  expect(
    (await api<ModelList>(`/projects/${projectId}/models`)).items.some(
      (m) => m.id === done.selectedModelId,
    ),
  ).toBe(true);

  // 중지: 학습 중인 후보를 멈추면 대기 후보는 취소되고 서버가 종료를 확인한 뒤에 중지됨이 된다
  await recovered.getByRole('button', { name: '후보 시험 시작' }).click();
  await expect(recovered.getByRole('button', { name: '후보 시험 중지' })).toBeVisible({
    timeout: 30_000,
  });
  await expect(recovered.locator('.candidate').first()).toContainText('학습 중', {
    timeout: 60_000,
  });
  await recovered.getByRole('button', { name: '후보 시험 중지' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '중지', exact: true }).click();
  const latest = (await api<{ latestSearchId: string }>(`/projects/${projectId}`)).latestSearchId;
  await expect(recovered.getByRole('heading', { name: '후보 시험을 중지했습니다' })).toBeVisible({
    timeout: 120_000,
  });
  const stopped = await api<SearchJob>(`/projects/${projectId}/jobs/${latest}`);
  expect(stopped.state).toBe('stopped');
  expect(stopped.candidates.some((c) => c.state === 'cancelled')).toBe(true);

  expect(errors).toEqual([]);
});
