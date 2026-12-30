import { mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test, type Locator, type Page } from '@playwright/test';
import type { FieldSettings, InspectionPage } from '../src/api/generated';
import type { RoutingForecast } from '../src/api/routingForecast';
import { inspection as inspectionText, train as trainText } from '../src/messages';
import { evidence, holdAdvice } from '../src/messages.evidence';
import { result2 } from '../src/messages.result2';
import { rounds } from '../src/messages.rounds';
import { sbStart } from '../src/messages.sbStart';
import { trainingState } from '../src/messages.trainingState';
import { weak } from '../src/messages.weak';
import { png } from './images';
import { api, call, seedDetection, untilWhileMoving, upload } from './site-helpers';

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
  초록: [110, 130, 60],
  빨강: [200, 60, 50],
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
  await api(`/projects/${id}`, { normalLabel: labels[0] }, 'PATCH');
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
  // 학습이 끝나지 못했으면 서버가 말한 까닭을 시험 결과에 남긴다.
  expect(ended.state, JSON.stringify(ended).slice(0, 600)).toBe('done');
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
    let sums = 0;
    page.on('request', (request) => {
      if (request.url().includes('/training/estimate?automaticRuns=')) sums++;
    });
    test.info().annotations.push({ type: 'pretrained', description: facts?.reason ?? 'installed' });
    await page.goto(`/p/${id}/train`);
    const start = page.getByRole('button', { name: '학습 시작', exact: true });
    await expect(start).toBeVisible();
    // 안내는 접혀 있고, 부족한 것은 단추 위의 줄이 먼저 말한다
    await expect(page.locator('.recap')).toContainText(facts ? '사전 학습 파일' : '40장 이상 권장');
    await page.getByText('학습 방식과 안내').click();
    const scratch = page.getByTestId('scratch-note');
    const few = page.locator('.warn', { hasText: weak.fewPhotos.title });
    if (facts) {
      await expect(scratch).toContainText(rounds.scratch.cause[facts.reason]('빠른 분류'));
      // 빠른 분류의 파일은 이름표 수와 관계없이 자동 합격까지 연다.
      await expect(scratch).toContainText(rounds.scratch.result);
      await expect(scratch).toContainText(rounds.scratch.strength(facts.rounds));
      await expect(few).toHaveCount(0);
      await expect(page.getByRole('radiogroup', { name: '학습 강도' })).toHaveCount(0);
      await atBothSizes(page, `start-${labels.length}-nothing`, scratch);
    } else {
      // 장수가 같으면 어느 이름표를 들어도 맞다.
      const said = await few.textContent();
      expect(labels.filter((l) => said?.includes(weak.fewPhotos.body(l, 24)))).toHaveLength(1);
      await expect(scratch).toHaveCount(0);
      // 이 서버에는 다른 후보의 파일이 없어 모델은 하나다. 강도 대신 까닭을 말한다 (R283).
      await expect(page.getByRole('radiogroup', { name: '학습 강도' })).toHaveCount(0);
      await expect(page.getByText(sbStart.defaultStrength('보통'))).toBeVisible();
      await atBothSizes(page, `start-${labels.length}-few`, few);
    }
    await expect(start).toBeEnabled();
    await expect(start).toBeInViewport({ ratio: 1 });
    expect(sums).toBe(0);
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
  // 필요한 것과 한계는 접힌 안내 안에 있다. 시작을 막는 것과 확인할 것만 밖에 있다.
  await page.locator('details.train-details > summary').click();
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
  // 예상량을 받지 못해도 첫 카드가 근거가 모자란다고 말하지 않는다: 답은 하나다 (S478).
  const forecastUrl = '**/routing-forecast*';
  await page.route(forecastUrl, (route) => route.fulfill({ status: 503, body: '{}' }));
  await page.reload();
  await expect(strip).toContainText(result2.decision.verdictWhyNeverOpens, { timeout: 120_000 });
  await expect(strip).not.toContainText(result2.decision.verdictWhy.held);
  await page.unroute(forecastUrl);
  await page.reload();
  const main = page.locator('#main');
  await expect(main).toContainText(evidence.summary.held[reason]!);
  await expect(main.getByRole('button', { name: '불량 사진 추가' })).toHaveCount(0);
  const said = main.getByText(evidence.summary.held[reason]!).first();
  if (await said.isVisible()) await atBothSizes(page, `held-${reason}-why`, said);
  const advice = holdAdvice(reason, forecast.remedy);
  await page.getByRole('button', { name: evidence.details }).first().click();
  await expect(page.getByRole('button', { name: evidence.details, expanded: true })).toHaveCount(1);
  await expect(main.getByText(advice)).toHaveCount(0);
  await expect(main).toContainText(evidence.summary.held[reason]!);
  await sameAnswerElsewhere(page, id, model, reason, advice);
}

/** 재검의 이유, 운영 모델 지정 창, 보고서 첫 쪽이 결과 화면과 같은 답을 한다 (S478). */
async function sameAnswerElsewhere(
  page: Page,
  id: string,
  model: string,
  reason: string,
  advice: string,
) {
  await page.goto(`/p/${id}/operate/model`);
  await page.getByRole('button', { name: '운영 모델로 지정…' }).first().click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog).toContainText(evidence.summary.held[reason]!, { timeout: 60_000 });
  await atBothSizes(page, `designate-${reason}`, dialog);
  await dialog.getByText(result2.designate.details, { exact: true }).click();
  // 이 버전에는 자동 합격을 여는 길이 없으므로 어느 화면도 그 길을 권하지 않는다. 뒤의 화면도 마저 본다.
  await expect.soft(dialog.getByText(advice)).toHaveCount(0);
  await expect(dialog).not.toContainText('30장');

  await api(`/projects/${id}/models/${model}/active`, { reason: '보류 이유 확인' }, 'PUT');
  const form = new FormData();
  const [r, g, b] = COLOURS['양품']!;
  for (const i of [1, 2, 3])
    form.append(
      'files',
      new Blob([new Uint8Array(png(64, (x) => [r + i, g, b + (x === i ? 9 : 0)]))]),
      `입고-${i}.png`,
    );
  const run = await call<{ id: string }>(`/projects/${id}/models/${model}/inspections/upload`, {
    method: 'POST',
    body: form,
  });
  const inspection = `/projects/${id}/inspections/${run.body.id}`;
  await expect
    .poll(async () => (await api<{ state: string }>(inspection)).state, { timeout: 180_000 })
    .toMatch(/completed|needs_review/);
  const { items } = await api<{ items: { name: string; passHoldReason: string | null }[] }>(
    `${inspection}/photos`,
  );
  // 모델이 양품으로 본 사진만 이 이유를 가진다. 짧은 학습은 모두 불량으로 볼 수도 있다.
  const held = items.find((p) => p.passHoldReason === reason);
  test.info().annotations.push({ type: 'held-photo', description: String(held?.name) });
  if (held) {
    await page.goto(`/p/${id}/operate/inspect/${run.body.id}`);
    await page.getByText(held.name, { exact: true }).first().click();
    const why = page.getByText(inspectionText.reasons[reason]!).first();
    await atBothSizes(page, `photo-${reason}`, why);
    await expect(page.getByText(inspectionText.reasons.pass_candidate_held!)).toHaveCount(0);
  }

  // 설정 화면도 자동 합격을 여는 길을 권하지 않는다.
  await page.goto(`/p/${id}/settings`);
  await expect(page.locator('#pass-targets')).toBeVisible();
  await expect(page.getByText(advice)).toHaveCount(0);
  // 다시 학습할 때 후보가 하나인 까닭이 파일이면 학습 강도 대신 그 계획을 말한다 (R283).
  const { singleReason } = await api<{ singleReason: string | null }>(
    `/projects/${id}/training/estimate?speed=fast`,
  );
  if (singleReason === 'others_from_nothing') {
    await page.goto(`/p/${id}/train`);
    await page.locator('details.train-details > summary').click();
    await atBothSizes(page, `again-${reason}`, page.getByText(trainText.onlyDefault.again));
  }

  const cover = await reportCover(page, id, `/projects/${id}/models/${model}/reports`);
  await expect(cover).not.toContainText('30장');
  await expect(cover).not.toContainText('충족 정도');
  await expect(cover.locator('figure')).toHaveCount(1);
  await atBothSizes(page, `report-${reason}`, cover.getByText('보류 사유'));
  const why = (await cover.getByText('보류 사유').locator('..').innerText()).split('\n').at(-1)!;
  // 현장 검사 보고서의 첫 쪽도 같은 까닭과 할 일을 말한다.
  const runCover = await reportCover(page, id, `${inspection}/reports`);
  await expect(runCover).toContainText(why);
  await expect(runCover).not.toContainText('30장');
  await atBothSizes(page, `run-report-${reason}`, runCover.getByText(why).first());
}

/** 보고서를 만들어 첫 쪽을 연다. */
async function reportCover(page: Page, id: string, path: string) {
  const made = await call<{ id: string }>(path, { method: 'POST' });
  const report = `/projects/${id}/report-jobs/${made.body.id}`;
  await expect
    .poll(async () => (await api<{ state: string }>(report)).state, { timeout: 120_000 })
    .toBe('completed');
  await page.setContent(String((await call<string>(`${report}/html`)).body));
  const cover = page.locator('section.cover');
  await expect(cover).toContainText('보류 사유');
  return cover;
}

test('이름표가 셋이어도 빠른 분류는 합격 기준을 정하고, 결과 화면은 이름표 수를 보류의 까닭으로 말하지 않는다', async ({
  page,
}) => {
  test.setTimeout(1_200_000);
  const id = await project('이름표 셋의 결과', ['양품', '긁힘', '찍힘']);
  test.skip(Boolean(await fromNothing(id)), '빠른 분류의 파일이 필요하다');
  const model = await train(id, {});
  const { validationPolicy: policy } = await api<{
    validationPolicy: { reason: string; effectiveThreshold: number; noPassLine?: boolean };
  }>(`/projects/${id}/models/${model}/results`);
  expect(policy.noPassLine).toBeUndefined();
  expect(policy.effectiveThreshold).toBeGreaterThanOrEqual(0.6);
  expect(Object.keys(evidence.summary.held)).toContain(policy.reason);
  await page.goto(`/p/${id}/result`);
  const strip = page.getByTestId('decision-strip');
  await expect(strip).toBeVisible({ timeout: 120_000 });
  await expect(strip).not.toContainText(result2.decision.verdictWhyNeverOpens);
  await expect(page.locator('#main')).not.toContainText('이름표 3개 이상');
  await atBothSizes(page, 'three-labels-line', strip);
});

// 사진 48장으로 처음부터 학습한다. 학습률이 0.01이면 이 나누기에서 배우지 못하고 끝난다(종료 코드 23).
const FROM_NOTHING = {
  model: 'efficientnet_b0',
  pretrained: false,
  inputSize: 128,
  batchSize: 4,
  learningRate: 0.003,
  epochs: 30,
  patience: 30,
  seed: 7,
};

test('처음부터 학습한 모델의 결과 화면은 보류의 까닭으로 없는 파일을 말한다', async ({ page }) => {
  test.setTimeout(1_200_000);
  const id = await project('처음부터 학습한 결과', ['양품', '긁힘']);
  const model = await train(id, {
    advanced: FROM_NOTHING,
  });
  await heldBy(page, id, model, 'trained_from_nothing');
});

test('학습 뒤 새 불량 사진이 생기면 결과 화면에서 다시 학습을 안내한다', async ({ page }) => {
  test.setTimeout(1_200_000);
  const id = await project('학습 뒤 새 불량', ['양품', '긁힘']);
  const model = await train(id, {
    advanced: FROM_NOTHING,
  });
  await upload(id, [
    { name: 'new.png', path: '찍힘/new.png', buffer: png(64, () => [40, 90, 160]) },
  ]);
  const forecast = await api<RoutingForecast>(`/projects/${id}/models/${model}/routing-forecast`);
  expect(forecast.holdReason).toBe('label_added_after_training');
  await page.goto(`/p/${id}/result`);
  const block = page.getByRole('region', { name: evidence.title });
  await expect(block).toContainText(evidence.summary.held.label_added_after_training!, {
    timeout: 120_000,
  });
  await expect(block.getByRole('link', { name: evidence.retrain })).toBeVisible();
  await atBothSizes(page, 'added-defect', block);
});

test('처음부터 학습한 모델도 확인 비율이 100%면 불합격 사진을 모두 재검 목록에 표시한다', async ({
  page,
}) => {
  test.setTimeout(1_200_000);
  const id = await project('불합격 확인 표본', ['초록', '빨강'], 48);
  const model = await train(id, { advanced: FROM_NOTHING });
  const base = `/projects/${id}/models/${model}`;
  await api(base + '/active', { reason: '불합격 확인 표본 시험' }, 'PUT');
  // 짧은 학습은 한 색만 답하거나 확신이 낮을 수 있다. 저장하지 않는 단일 판정으로 가장 확신하는 색을 찾고
  // 반대 색을 양품으로 정해, 판정 기준을 낮추지 않고도 모델의 불합격이 있는 조건에서 표본을 확인한다.
  let sure: { photo: Blob; prediction: string; confidence: number } | undefined;
  for (const colour of [
    COLOURS.빨강!,
    COLOURS.초록!,
    [230, 20, 20],
    [20, 200, 30],
    [40, 60, 200],
    [245, 245, 245],
    [5, 5, 5],
  ] as [number, number, number][]) {
    const photo = new Blob([new Uint8Array(png(64, () => colour))]);
    const probe = new FormData();
    probe.append('file', photo, '색상.png');
    const { status, body } = await call<{ prediction: string; confidence: number }>(
      base + '/predict',
      { method: 'POST', body: probe },
    );
    expect(status).toBe(200);
    if (!sure || body.confidence > sure.confidence) sure = { photo, ...body };
  }
  const { photo, prediction: defect } = sure!;
  expect(['초록', '빨강']).toContain(defect);
  const normalLabel = defect === '빨강' ? '초록' : '빨강';
  await api(`/projects/${id}`, { normalLabel }, 'PATCH');
  const settings = `/projects/${id}/review/field-settings`;
  const before = await api<FieldSettings>(settings);
  await api(settings, { ...before, expected: before, fieldAuditPercent: 100 }, 'PUT');
  const probe = new FormData();
  probe.append('file', photo, '색상.png');
  const direct = await call(base + '/predict', { method: 'POST', body: probe });
  expect(direct.body).toMatchObject({ verdict: 'NG', prediction: defect });
  const form = new FormData();
  form.append('files', photo, '색상.png');
  const run = await call<{ id: string }>(base + '/inspections/upload', {
    method: 'POST',
    body: form,
  });
  expect(run.status).toBe(202);
  const inspection = `/projects/${id}/inspections/${run.body.id}`;
  await expect
    .poll(async () => (await api<{ state: string }>(inspection)).state, { timeout: 180_000 })
    .toMatch(/completed|needs_review/);
  const { items } = await api<InspectionPage>(inspection + '/photos');
  expect(items).toHaveLength(1);
  expect(items[0]).toMatchObject({
    verdict: 'REVIEW',
    reason: 'reject_sample',
    rejectSample: { percent: 100 },
  });
  await page.goto(`/p/${id}/operate/inspect/${run.body.id}`);
  await page.getByText(items[0]!.name, { exact: true }).first().click();
  await atBothSizes(page, 'reject-sample', page.getByText(evidence.audit.rejectAll).first());
});
