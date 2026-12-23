import { mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test, type Page } from '@playwright/test';
import type { ModelComparison } from '../src/api/training';
import { rounds } from '../src/messages.rounds';
import { png } from './images';
import { api, untilWhileMoving, upload } from './site-helpers';

/**
 * 모든 사진에 같은 답을 내는 모델 (S151·S152). 진짜 백엔드와 CPU 학습 엔진으로 걷는다.
 * MV_CAPTURE_DIR을 주면 화면을 두 크기로 그 폴더(저장소 밖)에 남긴다.
 */
const CAPTURE = process.env.MV_CAPTURE_DIR;
const SIZES = [
  { width: 1366, height: 768 },
  { width: 1920, height: 1080 },
];

async function capture(page: Page, name: string) {
  if (!CAPTURE) return;
  mkdirSync(CAPTURE, { recursive: true });
  for (const size of SIZES) {
    await page.setViewportSize(size);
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
      api<{ state: string; stage?: string | null; epoch?: number | null; step?: number | null }>(
        `/projects/${id}/jobs/${job.id}`,
      ),
    (j) => ['done', 'failed', 'stopped'].includes(j.state),
    (j) => [j.state, j.stage, j.epoch, j.step].join('|'),
    600_000,
  );
  return { id: job.id, state: ended.state };
}

test('남길 회차가 없는 학습은 실패로 끝나고, 학습 화면과 오늘 화면이 까닭과 할 일을 말한다', async ({
  page,
}) => {
  test.setTimeout(900_000);
  const id = await project('배울 것이 없는 사진', true);
  expect((await train(id, {})).state).toBe('failed');
  const said = `${rounds.failure.reason} ${rounds.failure.nextFromNothing}`;

  await page.setViewportSize(SIZES[0]!);
  await page.goto(`/p/${id}/train`);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(/실패/);
  const note = page.locator('#main .training-note').first();
  await expect(note).toContainText(said);
  await expect(page.locator('.training-history tbody tr').first()).toContainText(said);
  await capture(page, 'failed-train');

  await page.goto('/');
  await expect(page.locator('#main section[aria-labelledby="home-training"]')).toContainText(said);
  await capture(page, 'failed-home');
});

test('양품을 모두 불량으로 본 모델은 비교표의 맨 아래에 붉은 표시로 있다', async ({ page }) => {
  test.setTimeout(1_500_000);
  const id = await project('비교할 두 모델', false);
  const learned = { batchSize: 4, learningRate: 0.01, epochs: 30, patience: 30 };
  const first = await train(id, learned);
  const second = await train(id, { ...learned, seed: 8 });
  expect([first.state, second.state]).toEqual(['done', 'done']);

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
