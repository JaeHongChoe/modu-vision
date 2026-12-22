import { fieldCapture } from './field-capture';
import { mkdirSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test, type Page, type Route } from '@playwright/test';
import { partImage } from './images';
import {
  api,
  call,
  detectionImage,
  openPhotos,
  seedDetection,
  shot,
  trainFast,
  until,
  upload,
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
 * 진짜 백엔드의 서버 GPU 화면, 이전 판정 유지, 재검토 필요. 사진은 모두 시험이 만든 합성 PNG다.
 * 이 서버는 GPU를 숨긴 채(CUDA_VISIBLE_DEVICES="") 도는 시험이라 학습 대기 이유(waitReason)는 만들 수 없다.
 * 그 장면은 가짜 어댑터 시험(e2e/review-state.spec.ts)과 변환 단위 시험이 확인한다.
 */
const inputDir = () => process.env.MV_E2E_INSPECT_IN as string;

type Gpus = {
  devices: {
    index: number;
    name: string;
    totalMiB: number;
    freeMiB: number;
    heldBy: string[];
    logicalIndex: number | null;
  }[];
  training?: { state: string } | null;
  settings: {
    allowedGpuIndices: number[] | null;
    maxConcurrentJobs: number;
    gpuCount?: number;
    defaultConcurrency?: number;
  };
};

test('서버 GPU 화면은 서버가 보고한 장치와 같고, 관리자 설정은 서버에 저장된다', async ({
  page,
}) => {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const server = await call<Gpus>('/server/gpus');
  await page.goto('/admin/gpus');
  await expect(page.getByRole('heading', { level: 1, name: '서버 GPU' })).toBeVisible();
  if (server.status !== 200) {
    // nvidia-smi가 없는 서버: 이유를 말한다
    await expect(page.getByRole('alert').first()).toBeVisible();
    return;
  }
  const cards = page.locator('.gpu-card');
  await expect(cards).toHaveCount(server.body.devices.length);
  for (const [i, d] of server.body.devices.entries()) {
    await expect(cards.nth(i)).toContainText(d.name);
    await expect(cards.nth(i)).toContainText('사용·예약');
    await expect(cards.nth(i)).toContainText(`전체 ${(d.totalMiB / 1024).toFixed(1)} GiB`);
  }
  // 서버 전체 대기열: 서버가 주는 항목 수와 같다 (이 서버는 학습이 없어 비어 있다)
  const queue = await api<{ items: { id: string; projectName: string }[] }>('/server/queue');
  if (queue.items.length === 0)
    await expect(page.getByText('지금 실행 중이거나 대기 중인 작업이 없습니다.')).toBeVisible();
  else
    await expect(
      page.getByRole('heading', { name: '서버의 학습 대기열' }).locator('..'),
    ).toContainText(queue.items[0]?.projectName ?? '');
  await shot(page, 'review-1-gpus');
  const { allowedGpuIndices, maxConcurrentJobs, defaultConcurrency } = server.body.settings;
  const original = { allowedGpuIndices, maxConcurrentJobs };
  const cpuMode = server.body.training?.state === 'cpu';
  const usable = cpuMode ? 0 : server.body.devices.filter((d) => d.logicalIndex !== null).length;
  // 장치 상태는 한 번만 말하고, 물리 장치가 학습에 쓰이는 것처럼 보이지 않는다
  if (cpuMode) {
    await expect(page.getByRole('status').filter({ hasText: 'CPU로 지정해' })).toHaveCount(1);
    await expect(page.getByText('한 장도 보이지 않습니다')).toHaveCount(0);
    await expect(page.getByText(/GPU 한 장을 씁니다|학습이 대기할 수 있습니다/)).toHaveCount(0);
  }
  if (usable === 0) {
    // 학습에 쓸 수 있는 GPU가 없으면 적용되지 않는 설정 칸을 내놓지 않는다
    await expect(page.getByText(/GPU 선택과 동시 학습 수 설정은 적용되지 않습니다/)).toBeVisible();
    await expect(page.getByLabel('동시에 돌 학습 수')).toHaveCount(0);
    await expect(page.getByText('학습에 사용', { exact: true })).toHaveCount(0);
    await expect(page.getByText('학습에 사용 허용', { exact: true })).toHaveCount(0);
    expect(errors).toEqual([]);
    return;
  }
  // 설정: 동시에 돌 학습 수를 바꾸고 되돌린다
  // 칸에는 서버가 준 값(정하지 않았으면 GPU 수)이 들어 있고, 기본값이 쓸 수 있는 GPU 수라고 말한다
  await expect(page.getByLabel('동시에 돌 학습 수')).toHaveValue(String(maxConcurrentJobs));
  if (defaultConcurrency === usable)
    await expect(
      page.getByText(`정하지 않으면 학습에 쓸 수 있는 GPU 수(${usable})가 기본값입니다.`),
    ).toBeVisible();
  await page.getByLabel('동시에 돌 학습 수').fill('3');
  await page.getByRole('button', { name: '저장', exact: true }).click();
  await expect(
    page.getByText('저장했습니다. 대기 중인 학습을 포함해 다음 GPU 배정부터 적용됩니다.', {
      exact: true,
    }),
  ).toBeVisible();
  await expect(page.getByText('저장했습니다. 다음 학습 접수부터 적용됩니다.')).toHaveCount(0);
  expect((await api<Gpus>('/server/gpus')).settings.maxConcurrentJobs).toBe(3);
  await api('/server/gpus/settings', original, 'PUT');
  expect((await api<Gpus>('/server/gpus')).settings).toMatchObject(original);
  expect(errors).toEqual([]);
});

type Row = {
  id: number;
  name: string;
  verdict: string;
  decision: string | null;
  decisionRevision: number;
  needsReview: boolean;
  decisionSourceRun: string | null;
  decisionSourcePhotoId?: number | null;
  previousDecision?: {
    sourceRun: string;
    sourcePhotoId?: number | null;
    sourceSorting?: boolean | null;
    decision: string | null;
  } | null;
  returnedFor?: string | null;
  reasonMessage?: string | null;
  regionDecisions: { evidenceHash: string; decision: string | null }[];
};
type Run = { id: string; state: string; policyRevision: string; needsReviewCount: number };

test('이전 판정을 근거가 같으면 이어받고, 사진이 바뀌면 재검토를 요구하며, 다시 판정해야 끝난다', async ({
  page,
}) => {
  test.setTimeout(900_000);
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const { id } = await seedDetection('e2e 이어받은 판정', 40, 28);
  const modelId = await trainFast(id);
  rmSync(inputDir(), { recursive: true, force: true });
  mkdirSync(inputDir(), { recursive: true });
  const write = (name: string, seed: number, defect: boolean, offset = 0) =>
    writeFileSync(
      join(inputDir(), name),
      new Uint8Array(detectionImage(seed, defect, offset).buffer),
    );
  // 흠집 없는 합성 사진은 12장마다 같은 바이트가 반복된다. 처음 6장은 배경을 달리해 학습과 분리한다.
  for (let i = 0; i < 6; i++) write(`c${i}.png`, 500 + i * 7, i % 2 === 0, 1);

  // 첫 검사
  const startRun = async () => {
    await page.goto(`/p/${id}/operate/inspect`);
    await page.getByRole('radio', { name: '서버 폴더' }).check();
    const start = page.getByRole('button', { name: '검사 시작', exact: true });
    // 이 시험의 작은 학습은 서버가 위치 부족으로 판단할 수 있다. 그런 모델은 화면이 검사 시작을 막고 이유를 말하므로
    // 그것을 확인한 뒤, 이 시험의 대상(이어받은 판정)을 위해 같은 폴더 검사를 서버 API로 직접 시작한다.
    const results = await api<{ operatingEvidence?: { reason?: string | null } | null }>(
      `/projects/${id}/models/${modelId}/results`,
    );
    if (results.operatingEvidence?.reason === 'insufficient_localization') {
      await expect(
        page.getByText(/불량 위치를 충분히 찾지 못한 모델이라 검사를 시작할 수 없습니다/),
      ).toBeVisible();
      await expect(start).toBeDisabled();
      await expect(page.getByRole('button', { name: '실시간 검사 시작하기' })).toHaveCount(0);
      // 화면이 고르는 것과 같은 폴더: 서버가 준 입력 폴더의 첫 항목
      const folders = await api<{ input: string[] }>(`/projects/${id}/inspection-folders`);
      const { id: run } = await api<{ id: string }>(
        `/projects/${id}/models/${modelId}/inspections/folder`,
        { folder: folders.input[0] },
      );
      await page.goto(`/p/${id}/operate/inspect/${run}`);
      return run;
    }
    await start.click();
    await expect(page).toHaveURL(/\/inspect\/[0-9a-f]+/);
    return /\/inspect\/([0-9a-f]+)/.exec(page.url())?.[1] as string;
  };
  const first = await startRun();
  await until(
    '첫 검사',
    () => api<Run>(`/projects/${id}/inspections/${first}`),
    (r) => r.state === 'completed' || r.state === 'needs_review',
    180_000,
  );
  const firstRows = await api<{ items: Row[] }>(
    `/projects/${id}/inspections/${first}/photos?verdict=REVIEW&limit=100`,
  );
  expect(firstRows.items.length).toBeGreaterThanOrEqual(2);
  const run1 = await api<Run>(`/projects/${id}/inspections/${first}`);
  const [changed, kept] = firstRows.items as [Row, Row];
  for (const r of [changed, kept])
    await api(`/projects/${id}/inspections/${first}/photos/${r.id}/decision`, {
      decision: 'NG',
      revision: r.decisionRevision,
      policyRevision: run1.policyRevision,
    });
  // 한 사진은 같은 이름에 다른 사진이 들어온다 (근거가 달라진다)
  write(changed.name, 900, false);

  // 두 번째 검사
  const second = await startRun();
  expect(second).not.toBe(first);
  const run2 = await until(
    '두 번째 검사',
    () => api<Run>(`/projects/${id}/inspections/${second}`),
    (r) => r.state === 'needs_review' || r.state === 'completed',
    180_000,
  );
  expect(run2.state).toBe('needs_review');
  expect(run2.needsReviewCount).toBe(1);
  const rows = await api<{ items: Row[] }>(
    `/projects/${id}/inspections/${second}/photos?limit=100`,
  );
  const byName = new Map(rows.items.map((r) => [r.name, r]));
  const carried = byName.get(kept.name) as Row;
  expect(carried.decision).toBe('NG');
  expect(carried.decisionSourceRun).toBe(first);
  expect(carried.decisionSourcePhotoId).toBe(kept.id);
  const blocked = byName.get(changed.name) as Row;
  expect(blocked.needsReview).toBe(true);
  // 이어받지 못한 이전 판정은 서버가 행에 함께 준다 (어느 검사에서 사람이 무엇으로 확정했는가)
  expect(blocked.previousDecision).toEqual({
    sourceRun: first,
    sourcePhotoId: changed.id,
    sourceSorting: false,
    decision: 'NG',
  });

  // 화면: 상태, 이유, 이어받은 판정의 출처, 복사 차단
  await expect(
    page.getByRole('heading', { level: 1, name: '자동 검사 후 다시 판정할 사진이 있습니다' }),
  ).toBeVisible();
  await openFolds(page);
  await expect(page.getByText(/재검토가 필요한 사진 1장을 다시 판정하기 전에는/)).toBeVisible();
  await expect(page.getByText(/확정 전이어서 재검 폴더로 복사됩니다/)).toHaveCount(0);
  await expect(page.getByRole('button', { name: '복사', exact: true })).toBeDisabled();
  await page.getByRole('radio', { name: /^전체/ }).check({ force: true });
  // 이어받은 판정: 흐린 한 줄(누가·언제), 출처 검사는 title
  const carriedLine = page.locator('.carry-tag.is-quiet').first();
  await expect(carriedLine).toContainText('이전 판정을 이어받음');
  await expect(carriedLine).toHaveAttribute('title', new RegExp(`검사 ${first.slice(0, 6)}`));
  await shot(page, 'review-2-carried-list');

  // 한 장씩 확인: 재검토가 필요한 사진은 이유를 말하고 다시 판정해야 풀린다
  await expect(
    page.getByText(
      new RegExp(
        `이전 검사 ${first.slice(0, 6)}에서 불합격으로 확정했지만 근거가 달라 다시 판정합니다`,
      ),
    ),
  ).toBeVisible();
  const recheck = page
    .getByRole('row')
    .filter({ has: page.getByRole('button', { name: new RegExp(`^${blocked.id}번 `) }) });
  await expect(recheck.getByText('재검토 필요', { exact: true })).toHaveCount(1);
  await recheck.getByRole('button', { name: new RegExp(`^${blocked.id}번 `) }).click();
  await expect(page.getByText('재검토가 필요한 사진입니다', { exact: true })).toBeVisible();
  await expect(
    page.getByText(new RegExp(`이전 검사 ${first.slice(0, 6)}에서 불합격으로 확정한 사진입니다`)),
  ).toBeVisible();
  // 비교하는 동안 확정 키가 현재 사진으로 전달되지 않으며, 검사와 사진 번호를 함께 대조합니다.
  const compare = page.getByRole('button', { name: '이전 사진과 비교' });
  await expect(compare).toBeVisible();
  await confirmKey(page, 'p');
  await expect(page.locator('#decide-armed-note')).toContainText('판정 근거가 바뀐 사진입니다');
  await compare.click();
  const dialog = page.getByRole('dialog');
  const shown = dialog.locator('.lb-photo img').first();
  const verify = async (run: string, photo: number, when: string) => {
    await expect(dialog).toContainText(`${when} 검사 ${run.slice(0, 6)} · 사진 ${photo}번`);
    await expect(shown).toHaveAttribute(
      'src',
      new RegExp(`/inspections/${run}/photos/${photo}/image\\?size=2560`),
    );
    await expect
      .poll(() => shown.evaluate((im: HTMLImageElement) => im.naturalWidth))
      .toBeGreaterThan(0);
  };
  await verify(first, changed.id, '이전');
  await expect(dialog.getByRole('link', { name: '이전 검사 전체 보기 (새 창)' })).toHaveAttribute(
    'href',
    `/p/${id}/operate/inspect/${first}`,
  );
  // 비교 창이 사진을 가려 확정을 받지 않는 동안이므로, 받을 때까지 기다리지 않고 바로 누른다.
  await page.keyboard.press('f');
  await page.keyboard.press('ArrowRight');
  await verify(second, blocked.id, '이번');
  await dialog.getByRole('button', { name: '이전 검사 사진', exact: true }).click();
  await verify(first, changed.id, '이전');
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
  await expect(page.locator('#decide-armed-note')).toHaveCount(0);
  await expect(compare).toBeVisible();
  await expect(page.locator('.decide-buttons')).toBeInViewport({ ratio: 1 });
  await expect(compare).toBeInViewport({ ratio: 1 });
  await expect(page).toHaveURL(new RegExp(`/operate/inspect/${second}$`));
  const regions = blocked.regionDecisions;
  if (regions.length > 0) {
    await page.getByRole('button', { name: '영역 1 확인' }).click();
    await expect
      .poll(async () => {
        const r = await api<{ items: Row[] }>(
          `/projects/${id}/inspections/${second}/photos?limit=100`,
        );
        return r.items.find((x) => x.id === blocked.id)?.regionDecisions[0]?.decision;
      })
      .toBe('confirm');
  }
  await expect(page.locator('.review-verdict')).toContainText('재검토 필요');
  await shot(page, 'review-3-needs-review');
  const pass = page.getByRole('button', { name: '합격으로 확정', exact: true });
  await expect(pass).toBeEnabled();
  await confirmKey(page, 'p');
  await expect(pass).toHaveAttribute('aria-describedby', 'decide-armed-note');
  await expect(page.locator('#decide-armed-note')).toContainText('판정 근거가 바뀐 사진입니다');
  await expect(page.locator('.decide-buttons')).toBeInViewport({ ratio: 1 });
  await expect(page.locator('#decide-armed-note')).toBeInViewport({ ratio: 1 });
  const stillHeld = await api<Run>(`/projects/${id}/inspections/${second}`);
  expect(stillHeld.state).toBe('needs_review');
  expect(stillHeld.needsReviewCount).toBe(1);
  await pass.click();
  await until(
    '재검토 해제',
    () => api<Run>(`/projects/${id}/inspections/${second}`),
    (r) => r.state === 'completed' && r.needsReviewCount === 0,
    30_000,
  );
  await page.getByRole('button', { name: '목록으로' }).click();
  await openFolds(page);
  await expect(page.getByRole('button', { name: '복사', exact: true })).toBeEnabled();
  const remaining = await api<Run & { reviewCount: number }>(
    `/projects/${id}/inspections/${second}`,
  );
  if (remaining.reviewCount > 0)
    await expect(
      page.getByText(`재검 ${remaining.reviewCount}장은 확정 전이어서 재검 폴더로 복사됩니다.`),
    ).toBeVisible();
  // 이어받은 판정도 새로 판정해 바꿀 수 있다 (감사 기록이 남는다)
  expect(readdirSync(inputDir())).toHaveLength(6);
  await page.goto(`/p/${id}/operate/model/field`);
  await page
    .locator('summary')
    .filter({ hasText: /^판정한 사진 보내기/ })
    .click();
  const trialTag = '비운영 검사 · 현장 판정 아님';
  const selected = page.getByLabel('사람이 판정한 사진');
  // 두 번째 검사에서 교체한 사진(900)은 프로젝트의 36번과 이름만 다르다.
  await selected.selectOption(second + '-' + blocked.id);
  await expect(page.getByRole('button', { name: '평가 목록에 담기' })).toBeDisabled();
  await expect(page.getByText(/이미 프로젝트에 있거나 학습 자료에 포함된 사진/)).toBeVisible();
  await selected.selectOption(first + '-' + kept.id);
  await expect(page.getByRole('button', { name: '평가 목록에 담기' })).toBeEnabled();
  await expect(selected.locator('option:checked')).toContainText(trialTag);
  // 다른 담당자가 먼저 담아 둔 목록도 고정하는 순간에 다시 확인한다.
  const other = await page.context().newPage();
  await other.goto(page.url());
  await other
    .locator('summary')
    .filter({ hasText: /^판정한 사진 보내기/ })
    .click();
  await other.getByLabel('사람이 판정한 사진').selectOption(first + '-' + kept.id);
  await expect(other.getByRole('button', { name: '평가 목록에 담기' })).toBeEnabled();
  await other.getByRole('button', { name: '평가 목록에 담기' }).click();
  await expect(other.locator('.held-list')).toContainText(trialTag);
  await expect(other.getByRole('button', { name: '이름표 후보로 보내기' })).toBeDisabled();
  await expect(other.getByText(/평가 목록에 담은 사진입니다/)).toBeVisible();
  await page.getByRole('button', { name: '이름표 후보로 보내기' }).click();
  await expect(page.getByRole('link', { name: '원래 검사 보기' })).toHaveAttribute(
    'href',
    `/p/${id}/operate/inspect/${first}`,
  );
  await expect(page.getByText(/제안한 판정: 불합격/)).toBeVisible();
  await expect(
    page.getByRole('status').filter({ hasText: '이름표 후보로 보냈습니다' }),
  ).toContainText(trialTag);
  const summary = page.locator('[aria-labelledby="field-summary"]');
  await expect(summary).toContainText(trialTag);
  await expect(summary).toContainText('비운영 검사 후보 1장');
  await expect(summary).not.toContainText('현장 후보 1장');
  await expect(page.getByRole('button', { name: '평가 목록에 담기' })).toBeDisabled();
  await expect(page.getByText(/이미 프로젝트에 있거나 학습 자료에 포함된 사진/)).toBeVisible();
  await page.setViewportSize({ width: 820, height: 860 });
  for (const name of ['원래 검사 보기', '이름표 검토']) {
    expect(
      await page
        .getByRole('link', { name, exact: true })
        .evaluate((a) => a.getClientRects().length),
    ).toBe(1);
  }
  await fieldCapture(page, 'candidate');
  // 거절을 받은 창에서 요약을 읽는 중 연결이 끊겨도 선택과 거절 사유를 보존합니다.
  await other.route(`**/projects/${id}/field`, (route) => route.abort(), { times: 1 });
  await other.getByRole('button', { name: '평가 사진으로 고정' }).click();
  const refused = other.waitForResponse((r) => r.url().endsWith('/field/holdout'), {
    timeout: 20000,
  });
  await other.getByRole('button', { name: '고정', exact: true }).click();
  expect((await refused).status()).toBe(409);
  expect((await (await refused).json()).code).toBe('invalid_holdout');
  const badRow = other.locator('.held-list li');
  const retry = other.getByRole('button', { name: '다시 시도', exact: true });
  await expect(retry).toBeVisible();
  await expect(badRow.getByRole('alert')).toContainText('이미 프로젝트에 있습니다.');
  await expect(other.getByRole('button', { name: '평가 사진으로 고정' })).toBeDisabled();
  await retry.click();
  const refreshed = other.locator('[aria-labelledby="field-summary"]');
  await expect(refreshed).toContainText('비운영 검사 후보 1장');
  await expect(refreshed).not.toContainText('현장 후보 1장');
  await expect(badRow.getByRole('alert')).toContainText(
    '평가 목록 1번 사진은 이미 프로젝트에 있습니다.',
  );
  await expect(badRow).toBeFocused();
  await expect(badRow).toBeInViewport();
  await expect(other.getByRole('button', { name: '평가 사진으로 고정' })).toBeDisabled();
  await fieldCapture(other, 'refused');
  await badRow.getByRole('button', { name: /평가 목록에서 빼기/ }).click();
  await expect(other.getByRole('alert')).toHaveCount(0);
  await expect(other.locator('.held-list')).toHaveCount(0);
  await expect(other.getByRole('button', { name: '평가 목록에 담기' })).toBeDisabled();
  await other.close();
  await page.getByRole('link', { name: '변화 감지 보기' }).click();
  // 이 프로젝트는 운영 모델을 지정하지 않았으므로 변화 감지는 그 이유와 할 일을 한 번 말한다
  await expect(page.getByRole('heading', { name: '운영 모델이 아직 없습니다' })).toBeVisible();
  await fieldCapture(page, 'inspected');
  expect(errors).toEqual([]);
});

test('재검 100장이 넘는 검사에서 키보드로 빠르게 확정해도 남은 수가 멈추지 않고, 확정 한 건마다 목록을 다시 읽지 않는다', async ({
  page,
}) => {
  test.setTimeout(900_000);
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const { id } = await seedDetection('e2e 재검 많은 확인', 40, 28);
  const modelId = await trainFast(id);
  rmSync(inputDir(), { recursive: true, force: true });
  mkdirSync(inputDir(), { recursive: true });
  for (let i = 0; i < 220; i++)
    writeFileSync(
      join(inputDir(), `v${String(i).padStart(3, '0')}.png`),
      new Uint8Array(detectionImage(300 + i, i % 3 === 0).buffer),
    );
  const folders = await api<{ input: string[] }>(`/projects/${id}/inspection-folders`);
  const { id: run } = await api<{ id: string }>(
    `/projects/${id}/models/${modelId}/inspections/folder`,
    { folder: folders.input[0] },
  );
  const done = await until(
    '검사',
    () => api<Run & { reviewCount: number }>(`/projects/${id}/inspections/${run}`),
    (r) => r.state === 'completed' || r.state === 'needs_review',
    300_000,
  );
  // 새 모델은 자동 합격이 보류되어 양품 후보도 재검으로 온다 (220장 중 약 3분의 2): 쪽(100행) 경계를 넘길 만큼 있다
  expect(done.reviewCount).toBeGreaterThan(105);

  await page.goto(`/p/${id}/operate/inspect/${run}`);
  await page.getByRole('button', { name: '확인 시작' }).click();
  const review = page.getByLabel('한 장씩 확인');
  await expect(review).toBeVisible();
  const reject = review.getByRole('button', { name: '불합격으로 확정' });
  // 처리하지 못한 사진이 있으면 먼저 온다: 확정할 수 있는 사진까지 넘긴다
  for (let i = 0; i < 20 && !(await reject.isVisible()); i++) await page.keyboard.press(']');
  await expect(reject).toBeEnabled();
  const remaining = async () =>
    Number(/(\d+)장/.exec(await page.locator('.review-remaining').innerText())?.[1] ?? 0);
  const start = await remaining();

  const position = review
    .getByRole('group', { name: '사진 넘기기' })
    .locator('.muted[aria-live="polite"]');
  const firstPosition = await position.innerText();
  expect(firstPosition).toMatch(/^\d+ \/ 220$/);
  const base = `/api/v2/projects/${id}/inspections/${run}`;
  const seen = { decisions: 0, summaries: 0, pages: 0, changes: 0 };
  page.on('request', (r) => {
    const url = new URL(r.url());
    const path = url.pathname;
    if (r.method() === 'POST' && path.endsWith('/decision')) seen.decisions += 1;
    else if (r.method() === 'GET' && path === base) seen.summaries += 1;
    else if (r.method() === 'GET' && path === `${base}/photos`) {
      if (url.searchParams.has('changedAfter')) seen.changes += 1;
      else seen.pages += 1;
    }
  });
  const presses = 105;
  let stalls = 0;
  let last = start;
  for (let i = 0; i < presses; i++) {
    await confirmKey(page, 'f');
    await page.waitForTimeout(120);
    const now = await remaining();
    if (now >= last) stalls += 1;
    last = Math.min(last, now);
  }
  await expect.poll(remaining, { timeout: 30_000 }).toBe(start - presses);
  // 화면은 보낸 확정을 바로 센다. 부하가 큰 서버에서는 기록 요청이 줄을 서 있으므로 서버 수가 따라올 때까지 기다린다
  // (확정 하나라도 기록되지 않으면 여기서 멈춘다).
  await expect
    .poll(
      async () =>
        (await api<{ reviewCount: number }>(`/projects/${id}/inspections/${run}`)).reviewCount,
      { timeout: 120_000 },
    )
    .toBe(start - presses);
  expect(seen.decisions).toBe(presses);
  // 연달아 확정하면 요약을 묶어 읽고, 목록은 쪽 경계에서 다음 쪽만 읽는다.
  expect(seen.summaries).toBeLessThanOrEqual(Math.floor(presses / 2));
  expect(seen.pages).toBeLessThanOrEqual(4);
  // 요약이 판정 번호가 오른 것을 알리면 바뀐 행만 읽는다: 요약(주기 조회 포함)보다 많지 않다.
  // 확정 보호(0.4초) 때문에 105건에 걸리는 시간이 늘어 주기 조회가 더 끼므로 확정 수가 아니라 요약 수에 묶는다.
  expect(seen.changes).toBeLessThanOrEqual(seen.summaries);
  expect(stalls).toBeLessThanOrEqual(5);
  await test.step('먼저 누른 사진의 응답이 나중에 와도 마지막에 누른 사진만 되돌린다', async () => {
    const number = review.getByRole('heading').locator('.mono');
    await expect(reject).toBeEnabled();
    const first = await number.innerText();
    let release!: () => void;
    const delayed = new Promise<void>((resolve) => {
      release = resolve;
    });
    let saved = false;
    await page.route(
      '**/decision',
      async (route) => {
        const response = await route.fetch();
        saved = response.ok();
        await delayed;
        await route.fulfill({ response });
      },
      { times: 1 },
    );
    const path = (n: string) => `${base}/photos/${Number(n.replace('No. ', ''))}/decision`;
    const late = page.waitForResponse(
      (r) => new URL(r.url()).pathname === path(first) && r.request().method() === 'POST',
    );
    const recorded = review.locator('.review-last');
    let second: string;
    try {
      await confirmKey(page, 'f');
      await expect.poll(() => saved).toBe(true);
      await expect(number).not.toHaveText(first);
      second = await number.innerText();
      await expect(reject).toBeEnabled();
      await confirmKey(page, 'f');
      await expect(recorded).toContainText(`${second} · 불합격으로 확정`);
    } finally {
      release();
    }
    await (await late).finished();
    // 두 건 모두 반영되면 지나온 처리 불가 사진 뒤에서 첫 재검 자리가 유지된다.
    await expect(position).toHaveText(firstPosition);
    await expect(recorded).toContainText(`${second} · 불합격으로 확정`);
    const removed = page.waitForRequest(
      (r) => r.method() === 'DELETE' && new URL(r.url()).pathname.endsWith('/decision'),
    );
    await page.keyboard.press('z');
    expect(new URL((await removed).url()).pathname).toBe(path(second));
    await expect(page.locator('.toast')).toContainText(`${second} · 확정을 되돌렸습니다.`);
    await expect.poll(remaining).toBe(start - presses - 1);
  });
  expect(errors).toEqual([]);
});

test('같은 사진 두 장을 키보드로 연달아 확정하면 이전 근거로 보낸 합격은 거절하고 오늘에서 다시 연다', async ({
  page,
}) => {
  test.setTimeout(900_000);
  const name = '연속 확정 ' + Date.now().toString(36);
  const { id } = await api<{ id: string }>('/projects', {
    name,
    task: 'classification',
    normalLabel: '양품',
  });
  const base = '/projects/' + id;
  await upload(
    id,
    Array.from({ length: 20 }, (_, i) => ({
      name: i + '.png',
      path: (i < 10 ? '양품' : '불량') + '/' + i + '.png',
      buffer: partImage(i + 10, i >= 10),
    })),
  );
  const model = await trainFast(id);
  await api(base, { reviewThreshold: 1 }, 'PATCH');
  const runPath = (run: string) => `${base}/inspections/${run}`;
  const rows = (run: string) =>
    api<{ items: Row[] }>(runPath(run) + '/photos').then((r) => r.items);
  const inspect = async (...seeds: number[]) => {
    const form = new FormData();
    seeds.forEach((seed, i) =>
      form.append('files', new Blob([new Uint8Array(partImage(seed, false))]), `part-${i}.png`),
    );
    const upload = await call<{ id: string }>(`${base}/models/${model}/inspections/upload`, {
      method: 'POST',
      body: form,
    });
    expect(upload.status).toBe(202);
    return until(
      '같은 사진을 다시 검사',
      () => api<Run>(runPath(upload.body.id)),
      (r) => r.state === 'completed' || r.state === 'needs_review',
    );
  };
  const original = await inspect(701, 703);
  const shown = await rows(original.id);
  await openPhotos(
    runPath(original.id),
    shown.map((row) => row.id),
  );
  for (const row of shown) {
    await api(`${runPath(original.id)}/photos/${row.id}/decision`, {
      decision: 'OK',
      revision: row.decisionRevision,
      policyRevision: original.policyRevision,
    });
  }
  const { id: run } = await inspect(701, 701, 703);
  const { id: other } = await inspect(701, 703);
  const carried = await rows(run);
  expect(carried.map((row) => row.decisionSourcePhotoId)).toEqual([1, 1, 2]);
  for (const row of [...carried, ...(await rows(other))])
    expect(row).toMatchObject({
      decision: 'OK',
      decisionSourceRun: original.id,
      decisionRevision: 1,
    });

  await page.goto(`/p/${id}/operate/inspect/${run}`);
  await page.getByRole('radio', { name: /^전체/ }).check({ force: true });
  await page.getByRole('button', { name: /^1번 / }).click();
  const review = page.getByLabel('한 장씩 확인');
  const heading = review.getByRole('heading').locator('.mono');
  const reject = review.getByRole('button', { name: '불합격으로 확정' });
  await expect(heading).toHaveText('No. 1');
  await expect(reject).toBeEnabled();

  // 두 요청을 모두 보낸 뒤 순서대로 서버에 넘긴다. 응답과 재검 사유는 실제 서버에서 받는다.
  const requests: Route[] = [];
  await page.route('**/decision', (route) => {
    requests.push(route);
  });
  await confirmKey(page, 'f');
  await page.keyboard.press('ArrowRight');
  await expect(heading).toHaveText('No. 2');
  await expect(reject).toBeEnabled();
  await confirmKey(page, 'p');
  if (await review.locator('.decide-armed').isVisible()) await confirmKey(page, 'p');
  await expect.poll(() => requests.length).toBe(2);
  for (const [index, route] of requests.entries()) {
    const path = '/api/v2' + runPath(run) + `/photos/${index + 1}/decision`;
    expect(new URL(route.request().url()).pathname).toBe(path);
    expect(route.request().postDataJSON()).toMatchObject({
      decision: index ? 'OK' : 'NG',
      revision: 1,
    });
    const response = page.waitForResponse((r) => new URL(r.url()).pathname === path);
    await route.continue();
    const result = await response;
    expect(result.status()).toBe(index ? 409 : 200);
    if (index) expect(await result.json()).toMatchObject({ code: 'revision_conflict' });
  }
  await page.unroute('**/decision');
  await expect(page.locator('.toast')).toContainText(
    'No. 2 · 이어받은 판정이 바뀌어 기록하지 않았습니다.',
  );
  await expect(heading).toHaveText('No. 2');
  await expect(review.locator('.review-verdict')).toContainText('재검토 필요');
  await expect(review.locator('.carry-panel')).toContainText('같은 사진');
  await expect(
    review.getByRole('note').filter({ hasText: '사람이 내린 판정이 서로 달라' }),
  ).toBeInViewport({ ratio: 1 });
  await expect(review.locator('.review-opinion')).toContainText('처음 재검한 이유');
  await expect(reject).toBeInViewport({ ratio: 1 });
  expect((await rows(run)).map((row) => row.decision)).toEqual(['NG', null, 'OK']);
  expect((await rows(other))[0]).toMatchObject({
    decision: null,
    returnedFor: 'conflicting_decisions',
  });

  // 두 번째 원본의 판정도 바꾼다. 오늘의 한 번짜리 요약에는 두 사유가 모두 들어가야 한다.
  await api(`${runPath(original.id)}/photos/2/decision`, {
    decision: 'NG',
    revision: 1,
    policyRevision: original.policyRevision,
    override: true,
  });
  expect((await rows(run))[2]).toMatchObject({
    decision: null,
    returnedFor: 'source_decision_changed',
  });
  expect((await rows(other))[1]).toMatchObject({
    decision: null,
    returnedFor: 'source_decision_changed',
  });
  const { items } = await api<{ items: { run: string; photoId: string }[] }>(
    base + '/review?kind=blocked',
  );
  expect(items).toHaveLength(4);
  const queries: URL[] = [];
  page.on('request', (request) => {
    const url = new URL(request.url());
    if (url.pathname.endsWith('/review')) queries.push(url);
  });
  await page.goto('/');
  const queue = page.getByRole('region', { name: '재검 확인' });
  await expect(queue).toHaveAttribute('aria-busy', 'false');
  const row = queue.locator('.queue-row', { hasText: name }).filter({ hasText: '다시 확인' });
  if (!(await row.isVisible()))
    await queue.getByRole('button', { name: /^재검 확인 목록 모두 보기/ }).click();
  await expect(row).toContainText('4장');
  expect(queries).toHaveLength(1);
  expect(queries[0]!.searchParams.get('summary')).toBe('true');
  expect(queries[0]!.searchParams.get('includeOtherProjects')).toBe('true');
  await row.getByRole('button', { name: /확인 시작/ }).click();
  await expect(page).toHaveURL(new RegExp(`/p/${id}/operate/inspect/${items[0]!.run}`));
  await expect(heading).toHaveText(`No. ${items[0]!.photoId}`);
  await expect(review.locator('.review-verdict')).toContainText('재검토 필요');
});

test('원래 검사에서 판정이 바뀌거나 같은 사진의 판정이 서로 달라지면, 이어받은 사진이 재검으로 돌아오고 화면이 이유를 말한다', async ({
  page,
}) => {
  test.setTimeout(900_000);
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const { id } = await seedDetection('e2e 번복한 판정', 40, 28);
  const modelId = await trainFast(id);
  rmSync(inputDir(), { recursive: true, force: true });
  mkdirSync(inputDir(), { recursive: true });
  for (let i = 0; i < 6; i++)
    writeFileSync(
      join(inputDir(), `r${i}.png`),
      new Uint8Array(detectionImage(700 + i * 7, i % 2 === 0, 1).buffer),
    );
  const folders = await api<{ input: string[] }>(`/projects/${id}/inspection-folders`);
  const photos = (run: string, query = 'limit=100') =>
    api<{ items: Row[] }>(`/projects/${id}/inspections/${run}/photos?${query}`).then(
      (r) => r.items,
    );
  const start = async (what: string) => {
    const { id: run } = await api<{ id: string }>(
      `/projects/${id}/models/${modelId}/inspections/folder`,
      { folder: folders.input[0] },
    );
    await until(
      what,
      () => api<Run>(`/projects/${id}/inspections/${run}`),
      (r) => r.state === 'completed' || r.state === 'needs_review',
      180_000,
    );
    return run;
  };
  const decide = async (run: string, row: Row, decision: string, override = false) => {
    const { policyRevision } = await api<Run>(`/projects/${id}/inspections/${run}`);
    if (decision !== 'NG') await openPhotos(`/projects/${id}/inspections/${run}`, [row.id]);
    await api(`/projects/${id}/inspections/${run}/photos/${row.id}/decision`, {
      decision,
      revision: row.decisionRevision,
      policyRevision,
      ...(override ? { override: true } : {}),
    });
  };

  // 첫 검사에서 두 장을 합격으로 확정하고, 같은 사진으로 두 번 더 검사해 그 합격을 이어받게 한다
  const first = await start('첫 검사');
  const waiting = await photos(first, 'verdict=REVIEW&limit=100');
  expect(waiting.length).toBeGreaterThanOrEqual(2);
  const [reversed, split] = waiting as [Row, Row];
  for (const r of [reversed, split]) await decide(first, r, 'OK');
  const second = await start('두 번째 검사');
  const third = await start('세 번째 검사');
  for (const run of [second, third]) {
    const rows = new Map((await photos(run)).map((r) => [r.name, r]));
    for (const r of [reversed, split]) {
      expect(rows.get(r.name)?.decision).toBe('OK');
      expect(rows.get(r.name)?.decisionSourceRun).toBe(first);
    }
  }

  // 한 장은 원래 검사에서 불합격으로 바꾸고, 다른 한 장은 두 번째 검사에서만 불합격으로 다시 판정한다
  const [decided] = (await photos(first)).filter((r) => r.id === reversed.id) as [Row];
  await decide(first, decided, 'NG', true);
  const copy = (await photos(second)).find((r) => r.name === split.name) as Row;
  await decide(second, copy, 'NG');

  const after = new Map((await photos(third)).map((r) => [r.name, r]));
  const changed = after.get(reversed.name) as Row;
  const conflict = after.get(split.name) as Row;
  expect(changed).toMatchObject({
    decision: null,
    needsReview: true,
    returnedFor: 'source_decision_changed',
    previousDecision: { sourceRun: first, sourcePhotoId: reversed.id, decision: 'OK' },
  });
  // 판정이 서로 다르면 불합격 쪽을 말한다
  expect(conflict).toMatchObject({
    decision: null,
    needsReview: true,
    returnedFor: 'conflicting_decisions',
    previousDecision: { sourceRun: second, sourcePhotoId: copy.id, decision: 'NG' },
  });
  // 두 번째 검사에서도 원래 판정이 바뀐 사진은 돌아왔다. 사람이 직접 다시 판정한 사진은 그대로다.
  const middle = new Map((await photos(second)).map((r) => [r.name, r]));
  expect(middle.get(reversed.name)).toMatchObject({
    decision: null,
    returnedFor: 'source_decision_changed',
  });
  expect(middle.get(split.name)).toMatchObject({ decision: 'NG', needsReview: false });
  const held = await api<Run & { counts: Record<string, number> }>(
    `/projects/${id}/inspections/${third}`,
  );
  expect(held.state).toBe('needs_review');
  expect(held.needsReviewCount).toBe(2);

  // 화면: 목록의 한 줄과 한 장씩 확인의 설명이 돌아온 이유를 각각 말한다
  await page.goto(`/p/${id}/operate/inspect/${third}`);
  await expect(
    page.getByRole('heading', { level: 1, name: '자동 검사 후 다시 판정할 사진이 있습니다' }),
  ).toBeVisible();
  await openFolds(page);
  await expect(page.getByText(/재검토가 필요한 사진 2장을 다시 판정하기 전에는/)).toBeVisible();
  await expect(page.getByText('사진별 재검토 사유', { exact: false })).toBeVisible();
  await expect(page.getByText(/이번 검사의 판정 근거가 달라/)).toHaveCount(0);
  await expect(page.getByRole('button', { name: '복사', exact: true })).toBeDisabled();
  await page.getByRole('radio', { name: /^전체/ }).check({ force: true });
  const rowOf = (r: Row) =>
    page
      .getByRole('row')
      .filter({ has: page.getByRole('button', { name: new RegExp(`^${r.id}번 `) }) });
  await expect(rowOf(changed)).toContainText(
    `검사 ${first.slice(0, 6)}의 합격 확정이 바뀌었거나 취소되어 다시 판정합니다.`,
  );
  await expect(rowOf(conflict)).toContainText(
    `같은 사진에 사람이 내린 판정이 서로 달라 다시 판정합니다. 검사 ${second.slice(0, 6)}의 판정은 불합격입니다.`,
  );
  for (const r of [changed, conflict]) {
    await expect(rowOf(r).getByText('재검토 필요', { exact: true })).toHaveCount(1);
    await expect(rowOf(r)).not.toContainText('근거가 달라');
  }
  await shot(page, 'review-4-returned-list');
  await rowOf(changed)
    .getByRole('button', { name: new RegExp(`^${changed.id}번 `) })
    .click();
  await expect(page.getByText('재검토가 필요한 사진입니다', { exact: true })).toBeVisible();
  const panel = page.locator('.carry-panel');
  await expect(panel).toContainText(
    `검사 ${first.slice(0, 6)}에서 합격으로 확정한 판정을 이어받았던 사진입니다. 그 뒤 원래 검사에서 판정이 바뀌었거나 취소되어 이어받은 판정을 거두었습니다.`,
  );
  await expect(panel.getByRole('button', { name: '이전 사진과 비교' })).toBeVisible();
  await expect(page.locator('.review-verdict')).toContainText('재검토 필요');
  await shot(page, 'review-5-returned-photo');
  const pass = page.getByRole('button', { name: '합격으로 확정', exact: true });
  const armed = page.locator('#decide-armed-note');
  await expect(pass).toBeEnabled();
  await page.keyboard.press('p');
  await expect(armed).toContainText('원래 검사에서 판정이 바뀌었거나 취소되었습니다.');
  await expect(armed).not.toContainText('판정 근거가 바뀐');
  expect((await photos(third)).find((r) => r.id === changed.id)?.needsReview).toBe(true);
  // 사람이 다시 판정하면 풀린다
  await confirmKey(page, 'f');
  await until(
    '돌아온 사진의 재판정',
    () => photos(third),
    (rows) => rows.find((r) => r.id === changed.id)?.decision === 'NG',
    30_000,
  );
  const solved = (await photos(third)).find((r) => r.id === changed.id) as Row;
  expect(solved.needsReview).toBe(false);
  expect(solved.returnedFor ?? null).toBeNull();
  // 남은 한 장: 판정이 서로 다르다는 설명
  await page.getByRole('button', { name: '목록으로' }).click();
  await page.getByRole('radio', { name: /^전체/ }).check({ force: true });
  await rowOf(conflict)
    .getByRole('button', { name: new RegExp(`^${conflict.id}번 `) })
    .click();
  await expect(page.locator('.carry-panel')).toContainText(
    '같은 사진에 사람이 내린 판정이 검사마다 서로 다릅니다.',
  );
  await expect(page.locator('.carry-panel')).toContainText(
    '판정이 서로 다른 동안에는 어느 쪽도 이어받지 않습니다.',
  );
  await expect(pass).toBeEnabled();
  await page.keyboard.press('p');
  await expect(armed).toContainText('같은 사진에 사람이 내린 판정이 서로 다릅니다.');
  await expect(armed).not.toContainText('판정 근거가 바뀐');
  expect((await photos(third)).find((r) => r.id === conflict.id)?.needsReview).toBe(true);
  expect(errors).toEqual([]);
});
