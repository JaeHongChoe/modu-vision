import { mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test, type Locator, type Page } from '@playwright/test';
import type { RoutingForecast } from '../src/api/routingForecast';
import { evidence } from '../src/messages.evidence';
import { result2 } from '../src/messages.result2';
import { rounds } from '../src/messages.rounds';
import { trainingState } from '../src/messages.trainingState';
import { weak } from '../src/messages.weak';
import { png } from './images';
import { api, seedDetection, untilWhileMoving, upload } from './site-helpers';

/**
 * 사전 학습 파일이 없을 때와 사진이 적을 때 화면이 사실을 말하는지 진짜 백엔드로 두 화면 크기에서 본다 (R161·R198·R224·S360).
 * 빠른 분류의 파일은 서버마다 있거나 없다. 있으면 사진이 적다는 안내를, 없으면 처음부터 학습한다는 안내를 검사한다.
 * MV_CAPTURE_DIR을 주면 화면을 그 폴더(저장소 밖)에 남긴다.
 */
const CAPTURE = process.env.MV_CAPTURE_DIR;
const SIZES = [
  { width: 1366, height: 768 },
  { width: 1920, height: 1080 },
];

/** 두 크기에서 문장이 보이고 화면이 옆으로 넘치지 않는다. */
async function atBothSizes(page: Page, name: string, at: Locator) {
  for (const size of SIZES) {
    await page.setViewportSize(size);
    await at.scrollIntoViewIfNeeded();
    await expect(at).toBeVisible();
    const box = (await at.boundingBox())!;
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.x + box.width).toBeLessThanOrEqual(size.width);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(
      size.width,
    );
    if (!CAPTURE) continue;
    mkdirSync(CAPTURE, { recursive: true });
    await at.evaluate((el) => el.scrollIntoView({ block: 'center' }));
    await page.screenshot({
      path: join(CAPTURE, `${name}-${size.width}.png`),
      animations: 'disabled',
    });
  }
}

const COLOURS: Record<string, [number, number, number]> = {
  양품: [110, 130, 60],
  긁힘: [200, 60, 50],
  찍힘: [50, 80, 200],
};

/** 이름표마다 each장. 이름표끼리 색이 뚜렷이 달라 짧은 학습으로도 배운다. */
async function project(name: string, labels: string[], each = 24) {
  const { id } = await api<{ id: string }>('/projects', { name, task: 'classification' });
  await upload(
    id,
    labels.flatMap((label, k) =>
      Array.from({ length: each }, (_, i) => {
        const [r, g, b] = COLOURS[label]!;
        const mark = k * each + i;
        return {
          name: `${mark}.png`,
          path: `${label}/${mark}.png`,
          buffer: png(64, (x, y) => (x + y * 64 === mark ? [0, 0, 0] : [r + (i % 8), g, b])),
        };
      }),
    ),
  );
  await api(`/projects/${id}`, { normalLabel: '양품' }, 'PATCH');
  return id;
}

type Estimate = {
  fromNothing: { reason: keyof typeof rounds.scratch.cause; rounds: number } | null;
};
const fromNothing = async (id: string) =>
  (await api<Estimate>(`/projects/${id}/training/estimate?speed=fast`)).fromNothing;

async function train(id: string, body: object) {
  const job = await api<{ id: string }>(`/projects/${id}/training`, {
    speed: 'fast',
    confirmations: ['pretrained_required'],
    ...body,
  });
  const ended = await untilWhileMoving(
    '학습',
    () =>
      api<{ state: string; stage?: string | null; epoch?: number | null; step?: number | null }>(
        `/projects/${id}/jobs/${job.id}`,
      ),
    (j) => ['done', 'failed', 'stopped'].includes(j.state),
    (j) => [j.state, j.stage, j.epoch, j.step].join('|'),
    900_000,
  );
  expect(ended.state).toBe('done');
  return job.id;
}

for (const labels of [
  ['양품', '긁힘'],
  ['양품', '긁힘', '찍힘'],
]) {
  test(`이름표 ${labels.length}개: 학습 화면이 시작 전에 없는 파일이나 적은 사진을 말한다`, async ({
    page,
  }) => {
    const id = await project(`시작 전 안내 ${labels.length}`, labels);
    const facts = await fromNothing(id);
    test.info().annotations.push({ type: 'pretrained', description: facts?.reason ?? 'installed' });
    await page.goto(`/p/${id}/train`);
    const start = page.getByRole('button', { name: '학습 시작', exact: true });
    await expect(start).toBeVisible();
    const scratch = page.getByTestId('scratch-note');
    const few = page.locator('.warn', { hasText: weak.fewPhotos.title });
    if (facts) {
      await expect(scratch).toContainText(rounds.scratch.cause[facts.reason]('빠른 분류'));
      await expect(scratch).toContainText(rounds.scratch.result);
      await expect(scratch).toContainText(rounds.scratch.strength(facts.rounds));
      await expect(few).toHaveCount(0);
      await expect(page.getByText('학습 방식')).toHaveCount(0);
      await atBothSizes(page, `start-${labels.length}-nothing`, scratch);
    } else {
      // 장수가 같으면 어느 이름표를 들어도 맞다.
      const said = await few.textContent();
      expect(labels.filter((l) => said?.includes(weak.fewPhotos.body(l, 24)))).toHaveLength(1);
      await expect(scratch).toHaveCount(0);
      await expect(page.getByText('학습 방식')).toHaveCount(1);
      await atBothSizes(page, `start-${labels.length}-few`, few);
    }
    await expect(start).toBeEnabled();
  });
}

test('고급 학습: 모든 모델에 파일 상태가 있고, 가중치를 끄고 회차를 줄이면 짧다고 말한다', async ({
  page,
}) => {
  const id = await project('모델마다 파일 상태', ['양품', '긁힘']);
  const { models } = await api<{
    models: {
      model: string;
      pretrainedAvailable: boolean;
      weightLicence: { status: string };
    }[];
  }>(`/projects/${id}/training/catalogue`);
  await page.goto(`/p/${id}/train/advanced/settings`);
  const states = page.getByTestId('pretrained-file');
  await expect(states).toHaveCount(models.length);
  const { file } = rounds.installed;
  expect((await states.allTextContents()).sort()).toEqual(
    models
      .map((m) =>
        m.weightLicence.status === 'unused'
          ? file.unused
          : m.pretrainedAvailable
            ? file.yes
            : file.no,
      )
      .sort(),
  );
  await atBothSizes(page, 'model-files', states.first());

  // 이 서버는 가중치를 쓰지 않도록 띄워, 이 모델은 처음부터 학습한다.
  const main = page.locator('#main');
  await page
    .locator('.model-card')
    .filter({ has: page.locator('b', { hasText: '분류 경량형' }) })
    .click();
  await main.getByText('학습 설정 바꾸기').click();
  const short = page.getByTestId('short-scratch');
  await expect(short).toHaveCount(0);
  await main.getByLabel('최대 회차').fill('3');
  await expect(short).toContainText(rounds.scratch.shortTitle);
  await atBothSizes(page, 'short-scratch', short);
  await main.getByLabel('최대 회차').fill('');
  await expect(short).toHaveCount(0);
});

test('불량 위치 검출: 파일 없이 시작하기 전에 잰 결과를 말하고, 자세히 안에서 많은 사진의 한계를 말한다', async ({
  page,
}) => {
  const { id } = await seedDetection('검출 시작 전 안내', 20, 14);
  await page.goto(`/p/${id}/train`);
  const S = trainingState.pretrained;
  const note = page.locator('.warn', { hasText: S.title });
  await expect(note).toContainText(S.detection);
  await atBothSizes(page, 'detection-nothing', note);
  const notice = page.locator('.location-notice');
  await notice.getByText(result2.location.details, { exact: true }).click();
  const boards = notice.getByText(trainingState.location.boards);
  await expect(boards).toBeVisible();
  await atBothSizes(page, 'detection-details', boards);
  const oneLabel = notice.getByText(trainingState.location.oneLabel);
  await atBothSizes(page, 'detection-one-label', oneLabel);
});

/** 결과 화면이 보류의 까닭을 말하고 불량 사진을 더 넣으라고 하지 않는다. */
async function heldBy(page: Page, id: string, model: string, reason: string) {
  const forecast = await api<RoutingForecast>(`/projects/${id}/models/${model}/routing-forecast`);
  expect([forecast.held, forecast.holdReason]).toEqual([true, reason]);
  await page.setViewportSize(SIZES[0]!);
  await page.goto(`/p/${id}/result`);
  const strip = page.getByTestId('decision-strip');
  await expect(strip).toContainText(result2.decision.verdictWhyNeverOpens, { timeout: 120_000 });
  await atBothSizes(page, `held-${reason}`, strip);
  const main = page.locator('#main');
  await expect(main).toContainText(evidence.summary.held[reason]!);
  await expect(main.getByRole('button', { name: '불량 사진 추가' })).toHaveCount(0);
  const said = main.getByText(evidence.summary.held[reason]!).first();
  if (await said.isVisible()) await atBothSizes(page, `held-${reason}-why`, said);
}

test('이름표가 셋인 모델의 결과 화면은 보류의 까닭으로 이름표 수를 말한다', async ({ page }) => {
  test.setTimeout(1_200_000);
  const id = await project('이름표 셋의 결과', ['양품', '긁힘', '찍힘']);
  test.skip(Boolean(await fromNothing(id)), '빠른 분류의 파일이 필요하다');
  await heldBy(page, id, await train(id, {}), 'more_than_two_labels');
});

test('처음부터 학습한 모델의 결과 화면은 보류의 까닭으로 없는 파일을 말한다', async ({ page }) => {
  test.setTimeout(1_200_000);
  const id = await project('처음부터 학습한 결과', ['양품', '긁힘']);
  const model = await train(id, {
    advanced: {
      model: 'efficientnet_b0',
      pretrained: false,
      inputSize: 128,
      batchSize: 4,
      learningRate: 0.01,
      epochs: 30,
      patience: 30,
      seed: 7,
    },
  });
  await heldBy(page, id, model, 'trained_from_nothing');
});
