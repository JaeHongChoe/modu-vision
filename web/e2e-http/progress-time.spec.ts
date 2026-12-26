import { mkdirSync, rmSync } from 'node:fs';
import { expect, test, type Page } from '@playwright/test';
import { resultInspection } from '../e2e/result-actions';
import { partImage, writeInspectionPhotos } from './images';
import { api, backend, confirmScratchStart, sleep, token, upload } from './site-helpers';
import type { SearchJob } from '../src/api/training';
import type { InspectionRun } from '../src/api/inspection';

/**
 * 진짜 백엔드로 보는 지난 시간·남은 시간·처리 속도 (r3-progress). 값은 서버가 재고 화면은 옮기기만 한다.
 * 자동 학습(기본 '보통')의 전체·후보별 시간, 후보 시험 화면이 같은 값을 쓰는지, 올리기·폴더 검사의 처리 속도.
 * 서버 재시작 뒤 자동 학습이 이어지는 것은 backend/tests/test_automatic_training_restart.py가 진짜 엔진으로 확인한다.
 * 사진은 모두 시험이 만든 합성 PNG다.
 */
const LEFT = /약 \d+(시간( \d+분)?|분) 남음|1분 미만 남음/;
const inspectIn = () => process.env.MV_E2E_INSPECT_IN as string;

test.use({ actionTimeout: 90_000 });

async function seedGoodBad(name: string, perLabel: number): Promise<string> {
  const { id } = await api<{ id: string }>('/projects', { name, task: 'classification' });
  const files = (['양품', '불량'] as const).flatMap((label, li) =>
    Array.from({ length: perLabel }, (_, i) => ({
      name: `p${li}-${i}.png`,
      buffer: partImage(300 + li * 400 + i, li === 1),
      path: `data/${label}/p${li}-${i}.png`,
    })),
  );
  for (let s = 0; s < files.length; s += 40) await upload(id, files.slice(s, s + 40));
  await api(`/projects/${id}`, { normalLabel: '양품' }, 'PATCH');
  return id;
}

/** 결과 화면으로 갈 때까지 학습 단계 목록의 위치(진행 중인 칸, 없으면 끝난 칸 수)를 모은다 */
async function stagePositions(page: Page, timeout: number) {
  const seen: { pos: number; text: string }[] = [];
  const end = Date.now() + timeout;
  while (Date.now() < end && !page.url().includes('/result')) {
    const s = await page
      .evaluate(() => {
        const ol = document.querySelector('ol.steps');
        if (!ol) return null;
        const items = [...ol.querySelectorAll(':scope > li')];
        const now = items.findIndex((li) => li.classList.contains('now'));
        const done = items.filter((li) => li.classList.contains('done')).length;
        return { pos: now >= 0 ? now : done, text: (ol as HTMLElement).innerText };
      })
      .catch(() => null);
    if (s && seen.at(-1)?.text !== s.text) seen.push(s);
    await sleep(250);
  }
  return seen;
}

/** 화면의 남은 시간 문장이 서버가 준 근거와 맞는지 */
function agrees(text: string, job: SearchJob) {
  const basis = job.timeEstimate?.basis;
  const progress = job.candidates.find((c) => c.state === 'training')?.progress;
  if (progress?.state === 'done') return text.includes('후보 검증 결과 확인 중 · 남은 시간 미정');
  if (basis === 'estimating') {
    if ((job.elapsedSeconds ?? 0) < 30) return text.includes('남은 시간 계산 중');
    if (job.candidates.some((c) => c.state === 'queued'))
      return text.includes('전체 남은 시간 미정 · 다음 후보의 소요 시간을 아직 알 수 없습니다.');
    return text.includes(
      progress?.stage === 'training'
        ? '남은 시간 미정 · 회차별 진행 기록이 더 필요합니다.'
        : '남은 시간 미정 · 첫 학습 기록을 기다립니다.',
    );
  }
  if (basis === 'finishing') return text.includes('모델 검증·저장 중 · 남은 시간 미정');
  if (basis === 'pace')
    return (
      LEFT.test(text) &&
      text.includes('지금까지의 진행 속도 기준') &&
      text.includes('최종 검증·저장 시간 제외')
    );
  if (basis === 'history') return LEFT.test(text) && text.includes('같은 조건의 지난 학습 기준');
  return true;
}

test('자동 학습과 검사: 서버가 잰 지난 시간·남은 시간·처리 속도를 모든 화면이 같게 보인다', async ({
  page,
}) => {
  test.setTimeout(1_500_000);
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const projectId = await seedGoodBad('e2e 남은 시간 (여러 후보)', 16);

  // 1. 자동 학습: 전체 경과·남은 시간, 지금 후보의 시간, 서버에서 이어진다는 안내
  await page.goto(`/p/${projectId}/train`);
  await confirmScratchStart(page);
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('모델 학습 중', {
    timeout: 60_000,
  });
  const time = page.getByTestId('training-time');
  await expect(time).toContainText(/전체 경과 시간 \d\d:\d\d/);
  await expect(time).toContainText(/남은 시간 계산 중|남음|남은 시간 미정/);
  await expect(
    page.getByText(
      '이 화면을 닫거나 서버가 다시 시작되어도 자동 학습은 서버에서 남은 후보를 이어서 학습합니다.',
    ),
  ).toBeVisible();
  const project = await api<{ latestSearchId: string | null }>(`/projects/${projectId}`);
  const searchId = project.latestSearchId as string;
  expect(searchId).toBeTruthy();
  // 화면의 문장과 서버의 근거가 같은 순간에 맞는다 (같은 값을 쓴다). 숫자가 나오면 근거도 함께 나온다.
  let matched = 0;
  let sawNumber = false;
  for (let i = 0; i < 120 && matched < 3; i++) {
    const before = await api<SearchJob>(`/projects/${projectId}/jobs/${searchId}`);
    if (!['queued', 'running'].includes(before.state)) break;
    const text = (await time.textContent()) ?? '';
    // 대기 중에는 남은 시간을 약속하지 않는다. 배정 뒤 처리 시간 대조에서 대기 표본을 성공으로 세지 않는다.
    if (text.includes('장치가 배정되면')) {
      expect(text).toContain('장치가 배정되면 남은 시간을 계산합니다.');
      expect(text).not.toMatch(LEFT);
      expect(text).not.toContain('마무리하는 중');
      expect(text).not.toContain('모델 검증·저장 중');
      if (before.candidates.some((c) => c.state === 'training' && c.progress?.state === 'queued')) {
        expect(before.timeEstimate?.basis).toBe('estimating');
        expect(before.timeEstimate?.remainingSeconds).toBeNull();
      }
      await sleep(2_000);
      continue;
    }
    const after = await api<SearchJob>(`/projects/${projectId}/jobs/${searchId}`);
    if (before.timeEstimate?.basis === after.timeEstimate?.basis) {
      expect(agrees(text, after), `${text} ↔ ${after.timeEstimate?.basis}`).toBe(true);
      matched += 1;
      sawNumber ||= LEFT.test(text);
    }
    await sleep(2_000);
  }
  expect(matched).toBeGreaterThan(0);
  // 후보 시험 화면도 같은 서버 값을 보인다
  await page.goto(`/p/${projectId}/train/advanced/search`);
  await confirmScratchStart(page);
  const search = page.locator('#main').getByRole('region', { name: '후보 시험' });
  const searchTime = search.getByTestId('search-time');
  const state = (await api<SearchJob>(`/projects/${projectId}/jobs/${searchId}`)).state;
  if (['queued', 'running'].includes(state)) {
    await expect(searchTime).toContainText(/전체 경과 시간 \d\d:\d\d/);
    await expect(searchTime).toContainText(/남은 시간 계산 중|남음|남은 시간 미정/);
  }
  // 끝나면 결과로 간다. 끝난 자동 학습은 지난 시간만 남고 남은 시간은 말하지 않는다.
  // 기다리는 동안 단계 표시가 앞으로만 가는지 본다 (후보가 바뀌어도 첫 칸으로 돌아가지 않는다)
  await page.goto(`/p/${projectId}/train`);
  const positions = await stagePositions(page, 900_000);
  for (let i = 1; i < positions.length; i++)
    expect(
      positions[i]!.pos,
      `${positions[i - 1]!.text}\n→\n${positions[i]!.text}`,
    ).toBeGreaterThanOrEqual(positions[i - 1]!.pos);
  await expect(page).toHaveURL(/\/result$/, { timeout: 60_000 });
  const done = await api<SearchJob>(`/projects/${projectId}/jobs/${searchId}`);
  expect(done.state).toBe('done');
  expect(done.timeEstimate?.basis).toBe('done');
  expect(done.timeEstimate?.remainingSeconds ?? null).toBeNull();
  expect(done.elapsedSeconds ?? 0).toBeGreaterThan(0);
  test.info().annotations.push({
    type: 'search',
    description: `elapsed ${done.elapsedSeconds}s, number seen while running: ${sawNumber}, candidates ${done.candidates.length}, stage samples ${positions.length}`,
  });

  // 2. 폴더 검사: 처리 속도와 남은 시간이 진행 줄 아래에 나온다
  rmSync(inspectIn(), { recursive: true, force: true });
  mkdirSync(inspectIn(), { recursive: true });
  writeInspectionPhotos(inspectIn(), 1500, false);
  await (await resultInspection(page)).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('폴더 검사');
  await page.getByRole('radio', { name: '서버 폴더' }).check({ force: true });
  await page.getByLabel('서버에 등록된 입력 폴더').selectOption('라인 1 입고');
  await page.getByRole('button', { name: '검사 시작', exact: true }).click();
  await expect(page).toHaveURL(/\/operate\/inspect\/[^/]+$/);
  const pace = page.getByTestId('inspection-pace');
  await expect(pace).toContainText(/처리 속도: 분당 [\d.,]+장 · (약 \d+분 남음|1분 미만 남음)/, {
    timeout: 60_000,
  });
  await capture(page, 'inspection-pace');
  await page.getByRole('button', { name: '검사 중지' }).click();
  await page.getByRole('alertdialog').getByRole('button', { name: '중지', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toContainText('검사를 중지했', {
    timeout: 60_000,
  });
  await expect(pace).toHaveCount(0);

  // 3. 올린 사진 검사: 서버가 세 장을 처리한 뒤부터 처리 속도를 잰다
  const { activeModelId, latestModelId } = await api<{
    activeModelId: string | null;
    latestModelId: string | null;
  }>(`/projects/${projectId}`);
  const model = activeModelId ?? latestModelId;
  const form = new FormData();
  for (let i = 0; i < 400; i++)
    form.append('files', new Blob([new Uint8Array(partImage(7000 + i, i % 3 === 0))]), `u${i}.png`);
  const res = await fetch(
    `${backend()}/api/v2/projects/${projectId}/models/${model}/inspections/upload`,
    {
      method: 'POST',
      headers: { 'X-Vision-Token': token() },
      body: form,
    },
  );
  expect(res.status).toBe(202);
  const { id: runId } = (await res.json()) as { id: string };
  let measured: InspectionRun['pace'] | null = null;
  const seen = new Set<string>();
  for (let i = 0; i < 600 && !measured; i++) {
    const run = await api<InspectionRun>(`/projects/${projectId}/inspections/${runId}`);
    if (run.pace) seen.add(run.pace.basis);
    if (run.pace?.basis === 'measured') measured = run.pace;
    if (!['accepted', 'running'].includes(run.state)) break;
    await sleep(100);
  }
  expect(measured, `pace bases seen: ${[...seen].join(',')}`).not.toBeNull();
  expect(measured?.photosPerMinute ?? 0).toBeGreaterThan(0);
  expect(measured?.remainingSeconds ?? -1).toBeGreaterThanOrEqual(0);
  await api(`/projects/${projectId}/inspections/${runId}/cancel`, {});
  expect(errors).toEqual([]);
});

async function capture(page: Page, name: string) {
  const dir = process.env.MV_CAPTURE_DIR;
  if (!dir) return;
  mkdirSync(dir, { recursive: true });
  for (const scheme of ['light', 'dark'] as const) {
    await page.emulateMedia({ colorScheme: scheme });
    await page.screenshot({ path: `${dir}/progress-${name}-${scheme}.png`, fullPage: true });
  }
  await page.emulateMedia({ colorScheme: 'light' });
}
