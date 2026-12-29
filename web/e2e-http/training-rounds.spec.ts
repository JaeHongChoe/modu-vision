import { mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test, type Locator, type Page } from '@playwright/test';
import type { ModelComparison, SearchJob } from '../src/api/training';
import { training } from '../src/messages';
import { progress } from '../src/messages.progress';
import { rounds } from '../src/messages.rounds';
import { trainingState } from '../src/messages.trainingState';
import { png } from './images';
import {
  api,
  confirmScratchStart,
  resultWhileMoving,
  untilWhileMoving,
  upload,
} from './site-helpers';

/**
 * 모든 사진에 같은 답을 내는 모델 (S151·S152). 진짜 백엔드와 CPU 학습 엔진으로 걷는다.
 * MV_CAPTURE_DIR을 주면 화면을 두 크기로 그 폴더(저장소 밖)에 남긴다.
 */
const CAPTURE = process.env.MV_CAPTURE_DIR;
const SIZES = [
  { width: 1366, height: 768 },
  { width: 1920, height: 1080 },
];

async function capture(page: Page, name: string, at?: Locator) {
  if (!CAPTURE) return;
  mkdirSync(CAPTURE, { recursive: true });
  for (const size of SIZES) {
    await page.setViewportSize(size);
    await at?.evaluate((el) => el.scrollIntoView({ block: 'center' }));
    await page.screenshot({
      path: join(CAPTURE, `${name}-${size.width}.png`),
      animations: 'disabled',
    });
  }
}

/** 붉은 불량과 초록 양품. alike이면 두 종류가 같은 색이라 배울 것이 없다. */
async function project(name: string, alike: boolean) {
  const { id } = await api<{ id: string }>('/projects', {
    name,
    task: 'classification',
    variant: 'goodbad',
  });
  await upload(
    id,
    Array.from({ length: 48 }, (_, i) => {
      const good = i % 2 === 1;
      const [r, g, b] = good || alike ? [110, 130, 60] : [200, 60, 50];
      return {
        name: `${i}.png`,
        path: `${good ? '양품' : '불량'}/${i}.png`,
        buffer: png(64, (x, y) => (x + y * 64 === i ? [0, 0, 0] : [r + (i % 8), g, b])),
      };
    }),
  );
  // 양품 이름표를 정한 프로젝트에서만 놓친 불량과 과검출을 센다.
  await api(`/projects/${id}`, { normalLabel: '양품' }, 'PATCH');
  return id;
}

async function train(id: string, advanced: object) {
  const job = await api<{ id: string }>(`/projects/${id}/training`, {
    speed: 'fast',
    advanced: { model: 'efficientnet_b0', inputSize: 128, pretrained: false, seed: 7, ...advanced },
    confirmations: ['pretrained_required'],
  });
  const ended = await untilWhileMoving(
    '학습',
    () =>
      api<{
        state: string;
        stage?: string | null;
        epoch?: number | null;
        step?: number | null;
        error?: string | null;
      }>(`/projects/${id}/jobs/${job.id}`),
    (j) => ['done', 'failed', 'stopped'].includes(j.state),
    (j) => [j.state, j.stage, j.epoch, j.step].join('|'),
    600_000,
  );
  return { id: job.id, state: ended.state, error: ended.error ?? null };
}

test('첫 학습에서 구분하지 못하면 같은 작업에서 한 번 더 학습하고 중지할 수 있다', async ({
  page,
}) => {
  test.setTimeout(600_000);
  const id = await project('두 번째 시작', true);
  const job = await api<{ id: string }>(`/projects/${id}/training`, {
    speed: 'fast',
    advanced: {
      model: 'efficientnet_b0',
      inputSize: 128,
      pretrained: false,
      seed: 7,
      epochs: 5,
      learningRate: 0.000001,
    },
    confirmations: ['pretrained_required'],
  });
  const path = `/projects/${id}/jobs/${job.id}`;
  await page.goto(`/p/${id}/train`);
  const live = await untilWhileMoving(
    '두 번째 시작',
    () => api<{ state: string; engineStage: string; epoch: number; step: number }>(path),
    (j) => j.engineStage === 'scratch_second' || ['failed', 'done'].includes(j.state),
    (j) => [j.state, j.engineStage, j.epoch, j.step].join('|'),
    300_000,
  );
  expect(live.engineStage).toBe('scratch_second');
  expect(live.epoch).toBeGreaterThanOrEqual(5);
  const note = page.getByText(/시작값을 바꿔 한 번 더 학습하고 있습니다/);
  await expect(note).toBeVisible();
  await capture(page, 'second-start', note);
  await api(path + '/cancel', {});
  const stopped = await untilWhileMoving(
    '학습 중지',
    () => api<{ state: string }>(path),
    (j) => ['failed', 'done', 'stopped'].includes(j.state),
    (j) => j.state,
    120_000,
  );
  expect(stopped.state).toBe('stopped');
});

test('남길 회차가 없는 학습은 실패로 끝나고, 학습 화면과 오늘 화면이 까닭과 할 일을 말한다', async ({
  page,
}) => {
  test.setTimeout(900_000);
  const id = await project('배울 것이 없는 사진', true);
  // 회차를 비워 두면 100단계를 채우므로 우연히 가려낼 수 있다. 직접 넣은 짧은 회차는 그대로 남는다.
  expect((await train(id, { epochs: 5 })).state).toBe('failed');
  const { reason } = rounds.failure;
  // 할 일은 서버가 사전 학습 파일을 썼는지에 따라 고른다. 이 서버의 이 학습은 가중치를 끄고 시작했다.
  const run = (
    await api<{ items: { failure: { code: string; detail: string } }[] }>(
      `/projects/${id}/trainings`,
    )
  ).items[0]!;
  expect(run.failure.code).toBe('nothing_learned');
  expect(run.failure.detail.startsWith(reason)).toBe(true);
  // 서버는 관리자가 아닌 사람의 문장을 보낸다. 로그인이 없는 이 서버의 화면은 관리자에게 하는 말을 보인다 (S484).
  const { member, admin } = rounds.failure.fromNothing;
  expect(run.failure.detail).toContain(member);
  const next = run.failure.detail.slice(reason.length).trim().replace(member, admin);
  expect(next).toMatch(/십시오\.$/);

  await page.setViewportSize(SIZES[0]!);
  await page.goto(`/p/${id}/train`);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(/실패/);
  const note = page.locator('#main .training-note').first();
  await expect(note).toContainText(reason);
  await expect(note).toContainText(next);
  // 좁은 칸에는 원인만 있고, 할 일은 단추를 눌러 본다 (S359).
  const row = page.locator('.training-history tbody tr').first();
  await expect(row).toContainText(reason);
  await expect(row).not.toContainText(next);
  await capture(page, 'failed-train');
  await row.getByRole('button', { name: trainingState.history.showNext }).click();
  const advice = page.getByRole('region', { name: /의 원인과 할 일$/ });
  await expect(advice).toContainText(next);
  await capture(page, 'failed-history', advice);
  await row.getByRole('button', { name: trainingState.history.hideNext }).click();
  await expect(advice).toHaveCount(0);

  // 문장이 가리키는 곳에 첫 모델 없이도 갈 수 있고, 거기에 설치 상태가 있다.
  const entry = page.getByRole('region', { name: rounds.installed.title });
  await expect(entry).toContainText(rounds.installed.lead);
  await capture(page, 'failed-entry', entry);
  await entry.getByRole('button', { name: '고급', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('고급 학습');
  const list = page.locator('.model-choice');
  const fast = list.locator('.model-card', { hasText: '빠른 분류' }).first();
  await expect(fast).toBeVisible();
  await capture(page, 'failed-models', fast);

  await page.goto('/');
  await expect(page.locator('#main section[aria-labelledby="home-training"]')).toContainText(
    reason,
  );
  await expect(page.locator('#main section[aria-labelledby="home-training"]')).toContainText(next);
  await capture(page, 'failed-home');
});

test('양품을 모두 불량으로 본 모델은 비교표의 맨 아래에 붉은 표시로 있다', async ({ page }) => {
  test.setTimeout(1_500_000);
  const id = await project('비교할 두 모델', false);
  const learned = { batchSize: 4, learningRate: 0.01, epochs: 30, patience: 30 };
  // 이렇게 작은 학습은 시작값과 장비에 따라 배우지 못하고 끝나기도 한다. 비교할 두 모델이 생길 때까지 시작값을 바꾼다.
  const ended: Awaited<ReturnType<typeof train>>[] = [];
  for (const seed of [7, 8, 1, 2, 3]) {
    if (ended.filter((job) => job.state === 'done').length === 2) break;
    ended.push(await train(id, { ...learned, seed }));
  }
  const [first, second] = ended.filter((job) => job.state === 'done');
  if (!first || !second) throw new Error(`두 모델을 만들지 못했습니다: ${JSON.stringify(ended)}`);

  // 이제 학습은 이런 모델을 남기지 않는다. 진짜 비교 응답에서 답만 바꾼다: 첫 모델은 모두 불량(불량 사진은
  // 확신도가 낮아 재검), 둘째 모델은 모두 정답.
  // 작은 모델의 실제 답은 장비마다 조금씩 달라 표시까지 미리 정할 수 없다.
  let answer: ModelComparison | undefined;
  await page.route('**/models/compare', async (route) => {
    const response = await route.fetch({ timeout: 600_000 });
    const body = (await response.json()) as ModelComparison;
    if (response.status() === 200) {
      const good = new Set(body.photos?.filter((p) => !p.defective).map((p) => p.id));
      const goods = good.size;
      const kinds = new Map(body.photos?.map((p) => [p.id, p.truth?.[0]]));
      const defect = body.photos?.find((p) => p.defective)?.truth?.[0];
      body.models = body.models.map((m) => {
        const useless = m.modelId === first.id;
        return {
          ...m,
          missed: 0,
          misclassifiedDefects: 0,
          falseRejects: useless ? goods : 0,
          review: useless ? kinds.size - goods : 0,
          wrong: useless ? goods : 0,
          photos: m.photos?.map((c) => {
            const verdict = good.has(c.photoId)
              ? useless
                ? 'NG'
                : 'OK'
              : useless
                ? 'REVIEW'
                : 'NG';
            return {
              ...c,
              prediction: useless ? defect : kinds.get(c.photoId),
              verdict,
              modelVerdict: verdict,
              missed: false,
              misclassifiedDefect: false,
            };
          }),
        };
      }) as ModelComparison['models'];
      answer = body;
    }
    await route.fulfill({ response, json: body });
  });
  await page.setViewportSize(SIZES[0]!);
  await page.goto(`/p/${id}/operate/model`);
  const picks = page
    .getByRole('table', { name: '완료한 모델' })
    .getByRole('checkbox', { name: /비교에 넣기/ });
  await expect(picks).toHaveCount(2);
  for (const pick of await picks.all()) await pick.check();
  await page.getByRole('button', { name: '선택한 모델 비교' }).click();
  const rows = page.getByRole('table', { name: '모델별 비교' }).locator('tbody tr');
  await expect(rows).toHaveCount(2, { timeout: 600_000 });

  const short = (model: string) => model.replace(/^job_/, '').slice(0, 6);
  const goods = answer!.photos!.filter((p) => !p.defective).length;
  expect(goods).toBeGreaterThan(0);
  await expect(rows.nth(0)).toContainText(short(second.id));
  await expect(rows.nth(0)).toContainText('놓친 불량 공동 최소');
  await expect(rows.nth(0)).toContainText('동률 중 과검출 최소');
  await expect(rows.nth(1)).toContainText(short(first.id));
  await expect(rows.nth(1).locator('.pill.bad')).toHaveText(rounds.compare.everyGood(goods));
  await expect(rows.nth(1)).not.toContainText('최소');
  await page.getByRole('heading', { name: /^모델 비교 / }).scrollIntoViewIfNeeded();
  await capture(page, 'compare');
  const caution = page.getByText(rounds.compare.reviewAdvice);
  await expect(caution).toContainText(short(first.id));
  await expect(caution).not.toContainText(short(second.id));
  await caution.scrollIntoViewIfNeeded();
  await capture(page, 'compare-lower');
});

test('자동 학습의 마지막 후보가 실패해도 단계 목록은 검증 칸에 머문다', async ({ page }) => {
  test.setTimeout(900_000);
  const id = await project('마지막 후보의 실패 (여러 후보)', true);
  const { default: first } = await api<{ default: string }>(`/projects/${id}/training/catalogue`);
  test.skip(first !== 'frozen_resnet18', '첫 후보가 끝까지 학습하려면 빠른 분류의 파일이 필요하다');
  // 마지막 후보가 실패하고 자동 학습 전체가 끝나기까지는 잠깐이다. 그 사이의 진짜 응답을 볼 때까지 붙든다.
  // 처음부터 학습하는 마지막 후보는 100단계를 채우면 이 사진에서도 배우기도 한다. 붙든 응답에서는 언제나 실패로 둔다.
  let hold = true;
  let running: SearchJob | undefined;
  await page.route(`**/projects/${id}/jobs/search_*`, async (route) => {
    const response = await route.fetch();
    const body = (await response.json()) as SearchJob;
    const last = body.candidates.at(-1);
    if (last?.jobId && last.state === 'training' && last.progress)
      running = {
        ...body,
        candidates: [
          ...body.candidates.slice(0, -1),
          { ...last, progress: { ...last.progress, state: 'failed' } },
        ],
      };
    const ended = ['done', 'failed'].includes(body.state);
    await route.fulfill({ response, json: hold && ended && running ? running : body });
  });
  await page.setViewportSize(SIZES[0]!);
  await page.goto(`/p/${id}/train`);
  await confirmScratchStart(page);
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  const { latestSearchId } = await untilWhileMoving(
    '자동 학습 접수',
    () => api<{ latestSearchId: string | null }>(`/projects/${id}`),
    (p) => Boolean(p.latestSearchId),
    (p) => String(p.latestSearchId),
    60_000,
  );
  const ended = await untilWhileMoving(
    '자동 학습',
    () => api<SearchJob>(`/projects/${id}/jobs/${latestSearchId}`),
    (j) => ['done', 'failed', 'stopped'].includes(j.state),
    (j) => [j.state, ...j.candidates.map((c) => `${c.state}${c.progress?.epoch ?? ''}`)].join('|'),
    600_000,
  );
  expect(ended.state).toBe('done');
  // 첫 후보는 끝까지 학습했고 고른 모델이다. 마지막 후보가 정말 실패했으면 배운 것이 없다는 까닭으로만이다.
  // 실패한 후보를 고르지 않는 규칙은 backend/tests/test_search_after_a_failed_candidate.py가 정해진 답으로 본다.
  const [one, two, ...more] = ended.candidates;
  expect(more).toEqual([]);
  expect(one!.state).toBe('done');
  expect(['done', 'failed']).toContain(two!.state);
  if (two!.state === 'failed') {
    expect(two!.failure!.code).toBe('nothing_learned');
    expect(ended.selectedModelId).toBe(one!.jobId);
  }
  expect([one!.jobId, two!.jobId]).toContain(ended.selectedModelId);
  const now = page.locator('ol.steps > li.now');
  await expect(now).toContainText(progress.selecting);
  // 붙든 동안 여러 번 다시 읽어도 앞 칸으로 돌아가지 않는다.
  for (let i = 0; i < 6; i++) {
    await page.waitForTimeout(500);
    await expect(now).toContainText('검증');
  }
  await capture(page, 'steps-last-failed');
  hold = false;
  await expect(page).toHaveURL(/\/result$/, { timeout: 60_000 });
});

test('샘플은 사전 학습 파일이 있든 없든 자동 학습이 모델로 끝난다', async ({ page }) => {
  test.setTimeout(4 * 600_000 + 300_000);
  // 샘플은 사용자마다 하나다. 다른 검사가 이미 학습해 두었으면 지우고 첫 학습부터 걷는다.
  const left = await api<{ id: string }>('/sample-project', {});
  await api(`/projects/${left.id}`, undefined, 'DELETE');
  await page.setViewportSize(SIZES[0]!);
  await page.goto('/');
  await page.getByRole('button', { name: '샘플로 시작' }).click();
  await expect(page).toHaveURL(/\/p\/[^/]+\/data$/);
  const id = /\/p\/([^/]+)\//.exec(page.url())![1]!;
  expect(id).not.toBe(left.id);
  await page.goto(`/p/${id}/train`);
  await confirmScratchStart(page);
  // 파일 없이 처음부터 시작하는 학습은 길이가 하나라 후보도 하나다 (R161).
  const fromNothing = (await page.getByTestId('scratch-note').count()) > 0;
  await capture(page, 'sample-start');
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(/모델 학습 중/);
  await capture(page, 'sample-running');
  await resultWhileMoving(page, 600_000);
  await expect(page).toHaveURL(/\/result$/);
  const { latestSearchId } = await api<{ latestSearchId: string }>(`/projects/${id}`);
  const search = await api<SearchJob>(`/projects/${id}/jobs/${latestSearchId}`);
  // 이 서버에는 빠른 분류의 파일만 있다. 다른 후보는 처음부터 시작하게 되어 계획에 없다 (R283).
  expect(search.candidates.map((c) => c.state)).toEqual(['done']);
  expect(search.singleReason).toBe(fromNothing ? 'from_nothing' : 'others_from_nothing');
  test.info().annotations.push({ type: 'sample', description: `${search.elapsedSeconds}s` });
  await expect(page.getByTestId('decision-strip')).toBeVisible({ timeout: 120_000 });
  await capture(page, 'sample-result');
  // 학습 뒤의 고급 학습 화면이 모델이 하나인 진짜 까닭을 말한다 (S479).
  await page.goto(`/p/${id}/train/advanced/search`);
  const why = page.getByText(
    training.singleBaseline[fromNothing ? 'from_nothing' : 'others_from_nothing'],
  );
  await expect(why).toBeVisible({ timeout: 60_000 });
  await capture(page, 'sample-single', why);
  await expect(page.getByText(training.singleBaseline.other)).toHaveCount(0);
});
