import { expect, test } from '@playwright/test';
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { partImage, writeSegmentationSet } from './images';
import { api, call, confirmScratchStart, trainFast, until, upload } from './site-helpers';
import type { ModelComparison } from '../src/api/training';

test('분할의 실험용 패치 모델은 사전 학습 파일을 썼더라도 승인 기록이 없으면 지정할 수 없다', async ({
  page,
}) => {
  test.setTimeout(480_000);
  const { id } = await api<{ id: string }>('/projects', {
    name: '실험용 위치 확인',
    task: 'segmentation',
  });
  const dir = writeSegmentationSet(join(process.env.MV_E2E_TMP!, 'patch-inputs'), 12, 6);
  await upload(
    id,
    readdirSync(dir).map((name) => ({ name, buffer: readFileSync(join(dir, name)) })),
  );
  await page.goto(`/p/${id}/train/advanced/settings`);
  await confirmScratchStart(page);
  const main = page.getByRole('main');
  await main.getByText(/실험용 모델 \d+개 보기/).click();
  await main.getByRole('radio', { name: /원본 패치 경량형/ }).check({ force: true });
  await main.getByText('학습 설정 바꾸기', { exact: true }).click();
  await expect(main.locator('.model-card.sel')).toContainText(
    '사진에 칠하고 확인한 불량 영역으로 학습합니다.',
  );
  const setup = main.locator('.synthesis-training');
  await setup.getByRole('radio', { name: /혼합/ }).check();
  await expect(setup).toContainText('원본 패치 모델은 불량 종류를 구분하지 않고');
  await expect(setup.getByLabel('합성할 불량의 이름표')).toHaveCount(0);
  await expect(setup.getByLabel('합성에 실제 불량을 붙여넣을 확률')).toBeEnabled();
  const right = setup.getByLabel('오른쪽', { exact: true });
  await right.fill('0.01');
  const start = main.getByRole('button', { name: '이 설정으로 학습' });
  await start.click();
  const warning = main.getByRole('alert').filter({ hasText: '최소 8픽셀' });
  await expect(warning).toContainText('관심 영역을 넓히거나 합성할 불량의 최소 크기를 줄이십시오.');
  await expect(warning).toContainText('이 설정으로는 학습을 시작할 수 없습니다.');
  await expect(right).toHaveValue('0.01');
  expect((await api<{ lastTraining: unknown }>(`/projects/${id}`)).lastTraining).toBeNull();
  await right.fill('1');
  await expect(warning).toHaveCount(0);
  await setup.getByRole('radio', { name: /사용 안 함/ }).check();
  await main.getByLabel('최대 회차').fill('1');
  await main.getByRole('button', { name: '이 설정으로 학습' }).click();
  const project = await until(
    '학습',
    () =>
      api<{ latestModelId: string | null; latestJob: { state: string } | null }>(`/projects/${id}`),
    (p) => p.latestJob?.state === 'done' || p.latestJob?.state === 'failed',
    400_000,
  );
  expect(project.latestJob?.state).toBe('done');
  const saved = await api<{
    pretrainedWeights: { used: boolean };
    pretrainedRequired: boolean;
    threshold: number;
    review: number;
    photos: {
      name: string;
      score: number;
      photoId: string;
      heatmapUrl: string;
      candidates: unknown[];
    }[];
  }>(`/projects/${id}/models/${project.latestModelId}/results`);
  expect(saved.pretrainedWeights.used).toBe(true);
  expect(saved.pretrainedRequired).toBe(true);
  await page.goto('/');
  // 처음에는 운영 중이거나 최근에 검사한 다섯 개만 보인다. 검사한 적이 없는 프로젝트는 이름으로 찾는다.
  await expect(page.locator('.recent-row').first()).toBeVisible();
  const search = page.getByRole('searchbox', { name: '이름으로 찾기' });
  if (await search.count()) await search.fill('실험용 위치 확인');
  await expect(
    page.getByRole('button', { name: /^'실험용 위치 확인' 열기\./ }).first(),
  ).toHaveAccessibleName(/다음: 결과 확인 후 다시 학습/);
  const report = await api<{ id: string }>(
    `/projects/${id}/models/${project.latestModelId}/reports`,
    {},
  );
  const path = `/projects/${id}/report-jobs/${report.id}`;
  const job = await until(
    '보고서',
    () => api<{ state: string }>(path),
    (item) => item.state === 'completed' || item.state === 'failed',
    120_000,
  );
  expect(job.state).toBe('completed');
  const html = (await call<string>(path + '/html')).body;
  expect(html).toContain('운영 검사에 필요한 승인 기록을 확인할 수 없습니다.');
  expect(html).toContain(`사진 점수 ${saved.threshold} 이상이면 불합격`);
  const table = html.split('<h2>사진별 결과</h2>').at(-1)!;
  expect(table).toContain('사진 점수');
  expect(table).not.toContain('모델 분류');
  expect(saved.photos.length).toBeGreaterThan(0);
  for (const row of saved.photos) {
    expect(table).toContain(`<td>${row.score}</td>`);
  }
  await page.goto(`/p/${id}/result`);
  const reason =
    '운영 검사에 필요한 사전 학습 파일의 승인 기록을 확인할 수 없어 이 모델을 지정할 수 없습니다.';
  const summary = main.locator('.verdict-hero');
  await expect(summary).toContainText(`사진 점수 ${saved.threshold} 이상이면 불합격`);
  await expect(summary.locator('.score .num')).toHaveText(`재검 ${saved.review}장`);
  const thumbnails = main
    .getByRole('table', { name: '실험용 모델이 판정한 사진' })
    .getByRole('button', { name: /크게 보기/ });
  await expect(thumbnails).toHaveCount(saved.photos.length);
  const first = thumbnails.first();
  const firstName = await first.getAttribute('aria-label');
  const entry = saved.photos.find((row) => row.name + ' 크게 보기' === firstName)!;
  // 다음 장 미리 읽기와 구분하여, 지금 열 사진만 한 번 끊습니다.
  await page.route(`**/evidence/photos/${entry.photoId}/original`, (route) => route.abort(), {
    times: 1,
  });
  await first.press('Enter');
  const viewer = page.getByRole('dialog');
  const overlay = viewer.getByTestId('patch-evidence');
  await expect(viewer.getByRole('button', { name: '사진 다시 불러오기' })).toBeVisible();
  await expect(overlay).toHaveCount(0);
  const original = page.waitForResponse(
    (r) =>
      r
        .url()
        .endsWith(`/models/${project.latestModelId}/evidence/photos/${entry.photoId}/original`) &&
      r.ok(),
  );
  await viewer.getByRole('button', { name: '사진 다시 불러오기' }).click();
  await original;
  await expect(overlay).toHaveAttribute('viewBox', '0 0 96 96');
  await expect(overlay.locator('rect')).toHaveCount(entry.candidates.length);
  await page.route('**/heatmaps/**', (route) => route.abort(), { times: 1 });
  const heat = viewer.getByRole('checkbox', { name: /점수 분포/ });
  await heat.check();
  await expect(viewer.getByRole('alert')).toContainText('점수 분포를 불러오지 못해');
  await viewer.getByRole('button', { name: '점수 분포 다시 불러오기' }).click();
  await expect(overlay.locator('image')).toHaveAttribute('href', entry.heatmapUrl);
  await expect(viewer).toContainText('점수 분포는 원본보다 작을 수 있습니다.');
  await heat.uncheck();
  await expect(overlay.locator('image')).toHaveCount(0);
  await viewer.getByRole('button', { name: '다음 사진' }).click();
  await expect(viewer.getByRole('heading')).not.toHaveText(entry.name);
  await page.keyboard.press('ArrowLeft');
  await expect(viewer.getByRole('heading')).toHaveText(entry.name);
  await page.keyboard.press('Escape');
  await expect(first).toBeFocused();
  const readiness = main.locator('.usebar');
  await expect(readiness).toContainText(reason);
  await expect(readiness.getByRole('button', { name: '운영 모델로 지정…' })).toHaveCount(0);
  await readiness.getByRole('button', { name: '학습으로 이동' }).click();
  await expect(page).toHaveURL(`/p/${id}/train`);
  await page.goto(`/p/${id}/operate/model`);
  await main.getByRole('button', { name: '평가·설정 보기' }).first().click();
  const record = main.locator('.recorded').first();
  await expect(record).toContainText('승인 기록을 확인할 수 없습니다.');
  await expect(record).not.toContainText('승인된 사전 학습 파일로 시작해');
  await main.getByRole('button', { name: '지정 제한 확인…' }).first().click();
  const dialog = page.getByRole('alertdialog');
  await expect(dialog).toContainText(reason);
  await expect(dialog.locator('button[type="submit"]')).toBeDisabled();
  await page.keyboard.press('Escape');
  expect(await trainFast(id)).not.toBe(project.latestModelId);
  await page.reload();
  const choices = main.getByRole('table', { name: '완료한 모델' }).getByRole('checkbox');
  await expect(choices).toHaveCount(2);
  for (const choice of await choices.all()) await choice.check();
  const compared = page.waitForResponse((r) => r.url().endsWith('/models/compare'));
  await main.getByRole('button', { name: '선택한 모델 비교' }).click();
  const cmp = (await (await compared).json()) as ModelComparison;
  const patch = cmp.models.find((m) => m.modelId === project.latestModelId)!;
  expect(patch.photos).toHaveLength(saved.photos.length);
  for (const r of saved.photos) {
    const row = patch.photos!.find((c) => c.photoId === r.photoId)!;
    expect(row.patchScore).toBeCloseTo(r.score, 5);
    expect(row.patchThreshold).toBe(saved.threshold);
    expect(row.boxes?.every((box) => box.cls == null)).toBe(true);
    expect(row.verdict).toBe(row.patchScore! >= saved.threshold ? 'NG' : 'REVIEW');
  }
  const section = main.getByRole('region', { name: '사진별 비교' });
  await expect(section).toContainText('원본 패치 모델은 사진 점수로 판정합니다.');
  await expect(section).toContainText(`사진 점수가 ${saved.threshold} 이상이면 불합격`);
  await section.getByRole('checkbox', { name: '판정이 다른 사진만' }).uncheck();
  const rows = section.locator('tbody tr');
  await expect(rows).toHaveCount(saved.photos.length);
  for (const row of await rows.all()) {
    const col = row.getByRole('cell').filter({ hasText: '사진 점수' });
    await expect(col).toContainText('위치 후보');
    await expect(col).not.toContainText('영역 확률');
  }
  await rows.first().getByRole('button').click();
  const detail = page.getByRole('dialog');
  await expect(detail).toContainText('사진 점수');
  await expect(detail).not.toContainText('defect');
});

test('원본 패치 합성 변화가 너무 작으면 설정을 다시 열어 크기를 고칠 수 있다', async ({ page }) => {
  test.setTimeout(480_000);
  const { id } = await api<{ id: string }>('/projects', {
    name: '합성 크기 점검',
    task: 'segmentation',
  });
  const dir = writeSegmentationSet(join(process.env.MV_E2E_TMP!, 'patch-tiny'), 12, 6);
  await upload(
    id,
    readdirSync(dir).map((name) => ({ name, buffer: readFileSync(join(dir, name)) })),
  );
  const path = `/projects/${id}`;
  await api(`${path}/training`, {
    confirmations: ['pretrained_required'],
    advanced: {
      model: 'patch_resnet18',
      epochs: 1,
      synthesis: {
        mode: 'syntheticOnly',
        kinds: ['scratch'],
        size: [3, 3],
        blur: [0, 0],
        orientation: [0, 0],
        syntheticPerGood: 1,
      },
    },
  });
  const waitForTraining = () =>
    until(
      '합성 학습',
      () =>
        api<{
          latestModelId: string | null;
          lastTraining: { state: string; failure?: { code: string } } | null;
        }>(path),
      (p) => p.lastTraining?.state === 'done' || p.lastTraining?.state === 'failed',
      200_000,
    );
  const failed = await waitForTraining();
  expect(failed.lastTraining?.state).toBe('failed');
  expect(failed.lastTraining?.failure?.code).toBe('synthesis_empty');
  expect(failed.latestModelId).toBeNull();
  await page.goto(`/p/${id}/train`);
  const main = page.getByRole('main');
  await expect(main).toContainText('학습에 반영할 수 있는 합성 불량이 없습니다.');
  await expect(main).toContainText('합성할 불량의 크기와 명암 대비를 키우십시오.');
  await main.getByRole('button', { name: '고급 학습 설정 확인' }).click();
  await main.getByRole('button', { name: '마지막 학습 설정 불러오기' }).click();
  const size = main.getByRole('group', { name: '크기 (원본 픽셀)' });
  await expect(size.getByLabel('최소')).toHaveValue('3');
  await expect(size.getByLabel('최대')).toHaveValue('3');
  await size.getByLabel('최대').fill('30');
  await size.getByLabel('최소').fill('30');
  const started = page.waitForResponse(
    (r) => r.request().method() === 'POST' && r.url().endsWith(`${path}/training`),
  );
  await confirmScratchStart(page);
  await main.getByRole('button', { name: '이 설정으로 학습' }).click();
  expect((await started).ok()).toBe(true);
  const retried = await waitForTraining();
  expect(retried.lastTraining?.state).toBe('done');
  const result = await api<{
    synthesisCounts: { realDefectPhotos: number; syntheticDefects: number };
  }>(`${path}/models/${retried.latestModelId}/results`);
  expect(result.synthesisCounts.realDefectPhotos).toBe(0);
  expect(result.synthesisCounts.syntheticDefects).toBeGreaterThan(0);
});

for (const task of ['classification', 'segmentation'] as const) {
  test(`양품만으로 합성 학습 설정 열기 · ${task}`, async ({ page }) => {
    test.setTimeout(420_000);
    const { id } = await api<{ id: string }>('/projects', {
      task,
      name: '합성 실험',
      ...(task === 'classification' ? { variant: 'goodbad' } : {}),
    });
    const path = `/projects/${id}`;
    if (task === 'classification') {
      await upload(
        id,
        Array.from({ length: 12 }, (_, i) => ({
          name: `part-${i}.png`,
          path: `양품/part-${i}.png`,
          buffer: partImage(925 + i, false),
        })),
      );
    } else {
      const dir = writeSegmentationSet(join(process.env.MV_E2E_TMP!, 'only-good'), 12, 12);
      await upload(
        id,
        readdirSync(dir).map((name) => ({ name, buffer: readFileSync(join(dir, name)) })),
      );
    }
    await page.goto(`/p/${id}/data`);
    const main = page.getByRole('main');
    const setup = main.getByRole('button', { name: '합성 학습 설정', exact: true });
    await expect(main.getByRole('button', { name: '다음: 학습', exact: true })).toBeDisabled();
    await expect(setup).toHaveCount(0);
    if (task === 'segmentation') {
      await expect(main).toContainText('합성할 불량의 이름을 정하십시오.');
      await main.getByRole('button', { name: '불량 종류 추가' }).click();
      await main.getByLabel('불량 종류 이름').fill('얼룩');
      await main.getByRole('button', { name: '저장', exact: true }).first().click();
    } else {
      await expect(main).toContainText('양품 이름표를 지정하십시오.');
      await main.getByLabel('양품 이름표', { exact: true }).selectOption({ label: '양품' });
    }
    await expect(setup).toBeEnabled();
    await expect(main).toContainText('기본 학습에는 실제 불량 사진이 필요합니다.');
    if (task === 'segmentation') await setup.click();
    else await page.getByRole('button', { name: '학습', exact: true }).click();
    await expect(page).toHaveURL(/\/train\/advanced\/settings$/);
    const only = main.getByRole('button', { name: /합성 전용 선택/ });
    const start = main.getByRole('button', { name: '이 설정으로 학습' });
    await expect(start).toBeDisabled();
    await expect(main).toContainText('실제 불량 사진이 없어 놓친 불량 수를 확인할 수 없습니다.');
    await expect(only).toContainText(task === 'segmentation' ? '영역 분할' : '원본 패치');
    await only.click();
    const mode = main.getByRole('radio', { name: /^합성 전용/ });
    await expect(mode).toBeChecked();
    await expect(mode).toBeFocused();
    if (task === 'segmentation')
      await expect(main.getByLabel('합성할 불량의 이름표')).toHaveValue('얼룩');
    await confirmScratchStart(page);
    await expect(start).toBeEnabled();
    await main.getByRole('radio', { name: /^사용 안 함/ }).check();
    await expect(start).toBeDisabled();
    await only.click();
    await main.getByText('학습 설정 바꾸기', { exact: true }).click();
    await main.getByLabel('최대 회차').fill('1');
    const pending = page.waitForResponse(
      (r) => r.request().method() === 'POST' && r.url().endsWith(path + '/training'),
    );
    await start.click();
    const response = await pending;
    expect(response.status()).toBe(202);
    const requested = response.request().postDataJSON() as {
      advanced: { synthesis: { mode: string } };
    };
    expect(requested.advanced.synthesis.mode).toBe('syntheticOnly');
    const saved = await until(
      '실제 불량이 없는 합성 실험',
      () =>
        api<{
          latestModelId: string | null;
          activeModelId: string | null;
          lastTraining: { state: string } | null;
        }>(path),
      (p) => p.lastTraining?.state === 'failed' || p.lastTraining?.state === 'done',
      360_000,
    );
    expect(saved.lastTraining?.state, JSON.stringify(saved.lastTraining)).toBe('done');
    expect(saved.activeModelId).toBeNull();
    const result = await api<{
      synthesisCounts: { realDefectPhotos: number; syntheticDefects: number };
      photos: { defective: boolean; verdict: string }[];
    }>(`${path}/models/${saved.latestModelId}/results`);
    expect(result.synthesisCounts.realDefectPhotos).toBe(0);
    expect(result.synthesisCounts.syntheticDefects).toBeGreaterThan(0);
    expect(result.photos.length).toBeGreaterThan(0);
    expect(result.photos.every((p) => !p.defective)).toBe(true);
    const rejects = result.photos.filter((p) => p.verdict === 'NG').length;
    const preview = await api(`${path}/models/${saved.latestModelId}/designation-preview`);
    expect(preview).toMatchObject({
      candidate: null,
      warning: 'no_defect_comparison',
      reasonRequired: true,
      candidatePhotos: [
        { split: 'val', total: result.photos.length, defects: 0, overcalls: rejects },
      ],
    });
    await expect(page).toHaveURL(/\/result$/);
    if (task === 'classification') {
      await main.getByRole('button', { name: '운영 모델로 지정…' }).click();
      const dialog = page.getByRole('alertdialog');
      for (const [label, text] of [
        ['놓친 불량', '미측정'],
        ['평가 사진의 불량', '검증 0장'],
        ['과검출', `검증 ${rejects}장`],
      ] as const) {
        await expect(
          dialog.getByRole('row', { name: new RegExp('^' + label) }).getByRole('cell'),
        ).toHaveText(text);
      }
      await expect(
        dialog.getByRole('button', { name: '운영 모델로 지정', exact: true }),
      ).toBeDisabled();
      await expect(dialog).toContainText('지정 사유를 두 글자 이상 적으십시오.');
      await dialog.getByRole('button', { name: '취소' }).click();
      expect(await api(path)).toMatchObject({ activeModelId: null });
    } else {
      await expect(page).toHaveURL(/\/result$/);
      const summary = main.locator('.verdict-hero');
      await expect(summary).toContainText(`검증 사진 ${result.photos.length}장이 모두 양품입니다`);
      await expect(summary.locator('.score .num')).toHaveText(`과검출 ${rejects}장`);
      await expect(summary.locator('.score .cap')).toHaveText(
        `검증 양품 ${result.photos.length}장 중 불합격으로 판정한 수입니다.`,
      );
      await expect(main).toContainText('평가 사진에 불량이 없어 놓치는지 확인하지 못했습니다.');
      await expect(main.locator('.pass-evidence')).toContainText(
        '불량 위치를 찾는 성능을 충분히 확인하지 못해 자동 합격을 보류합니다.',
      );
    }
  });
}
