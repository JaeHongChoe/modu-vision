import { fieldCapture } from './field-capture';
import { mkdirSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test, type Page } from '@playwright/test';
import { api, call, detectionImage, seedDetection, shot, trainFast, until } from './site-helpers';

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
  devices: { index: number; name: string; totalMiB: number; freeMiB: number; heldBy: string[] }[];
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
    await expect(cards.nth(i)).toContainText(`전체 ${(d.totalMiB / 1024).toFixed(1)} GB`);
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
  // 설정: 동시에 돌 학습 수를 바꾸고 되돌린다
  const { allowedGpuIndices, maxConcurrentJobs, defaultConcurrency } = server.body.settings;
  const original = { allowedGpuIndices, maxConcurrentJobs };
  // 칸에는 서버가 준 값(정하지 않았으면 GPU 수)이 들어 있고, 기본값이 GPU 수라고 말한다
  await expect(page.getByLabel('동시에 돌 학습 수')).toHaveValue(String(maxConcurrentJobs));
  if (defaultConcurrency)
    await expect(
      page.getByText(`정하지 않으면 이 서버의 GPU 수(${defaultConcurrency})가 기본값입니다.`),
    ).toBeVisible();
  await page.getByLabel('동시에 돌 학습 수').fill('3');
  await page.getByRole('button', { name: '저장', exact: true }).click();
  await expect(page.getByText('저장했습니다. 다음 학습 접수부터 적용됩니다.')).toBeVisible();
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
  await trainFast(id);
  rmSync(inputDir(), { recursive: true, force: true });
  mkdirSync(inputDir(), { recursive: true });
  const write = (name: string, seed: number, defect: boolean) =>
    writeFileSync(join(inputDir(), name), new Uint8Array(detectionImage(seed, defect).buffer));
  for (let i = 0; i < 6; i++) write(`c${i}.png`, 500 + i * 7, i % 2 === 0);

  // 첫 검사
  const startRun = async () => {
    await page.goto(`/p/${id}/result/inspect`);
    // 화면이 다 그려지기 전에 고르면 그 선택이 사라진다. 다른 종단 시험처럼 제목을 먼저 기다린다.
    await expect(page.getByRole('heading', { level: 1 })).toHaveText('폴더 검사');
    await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
    await page.getByRole('button', { name: '검사 시작', exact: true }).click();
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
  const blocked = byName.get(changed.name) as Row;
  expect(blocked.needsReview).toBe(true);

  // 화면: 상태, 이유, 이어받은 판정의 출처, 복사 차단
  await expect(
    page.getByRole('heading', { level: 1, name: '검사를 마쳤지만 다시 확인할 사진이 있습니다' }),
  ).toBeVisible();
  await openFolds(page);
  await expect(page.getByText(/재검토가 필요한 사진 1장을 다시 판정하기 전에는/)).toBeVisible();
  await expect(page.getByRole('button', { name: '복사', exact: true })).toBeDisabled();
  await page.getByRole('radio', { name: /^전체/ }).check({ force: true });
  // 이어받은 판정: 흐린 한 줄(누가·언제), 출처 검사는 title
  const carriedLine = page.locator('.carry-tag.is-quiet').first();
  await expect(carriedLine).toContainText('이전 판정을 이어받음');
  await expect(carriedLine).toHaveAttribute('title', new RegExp(`검사 ${first.slice(0, 6)}`));
  await shot(page, 'review-2-carried-list');

  // 한 장씩 확인: 재검토가 필요한 사진은 이유를 말하고 다시 판정해야 풀린다
  await page.getByRole('button', { name: new RegExp(`^${blocked.id}번 `) }).click();
  await expect(page.getByText('재검토가 필요한 사진입니다', { exact: true })).toBeVisible();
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
  await shot(page, 'review-3-needs-review');
  await page.getByRole('button', { name: '합격으로 확정', exact: true }).click();
  await until(
    '재검토 해제',
    () => api<Run>(`/projects/${id}/inspections/${second}`),
    (r) => r.state === 'completed' && r.needsReviewCount === 0,
    30_000,
  );
  await page.getByRole('button', { name: '목록으로' }).click();
  await openFolds(page);
  await expect(page.getByRole('button', { name: '복사', exact: true })).toBeEnabled();
  // 이어받은 판정도 새로 판정해 바꿀 수 있다 (감사 기록이 남는다)
  expect(readdirSync(inputDir())).toHaveLength(6);
  await page.goto(`/p/${id}/result/field`);
  await page
    .locator('summary')
    .filter({ hasText: /^판정한 사진 보내기/ })
    .click();
  await page.getByLabel('사람이 판정한 사진').selectOption(first + '-' + kept.id);
  await page.getByRole('button', { name: '이름표 후보로 보내기' }).click();
  await expect(page.getByRole('link', { name: '원래 검사 보기' })).toHaveAttribute(
    'href',
    `/p/${id}/result/inspect/${first}`,
  );
  await expect(page.getByText(/제안한 판정: 불합격/)).toBeVisible();
  await fieldCapture(page, 'candidate');
  await page.getByRole('button', { name: '평가 목록에 담기' }).click();
  await page.getByRole('button', { name: '평가 사진으로 고정' }).click();
  await page.getByRole('button', { name: '고정', exact: true }).click();
  await expect(page.getByRole('alert')).toContainText('학습 데이터와 겹치거나');
  await fieldCapture(page, 'refused');
  await page.getByRole('link', { name: '변화 감지 보기' }).click();
  // 이 프로젝트는 사용할 모델을 지정하지 않았으므로 변화 감지는 그 이유와 할 일을 한 번 말한다
  await expect(page.getByRole('heading', { name: '사용할 모델이 아직 없습니다' })).toBeVisible();
  await fieldCapture(page, 'inspected');
  expect(errors).toEqual([]);
});
