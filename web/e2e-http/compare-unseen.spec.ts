import { expect, test, type Locator, type Page } from '@playwright/test';
import { mkdirSync } from 'node:fs';
import { loadavg } from 'node:os';
import { join } from 'node:path';
import { png } from './images';
import { api, call, fixture, untilWhileMoving, upload } from './site-helpers';

async function capture(page: Page, name: string, target: Locator) {
  const dir = process.env.MV_UNSEEN_CAPTURES;
  if (!dir) return;
  mkdirSync(dir, { recursive: true });
  for (const [width, height] of [
    [1366, 768],
    [1920, 1080],
  ] as const) {
    await page.setViewportSize({ width, height });
    await target.evaluate((node) => node.scrollIntoView({ block: 'center' }));
    await page.screenshot({ path: join(dir, name + '-' + width + '.png'), animations: 'disabled' });
  }
}

async function trained(base: string, advanced?: Record<string, unknown>) {
  const job = await api<{ id: string }>(base + '/training', {
    speed: 'fast',
    advanced,
    confirmations: ['pretrained_required'],
  });
  const end = await untilWhileMoving(
    '학습',
    () =>
      api<{ state: string; stage: string; epoch: number; step: number; error?: string }>(
        base + '/jobs/' + job.id,
      ),
    (j) => ['done', 'failed', 'stopped'].includes(j.state),
    (j) => [j.state, j.stage, j.epoch, j.step].join('|'),
    600_000,
  );
  expect(end.state, end.error ?? JSON.stringify(end)).toBe('done');
  return job.id;
}

type Unseen = {
  good: number;
  defects: number;
  stale: boolean;
  result: null | {
    places: number | null;
    counts: Record<string, Record<string, unknown>>;
    differences: { name: string }[];
  };
};

/**
 * 비교를 누른 뒤의 기다림. 한도가 따로 있고, 한도를 넘기면 셋 가운데 무엇이었는지를 말한다 (R843):
 * 서버의 비교가 끝나지 않았다, 두 모델이 모든 사진을 같게 보고 끝났다, 서버는 끝났는데 화면이 보여 주지 않는다.
 */
function comparisonOf(page: Page, base: string, first: string, second: string) {
  const begin = Date.now();
  const seen: string[] = [];
  page.on('response', (r) => {
    if (/\/models\/unseen(\?|$)/.test(r.url()))
      seen.push(`${Date.now() - begin}ms ${r.request().method()} ${r.status()}`);
  });
  async function state() {
    const { good, defects, stale, result } = await api<Unseen>(
      `${base}/models/unseen?first=${first}&second=${second}`,
    );
    const what = !result
      ? '서버에 비교 결과가 없습니다: 비교가 끝나지 않았거나 실패했습니다'
      : result.differences.length === 0
        ? '비교가 끝났고 두 모델이 다르게 본 사진이 없습니다'
        : `비교가 끝났고 다르게 본 사진이 ${result.differences.length}장인데 화면이 보여 주지 않습니다`;
    const shown = await page.getByTestId('unseen').allInnerTexts();
    const folds = await page
      .getByTestId('unseen')
      .locator('details')
      .evaluateAll((all) =>
        all.map((one) => {
          const fold = one as HTMLDetailsElement;
          return `${fold.querySelector('summary')?.textContent} open=${fold.open}`;
        }),
      );
    return [
      what,
      `서버: ${JSON.stringify({ good, defects, stale, places: result?.places, counts: result?.counts })}`,
      `접은 목록: ${JSON.stringify(folds)}`,
      `화면(${page.url()}): ${JSON.stringify(shown)}`,
      `화면이 받은 답: ${seen.join(', ')}`,
    ].join('\n');
  }
  return {
    async reach(what: string, step: () => Promise<unknown>) {
      try {
        return await step();
      } catch (error) {
        throw new Error(`${what}: ${await state().catch(String)}`, { cause: error });
      }
    },
  };
}

function examples(start: number, n: number, extra: boolean) {
  return Array.from({ length: n }, (_, i) => {
    const k = i + start;
    const defect = k % 2 === 1;
    const name = 'part-' + k + '.png';
    // The second batch has a new finish. On these parts a green surface with a blue stripe is defective.
    const red = extra ? !defect : defect;
    const buffer = png(64, (x, y) =>
      x + y * 64 === k % 4096
        ? [0, 0, 0]
        : extra && x >= 16 && x < 36
          ? [40, 70, 220]
          : red
            ? [195 + (k % 13), 50, 49]
            : [42, 185 + (k % 15), 50],
    );
    return { name, path: (defect ? '불량' : '양품') + '/' + name, buffer };
  });
}

test('사진을 더해 다시 학습한 후 운영 모델과 학습하지 않은 사진을 비교하고 다른 판정을 열어 지정합니다', async ({
  page,
}) => {
  test.setTimeout(1800000);
  const { id } = await api<{ id: string }>('/projects', {
    name: '새 마감 비교',
    task: 'classification',
    normalLabel: '양품',
  });
  const base = '/projects/' + id;
  await upload(id, examples(0, 96, false));
  const first = await trained(base);
  await api(base + '/models/' + first + '/active', { reason: '첫 모델 운영' }, 'PUT');
  await upload(id, examples(96, 128, true));
  const second = await trained(base);
  expect(second).not.toBe(first);
  await page.goto('/p/' + id + '/train');
  const start = page.getByRole('button', { name: /두 모델이 학습하지 않은 사진 .*으로 비교/ });
  await expect(start).toBeVisible();
  await capture(page, 'training', start);
  await start.click();
  const result = page.getByRole('region', { name: '학습하지 않은 사진 비교 결과' });
  await expect(result).toBeVisible({ timeout: 120000 });
  await expect(result.getByRole('columnheader')).toHaveCount(3);
  await expect(result).toContainText('놓친 불량');
  await expect(result).toContainText('과검출');
  const rows = result.getByRole('row');
  await expect(rows.nth(1)).toContainText(/사람이 확인할 사진.*[0-9]장/);
  await expect(rows.nth(2)).toContainText('합격 / 불합격 / 재검');
  await capture(page, 'results', result.getByRole('table'));
  await result.locator('summary', { hasText: '다른 사진' }).click();
  await result
    .getByRole('button', { name: /크게 보기/ })
    .first()
    .click();
  await expect(page.getByRole('dialog')).toContainText('모델 번호');
  await page.keyboard.press('Escape');
  const table = page.getByRole('table', { name: '완료한 모델' });
  await table.getByRole('button', { name: '운영 모델로 지정…' }).click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog.getByTestId('unseen')).toContainText('놓친 불량');
  await expect(dialog.getByTestId('unseen')).toContainText(/사람이 확인할 사진.*[0-9]장/);
  await capture(page, 'designation', dialog.getByTestId('unseen'));
  await dialog.getByLabel(/지정 사유/).fill('두 모델의 판정 차이를 확인했습니다.');
  await dialog.getByRole('button', { name: '운영 모델로 지정', exact: true }).click();
  await expect(dialog).toHaveCount(0);
  expect((await api<{ activeModelId: string }>(base)).activeModelId).toBe(second);

  // A separate display case: keep the actual result, add four failures outside both columns.
  await page.route('**/models/unseen?*', async (route) => {
    const response = await route.fetch();
    const data = await response.json();
    await route.fulfill({
      response,
      json: {
        ...data,
        excluded: { ...data.excluded, processing_failed: 4 },
        processingFailed: ['표면-1.png', '표면-2.png', '표면-3.png'],
      },
    });
  });
  await page.goto('/p/' + id + '/operate/model?compare=' + first + ',' + second);
  const panel = page.getByTestId('unseen');
  await expect(panel).toContainText('판정 실패 4장');
  await expect(panel).toContainText('표면-1.png, 표면-2.png, 표면-3.png 외 1장');
  await expect(result.getByRole('columnheader')).toHaveCount(3);
  await capture(page, 'processing', panel.getByText(/판정하지 못해/));
});

// A light and a dark surface. The last batch varies contrast on pictures neither model has seen.
function marked(start: number, count: number, surface: 'light' | 'dark' | 'test') {
  return Array.from({ length: count }, (_, i) => {
    const k = i + start;
    const imagePath = 'panel-' + k + '.png';
    const defect = i % 2 === 1;
    const dark = surface === 'dark' || (surface === 'test' && i % 4 < 2);
    const x0 = 32 + ((k * 3) % 18);
    const y0 = 33 + ((k * 7) % 26);
    const w = 44;
    const h = 30;
    const buffer = png(128, (x, y) => {
      const grey = dark ? 38 : 214;
      const n = (x * 5 + y * 3 + k) % 9;
      if (x + y * 128 === k) return [80, k % 256, 110];
      if (defect && x >= x0 && x < x0 + w && y >= y0 && y < y0 + h) {
        const contrast = surface === 'test' ? 26 + (i % 22) * 7 : 170;
        const v = grey + (dark ? contrast : -contrast);
        return [v, v, v];
      }
      return [grey + n, grey + n, grey + n];
    });
    const shapes = defect
      ? [
          {
            label: '찍힘',
            shape_type: 'rectangle',
            points: [
              [x0, y0],
              [x0 + w, y0 + h],
            ],
          },
        ]
      : [];
    return [
      { name: imagePath, buffer },
      {
        name: 'panel-' + k + '.json',
        buffer: Buffer.from(
          JSON.stringify({ imagePath, imageWidth: 128, imageHeight: 128, shapes }),
        ),
      },
    ];
  }).flat();
}

for (const task of ['detection', 'segmentation'] as const) {
  test(`${task} 사진을 더해 학습하고 놓친 위치와 두 모델의 표시를 확인한 뒤 지정 조건을 확인합니다`, async ({
    page,
  }) => {
    test.setTimeout(2400000);
    const { id } = await api<{ id: string }>('/projects', { name: '위치 비교', task });
    const base = '/projects/' + id;
    const settings = (epochs: number) => ({
      model: task === 'detection' ? 'yolox_tiny' : 'segnext_t',
      inputSize: task === 'detection' ? 320 : 256,
      batchSize: 4,
      epochs,
      seed: 472,
      learningRate: 0.001,
      augmentation: 'none',
      splitRatios: [0.65, 0.15, 0.2],
    });
    await upload(id, marked(0, 40, 'light'));
    const first = await trained(base, settings(task === 'detection' ? 30 : 8));
    await upload(id, marked(40, 40, 'dark'));
    const second = await trained(base, settings(task === 'detection' ? 22 : 6));
    expect(second).not.toBe(first);
    // 가중치 없이 몇 분 학습한 검출 모델 둘은 모두 아무것도 찾지 못할 수 있다. 그러면 다르게 본 사진이 없어 열 사진도
    // 없다 (R843). 앞 모델은 모든 사진의 같은 곳에 표시하게 하고, 뒤 모델은 학습한 그대로 둔다.
    if (task === 'detection') await fixture('fixed_detector_fixture', id, first);
    const list = '/p/' + id + '/operate/model?compare=' + first + ',' + second;
    const panel = page.getByTestId('unseen');
    await upload(id, marked(80, 44, 'test'));
    await page.goto('/p/' + id + '/train');
    const start = page.getByRole('button', { name: /두 모델이 학습하지 않은 사진 .*으로 비교/ });
    await expect(start).toBeVisible();
    await capture(page, task + '-training', start);
    const begin = Date.now();
    const load = loadavg()[0];
    const comparison = comparisonOf(page, base, first, second);
    await start.click();
    const result = page.getByRole('region', { name: '학습하지 않은 사진 비교 결과' });
    await comparison.reach('비교 결과를 기다렸습니다', () =>
      expect(result).toContainText('다른 곳을 불량으로 본 사진', { timeout: 120000 }),
    );
    console.log(
      task,
      'ms',
      Date.now() - begin,
      'load',
      load,
      loadavg()[0],
      await result.getByRole('table').innerText(),
    );
    await expect(result).toContainText('놓친 불량 위치');
    await capture(page, task + '-table', result.getByRole('table'));
    await comparison.reach('다르게 본 사진을 크게 열려 했습니다', async () => {
      await result.locator('summary', { hasText: '다른 사진' }).click({ timeout: 30_000 });
      await result
        .getByRole('button', { name: /크게 보기/ })
        .first()
        .click({ timeout: 30_000 });
    });
    const photo = page.getByRole('dialog');
    await expect(photo.locator('.unseen-pane')).toHaveCount(2);
    await expect(photo.locator(task === 'detection' ? '.photo-marks' : 'canvas')).toHaveCount(2);
    await expect(photo.getByRole('status')).toHaveCount(0);
    await expect
      .poll(() =>
        photo
          .locator('img')
          .evaluateAll((images) =>
            images.every(
              (image) =>
                image instanceof HTMLImageElement && image.complete && image.naturalWidth > 0,
            ),
          ),
      )
      .toBe(true);
    await capture(page, task + '-photo', photo);
    await page.keyboard.press('Escape');
    const row = page
      .locator('table.model-table tbody tr', {
        hasText: '번호 ' + second.replace(/^job_/, '').slice(0, 6),
      })
      .first();
    await row.getByRole('button', { name: /^(지정 제한 확인|운영 모델로 지정)…/ }).click();
    const dialog = page.getByRole('alertdialog');
    await expect(dialog.getByTestId('unseen')).toContainText('놓친 위치');
    await capture(page, task + '-designation', dialog.getByTestId('unseen'));
    const designation = base + '/models/' + second;
    const preview = await api<{ pretrainedRequired: boolean; inspectionRefusal?: unknown }>(
      designation + '/designation-preview',
    );
    if (preview.pretrainedRequired || preview.inspectionRefusal) {
      const refused = await call<{ code: string }>(designation + '/active', {
        method: 'PUT',
        json: { reason: '위치 확인' },
      });
      expect(refused.status).toBe(409);
      if (preview.pretrainedRequired) expect(refused.body.code).toBe('pretrained_required');
      expect((await api<{ activeModelId: string | null }>(base)).activeModelId).toBeFalsy();
      await dialog.getByRole('button', { name: '취소' }).click();
    } else {
      const reason = dialog.getByLabel(/지정 사유/);
      if (await reason.isVisible()) await reason.fill('두 모델의 위치 차이를 확인했습니다.');
      await dialog.getByRole('button', { name: '운영 모델로 지정', exact: true }).click();
      await expect(dialog).toHaveCount(0);
      expect((await api<{ activeModelId: string }>(base)).activeModelId).toBe(second);
    }
    // Display-only empty and refusal cases after the real server journey.
    await page.route('**/models/unseen?*', async (route) => {
      const response = await route.fetch();
      const data = await response.json();
      await route.fulfill({
        response,
        json: { ...data, good: 0, defects: 0, excluded: { learned: 124 }, result: null },
      });
    });
    await page.goto(list);
    await expect(panel).toContainText('비교할 사진이 없습니다');
    await capture(page, task + '-empty', panel);
    await page.unroute('**/models/unseen?*');
    await page.route('**/models/unseen?*', (route) =>
      route.fulfill({
        status: 409,
        json: {
          code: 'unseen_no_record',
          message:
            '학습 입력 기록이 없는 모델은 학습하지 않은 사진을 확인할 수 없어 비교할 수 없습니다.',
        },
      }),
    );
    await page.goto(list);
    await expect(panel).toContainText('학습 입력 기록이 없는 모델');
    await capture(page, task + '-refused', panel);
  });
}
