import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { expect, test, type Page } from '@playwright/test';
import { partImage } from './images';
import type { ManifestEvaluation, PhotoResponse } from '../src/api/generated';
import {
  api,
  call,
  confirmScratchStart,
  resultWhileMoving,
  shot,
  trainFast,
  until,
  upload,
  uploadGoodAndBad,
} from './site-helpers';

/**
 * 진짜 백엔드로 걷는 새 계약: 서버가 알리는 샘플 프로젝트로 학습부터 결과까지, 학습 중에 이름표를 고치고
 * 그 장수가 다음 학습부터 반영된다는 안내, 사용 중인 모델의 기록 한 줄과 현재 기준으로 다시 평가, 두 모델 비교의 상태.
 * 학습은 제품 기본(GetiTune, CPU)이다. 사진은 모두 시험이 만든 합성 PNG다.
 */

let work: string;
test.beforeAll(() => {
  work = mkdtempSync(join(tmpdir(), 'mv-web-http-contracts-'));
});
test.afterAll(() => rmSync(work, { recursive: true, force: true }));
test.use({ actionTimeout: 90_000 });

/** 같은 화면을 1280과 820에서 밝게·어둡게 */
async function shots(page: Page, name: string) {
  await shot(page, `${name}-1280`);
  await page.setViewportSize({ width: 820, height: 900 });
  await shot(page, `${name}-820`);
  await page.setViewportSize({ width: 1280, height: 860 });
}

test('서버의 샘플 응답을 기다리는 동안 가리킨 검사 유형이 응답 뒤에도 제자리에 있다', async ({
  page,
}) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  let release!: () => void;
  const ready = new Promise<void>((resolve) => {
    release = resolve;
  });
  await page.route('**/api/v2/capabilities', async (route) => {
    await ready;
    await route.continue();
  });
  await page.goto('/');
  const more = page.locator('.more-tasks > summary');
  try {
    await expect(page.getByText('샘플 제공 여부를 확인하고 있습니다.')).toBeVisible();
    await more.scrollIntoViewIfNeeded();
    const target = (await more.boundingBox())!;
    await page.mouse.move(target.x + 24, target.y + target.height / 2);
    release();
    await expect(page.getByRole('button', { name: '샘플로 시작' })).toBeVisible();
    expect((await more.boundingBox())!.y).toBe(target.y);
    await page.mouse.down();
    await page.mouse.up();
    await expect(page.locator('.more-tasks[open]')).toBeVisible();
    await expect(page.locator('.taskcard input:checked')).toHaveCount(0);
  } finally {
    release();
  }
});

test('샘플로 시작: 서버가 알리면 첫 화면에 보이고, 이 서버에서 학습해 결과까지 간다', async ({
  page,
}) => {
  // 학습은 600초 안에 끝나야 하고, 바쁜 서버에서 진행 중일 때만 그 4배까지 기다린다 (resultWhileMoving).
  test.setTimeout(2_700_000);
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const caps = await api<{ sampleProject: boolean }>('/capabilities');
  expect(caps.sampleProject).toBe(true);

  await page.goto('/');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('오늘');
  const line = page.locator('.sample-line');
  await expect(line).toContainText('부품 사진 24장');
  await expect(line).toContainText('학습과 결과 확인을 연습할 수 있습니다');
  await expect(line).not.toContainText('30초에서 몇 분');
  await shots(page, 'contracts-1-home-sample');
  await line.getByRole('button', { name: '샘플로 시작' }).click();
  await expect(page).toHaveURL(/\/p\/[^/]+\/data$/);
  const projectId = /\/p\/([^/]+)\//.exec(page.url())?.[1] as string;
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
  await expect(page.locator('.quiet-line')).toContainText('샘플 사진입니다.');
  await expect(page.locator('.quiet-line')).not.toContainText('다음: 학습');
  await expect(page.locator('#main .eyebrow').first()).toHaveText('양품/불량 분류');
  await expect(page.getByText('양품', { exact: true }).first()).toBeVisible();
  await expect(page.getByText('불량', { exact: true }).first()).toBeVisible();
  // 사용자마다 하나: 다시 요청하면 같은 프로젝트다
  expect((await api<{ id: string }>('/sample-project', {})).id).toBe(projectId);
  await shots(page, 'contracts-2-sample-data');

  await page.getByRole('button', { name: /다음: 학습/ }).click();
  await expect(page.locator('.guide-card')).toContainText('양품 12장과 불량 12장');
  await shots(page, 'contracts-3-sample-train');
  await confirmScratchStart(page);
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(/모델 학습 중|학습 완료/);
  await resultWhileMoving(page, 600_000);
  await expect(page.locator('.result-sample')).toContainText('샘플 결과입니다');
  await expect(page.locator('.model-record')).toContainText(
    '숫자는 학습할 때 고정한 사진과 이름표로 낸 값입니다.',
  );
  await shots(page, 'contracts-4-sample-result');
  expect(errors).toEqual([]);
});

test('학습 중에 이름표를 고치고, 사용 중인 모델의 기록과 현재 기준으로 다시 평가를 본다', async ({
  page,
}) => {
  test.setTimeout(1_500_000);
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const { id: projectId } = await api<{ id: string }>('/projects', {
    name: 'e2e 학습 중 편집',
    task: 'classification',
    variant: 'goodbad',
  });
  const files = (['정상', '불량'] as const).flatMap((label, li) =>
    Array.from({ length: 15 }, (_, i) => ({
      name: `p${li}-${i + 1}.png`,
      path: `${label}/p${li}-${i + 1}.png`,
      buffer: partImage(700 + li * 400 + i, li === 1),
    })),
  );
  await upload(projectId, files);
  const first = await trainFast(projectId);
  // 첫 모델을 운영 모델로 지정한다: 그 뒤 고친 사진이 이 모델의 기록과 견줘진다
  await api(`/projects/${projectId}/models/${first}/active`, { reason: '이름표 시험' }, 'PUT');

  // 두 번째 학습을 시작하고 바로 사진과 이름표로 가서 고친다 (학습 중 편집은 막지 않는다)
  await page.goto(`/p/${projectId}/train`);
  await page.getByRole('button', { name: '다시 학습' }).click();
  await expect(page.getByText(/학습 중에도 사진과 이름표를 고칠 수 있습니다/)).toBeVisible();
  await shots(page, 'contracts-5-train-running');
  await page.getByRole('link', { name: '사진과 이름표로 돌아가기' }).click();
  await expect(page.locator('.quiet-line')).toContainText('다음 학습부터 반영됩니다');
  const good = page.locator('[id^="bin-"]', { has: page.locator('.tag', { hasText: /^정상$/ }) });
  await good.locator('button.thumb').nth(0).click();
  await good
    .locator('button.thumb')
    .nth(1)
    .click({ modifiers: ['Shift'] });
  await page.getByRole('button', { name: '→ 불량' }).click();
  await expect(page.getByText('이름표 변경 완료 · 불량 · 사진 2장')).toBeVisible();
  await expect(page.getByText(/변경할 수 없습니다/)).toHaveCount(0);
  await expect(page.locator('.quiet-line')).toContainText('고친 사진 2장은 다음 학습부터', {
    timeout: 15_000,
  });
  await expect(page.locator('.footbar')).toContainText('이번 학습에는 시작할 때 저장한');
  await expect(page.locator('.footbar')).not.toContainText('학습할 수 있습니다.');
  await expect(page.getByRole('button', { name: '다음: 학습', exact: true })).toHaveCount(0);
  await shots(page, 'contracts-6-data-during-training');
  await page.getByRole('button', { name: '학습 진행 보기', exact: true }).click();
  await expect(page).toHaveURL('/p/' + projectId + '/train');

  // 두 번째 학습이 끝나기를 기다린다. 사용 중인 모델(첫 모델)은 그 2장이 반영되지 않았다고 말한다.
  await until(
    '두 번째 학습',
    () => api<{ items: { id: string }[] }>(`/projects/${projectId}/models`),
    (m) => m.items.length >= 2,
    900_000,
  );
  await page.goto(`/p/${projectId}/result`);
  const bar = page.locator('.model-record');
  await expect(bar).toContainText('그 뒤 사진 2장의 이름표나 파일이 바뀌었습니다.');
  await expect(bar).toContainText('다음 학습부터 반영됩니다.');
  const changeNotice = page.locator('#result-history-note');
  await expect(changeNotice).toContainText('학습 후 사진 2장의 이름표나 파일이 바뀌었습니다.');
  await expect(page.locator('.result-figures .lead')).toContainText('학습 당시 이름표');
  await expect(page.locator('.result-figures .score .cap').first()).toContainText(
    '학습 당시 검사 영역과 이름표',
  );
  await expect(page.getByRole('heading', { name: /학습 당시 이름표 · 오판정 사진/ })).toBeVisible();
  await page.getByText('운영 모델과 평가 기록 보기', { exact: true }).click();
  await bar.getByRole('button', { name: '현재 기준으로 다시 평가' }).click();
  await expect(bar.getByText('다시 평가했습니다.')).toBeVisible({ timeout: 120_000 });
  const history = bar.locator('details.record-history');
  await expect(history.locator('summary')).toContainText('다시 평가한 기록 1건');
  await history.locator('summary').click();
  const saved = await api<
    { evaluated: number; originalTotal: number; metrics: { total: number; wrong: number } }[]
  >(`/projects/${projectId}/models/${first}/evaluations`);
  expect(saved).toHaveLength(1);
  await expect(history.getByRole('row').nth(1)).toContainText(
    `${saved[0]!.evaluated} / ${saved[0]!.originalTotal}장`,
  );
  await expect(page.getByTestId('threshold-preview')).toContainText(
    '양품에 해당하는 이름표를 지정하지 않아 합격·불합격 기준이 없습니다.',
  );
  const { total, wrong } = saved[0]!.metrics;
  await expect(changeNotice).toContainText(
    `시험 사진 ${saved[0]!.originalTotal}장 중 ${saved[0]!.evaluated}장 사용`,
  );
  await expect(changeNotice).toContainText(`정답 ${total - wrong} / ${total}장`);
  await shots(page, 'contracts-7-result-reevaluated');
  // 처음에는 접혀 있던 하단 기록을 결과 바로 아래에서 엽니다.
  await page.reload();
  await expect(history.getByRole('row').nth(1)).not.toBeVisible();
  await changeNotice.getByRole('link', { name: '다시 평가한 기록 보기' }).click();
  await expect(history.getByRole('row').nth(1)).toBeInViewport();
  await expect(history.getByRole('row').nth(1)).toContainText(`정답 ${total - wrong} / ${total}장`);

  // 저장 기록을 받지 못해도 재평가 요청을 보내지 않고 읽기만 다시 시도합니다.
  // 예상량도 답을 받은 뒤 같은 기록을 스스로 읽는다. 그 답을 붙잡아, 누를 때까지 단추가 있는 때와 누르기 전에 기록이
  // 오는 때를 나누어 본다 (R823).
  const endpoint = `**/models/${first}/evaluations`;
  const forecast = '**/routing-forecast*';
  const asked: string[] = [];
  /** 읽기가 아닌 모든 요청: 어느 쪽에서도 이 화면은 읽기만 한다 */
  const sent: string[] = [];
  page.on('request', (r) => {
    if (r.method() !== 'GET') sent.push(`${r.method()} ${new URL(r.url()).pathname}`);
    if (new URL(r.url()).pathname.endsWith(`/models/${first}/evaluations`)) asked.push(r.method());
  });
  const openUnread = async () => {
    let release = () => {};
    const held = new Promise<void>((resolve) => (release = resolve));
    await page.route(forecast, async (r) => {
      await held;
      await r.fallback();
    });
    await page.route(endpoint, (r) => r.abort('connectionreset'));
    await page.goto(`/p/${projectId}/result`);
    await expect(changeNotice).toContainText('다시 평가한 기록을 불러오지 못했습니다.');
    await expect(changeNotice).not.toContainText('정답 ');
    await page.unroute(endpoint);
    asked.length = 0;
    return async () => {
      release();
      await page.unroute(forecast);
    };
  };
  const again = changeNotice.getByRole('button', { name: '저장한 기록 다시 불러오기' });
  const answer = await openUnread();
  // 읽지 못한 채로 두면 되풀이해 묻지 않고 단추도 그대로 있다.
  await page.waitForTimeout(3000);
  expect(asked).toEqual([]);
  await again.click();
  await expect(changeNotice).toContainText(`정답 ${total - wrong} / ${total}장`);
  expect(asked).toEqual(['GET']);
  expect(sent).toEqual([]);
  await answer();
  // 누르기 전에 예상량의 읽기가 기록을 받으면, 실패했다는 문장과 단추 대신 그 기록이 나온다.
  const answerFirst = await openUnread();
  await expect(again).toBeEnabled();
  await answerFirst();
  await expect(changeNotice).toContainText(`정답 ${total - wrong} / ${total}장`);
  await expect(changeNotice).not.toContainText('불러오지 못했습니다');
  await expect(again).toHaveCount(0);
  await page.waitForTimeout(3000);
  expect(asked.length).toBeLessThanOrEqual(3);
  expect(new Set(asked)).toEqual(new Set(['GET']));
  expect(sent).toEqual([]);
  expect(await api<unknown[]>(`/projects/${projectId}/models/${first}/evaluations`)).toEqual(saved);

  // 두 모델 비교: 같은 시험 사진이면 한 문장으로 그 상태를 말한다
  await page.goto(`/p/${projectId}/operate/model`);
  const boxes = page.getByRole('checkbox', { name: /비교에 넣기/ });
  await boxes.nth(0).check();
  await boxes.nth(1).check();
  // 다시 평가한 모델은 그 수치를, 다른 모델은 학습 당시 기록을 보인다. 종류 분류에는 놓친 불량이 없다.
  const models = page.getByRole('table', { name: '완료한 모델' });
  const rowOf = (modelId: string) =>
    models
      .locator('tbody > tr')
      .filter({ hasText: `번호 ${modelId.replace(/^job_/, '').slice(0, 6)}` });
  await expect(models.locator('td.num .miss')).toHaveCount(0);
  await rowOf(first).getByRole('button', { name: '평가·설정 보기' }).click();
  await expect(
    models.locator('.recorded .metric-line').filter({ hasText: '재평가 ·' }),
  ).toContainText(`정답 ${total - wrong} / ${total}장`);
  await expect(models.locator('.recorded .metric-line').first()).not.toContainText('놓친 불량');
  const direct = await call<{ comparability?: string; differentLabelPhotos?: number }>(
    `/projects/${projectId}/models/compare`,
    {
      method: 'POST',
      json: {
        models: (await api<{ items: { id: string }[] }>(`/projects/${projectId}/models`)).items
          .slice(0, 2)
          .map((m) => m.id),
      },
    },
  );
  const pair = (
    await api<{
      items: { id: string; metrics: { test: unknown }; splitCounts: { test: number } | null }[];
    }>(`/projects/${projectId}/models`)
  ).items.slice(0, 2);
  const waiting = pair.filter((m) => !m.metrics.test && (m.splitCounts?.test ?? 0) > 0);
  const pending = waiting.length;
  await page.getByRole('button', { name: '선택한 모델 비교' }).click();
  if (pending) {
    const dialog = page.getByRole('alertdialog');
    await expect(dialog).toContainText(
      `선택한 모델 중 ${pending}개는 목록에 시험 기록이 없습니다.`,
    );
    await dialog.getByRole('button', { name: '시험 사진을 사용해 비교' }).click();
  }
  const view = page.locator('.comparison');
  if (direct.status === 409) {
    await expect(page.getByRole('alert')).toContainText('비교할 수 없습니다');
  } else {
    await expect(view).toBeVisible({ timeout: 120_000 });
    await expect(view).toContainText(
      (direct.body.differentLabelPhotos ?? 0) > 0
        ? '순위를 매기지 않습니다'
        : direct.body.comparability === 'same_manifest'
          ? '같은 사진·이름표·설정으로 학습한 모델들입니다.'
          : '각 모델이 학습할 때의 이름표로 채점했습니다.',
    );
  }
  await shots(page, 'contracts-8-compare');
  if (direct.status !== 409) {
    await expect(view).toContainText('학습 당시 시험 사진 기준');
    const details = models.locator('.recorded');
    const openDetails = async (modelId: string) => {
      const shown = models.getByRole('button', { name: '평가·설정 접기' });
      if (await shown.count()) await shown.click();
      // 시험 사진을 이미 썼다는 사실은 펼치지 않아도 모델의 줄에 보인다
      await expect(rowOf(modelId).locator('.model-facts')).toContainText(
        '시험 사진 사용 · 모델 비교',
      );
      await rowOf(modelId).getByRole('button', { name: '평가·설정 보기' }).click();
      await expect(details).toBeVisible();
    };
    for (const m of pair) await openDetails(m.id);
    const listed = await api<{ items: { testPhotoUses?: string[] }[] }>(
      `/projects/${projectId}/models`,
    );
    expect(listed.items.slice(0, 2).map((m) => m.testPhotoUses)).toEqual([
      ['comparison'],
      ['comparison'],
    ]);
    if (pending) {
      for (const m of waiting) {
        await openDetails(m.id);
        await expect(details).toContainText('저장된 시험 성적 없음');
      }
      await page.getByRole('button', { name: '선택한 모델 비교' }).click();
      const dialog = page.getByRole('alertdialog');
      await expect(dialog).toContainText('저장된 시험 성적이 없습니다.');
      await dialog.getByRole('button', { name: '취소', exact: true }).click();
    }
    await page.reload();
    for (const m of pair) {
      await openDetails(m.id);
      await expect(details).not.toContainText('시험 기록 없음');
    }
  }
  expect(errors).toEqual([]);
});

test('종류 분류에서 다시 평가한 오분류 사진은 그 기록의 원본과 정답을 엽니다', async ({ page }) => {
  test.setTimeout(600_000);
  const { id } = await api<{ id: string }>('/projects', {
    name: '분류 정답과 평가 기록',
    task: 'classification',
    variant: 'kinds',
  });
  const base = `/projects/${id}`;
  const names = ['합격', 'REVIEW'];
  await uploadGoodAndBad(id, '합격', 'REVIEW');
  const model = await trainFast(id);
  const path = `${base}/models/${model}`;
  const initial = await api<ManifestEvaluation>(path + '/evaluations', {});
  const photos = async () =>
    (await api<{ items: PhotoResponse[] }>(base + '/photos?limit=100')).items;
  const all = await photos();
  const sample = initial.metrics!.photos!.find((call) =>
    all.some((photo) => photo.id === call.photoId && photo.label === call.prediction),
  )!;
  expect(sample).toBeDefined();
  expect(names).toContain(sample.prediction);
  const change = async (label: string) => {
    const row = (await photos()).find((p) => p.id === sample.photoId)!;
    await api(`${base}/photos/${row.id}`, { label, revision: row.revision }, 'PATCH');
  };
  const replacement = names.find((label) => label !== sample.prediction)!;
  await change(replacement);
  await page.goto(`/p/${id}/result`);
  await page.getByRole('link', { name: '다시 평가한 기록 보기' }).click();
  const result = page.waitForResponse(
    (r) => r.url().includes(path + '/evaluations') && r.request().method() === 'POST',
  );
  await page
    .locator('.model-record')
    .getByRole('button', { name: '현재 기준으로 다시 평가' })
    .click();
  const evaluation = (await (await result).json()) as ManifestEvaluation;
  const answers = await photos();
  const wrong = evaluation.metrics!.photos!.filter(
    (call) => answers.find((photo) => photo.id === call.photoId)?.label !== call.prediction,
  );
  const index = wrong.findIndex((call) => call.photoId === sample.photoId);
  expect(index).toBeGreaterThanOrEqual(0);
  expect(evaluation.metrics!.wrong).toBe(wrong.length);
  expect(evaluation.metrics!.missed).toBeNull();
  // 현재 정답이 바뀌어도 해당 평가에 사용한 원본과 이름표를 엽니다.
  await change(sample.prediction!);
  await page.goto(`/p/${id}/result`);
  await page.getByRole('link', { name: '다시 평가한 기록 보기' }).click();
  const latest = page.locator('.record-history').getByRole('row').nth(1);
  await expect(latest.getByRole('button', { name: '놓친 사진 보기' })).toHaveCount(0);
  await page.route(
    '**/evaluations/' + evaluation.id + '/missed?*metric=wrong',
    (r) => r.abort('connectionreset'),
    { times: 1 },
  );
  await latest.getByRole('button', { name: '오분류 사진 보기' }).click();
  await expect(latest.getByRole('alert')).toContainText('오분류 사진을 불러오지 못했습니다.');
  const button = (await latest.getByRole('button', { name: '오분류 사진 보기' }).boundingBox())!;
  const warning = (await latest.getByRole('alert').boundingBox())!;
  expect(warning.y).toBeGreaterThanOrEqual(button.y + button.height);
  await latest.getByRole('button', { name: '다시 시도' }).click();
  const dialog = page.getByRole('dialog');
  await expect(dialog).toContainText('다시 평가할 때 잘못 분류한 사진');
  for (let i = 0; i < index; i++) await page.keyboard.press('ArrowRight');
  await expect(dialog).toContainText(`다시 평가한 이름표 · ‘${replacement}’`);
  await expect(dialog).toContainText(`모델 예측 · ‘${sample.prediction}’`);
  await expect(dialog).not.toContainText('기준 판정');
  const image = dialog.locator('.lb-photo img').first();
  await expect(image).toHaveAttribute(
    'src',
    new RegExp(`/models/${model}/evidence/photos/${sample.photoId}/(original|preview)`),
  );
  await expect
    .poll(() => image.evaluate((el: HTMLImageElement) => el.naturalWidth))
    .toBeGreaterThan(0);
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
  await expect(latest).toBeVisible();
  await expect(latest.getByRole('button', { name: '오분류 사진 보기' })).toBeFocused();
});

test('저장한 결과 주소를 학습 전에 열면 사진으로 돌아가며 결과와 운영이 열리지 않는다', async ({
  page,
}) => {
  const { id } = await api<{ id: string }>('/projects', {
    name: '첫 학습 전 단계',
    task: 'classification',
    variant: 'goodbad',
  });
  await upload(id, [{ name: 'first.png', buffer: partImage(13, false) }]);
  await page.goto(`/p/${id}/result`);
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('결과 확인');
  const empty = page.getByRole('status').filter({ hasText: '학습을 마친 모델이 없습니다' });
  await expect(empty).toContainText('다음: 학습');
  await expect(page.getByRole('button', { name: '다시 시도' })).toHaveCount(0);
  await empty.getByRole('link', { name: '사진과 이름표로 이동' }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
  await expect(page.locator('main .eyebrow').first()).toHaveText('양품/불량 분류');
  const nav = page.getByRole('navigation', { name: '진행 단계' });
  for (const name of ['결과 확인', '운영']) {
    await expect(nav.getByRole('button', { name, exact: true })).toBeDisabled();
  }
  await page.goto(`/p/${id}/train`);
  await expect(page.getByText('아직 학습할 수 없습니다', { exact: true })).toBeVisible();
  await expect(page.locator('main .eyebrow').first()).toHaveText('양품/불량 분류');
  await page.goto('/');
  const recent = page.locator('.recent-row', { hasText: '첫 학습 전 단계' });
  if (!(await recent.isVisible())) {
    const all = page.getByRole('button', { name: /^프로젝트 모두 보기/ });
    await expect(recent.or(all).first()).toBeVisible();
    if (!(await recent.isVisible())) await all.click();
  }
  await expect(recent).toContainText('양품/불량 분류');
});
