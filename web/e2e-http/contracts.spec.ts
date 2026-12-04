import { mkdtempSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { expect, test, type Page } from '@playwright/test';
import { partImage } from './images';
import { api, call, shot, trainFast, until, upload } from './site-helpers';

/**
 * 진짜 백엔드로 걷는 새 계약: 서버가 알리는 샘플 프로젝트로 학습부터 결과까지, 학습 중에 이름표를 고치고
 * 그 장수가 다음 학습부터 반영된다는 안내, 사용 중인 모델의 기록 한 줄과 현재 이름표로 다시 평가, 두 모델 비교의 상태.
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

test('샘플로 시작: 서버가 알리면 첫 화면에 보이고, 이 서버에서 학습해 결과까지 간다', async ({
  page,
}) => {
  test.setTimeout(900_000);
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  const caps = await api<{ sampleProject: boolean }>('/capabilities');
  expect(caps.sampleProject).toBe(true);

  await page.goto('/');
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('오늘');
  const line = page.locator('.sample-line');
  await expect(line).toContainText('부품 사진 24장');
  await expect(line).toContainText('이 서버에서 30초에서 몇 분');
  await shots(page, 'contracts-1-home-sample');
  await line.getByRole('button', { name: '샘플로 시작' }).click();
  await expect(page).toHaveURL(/\/p\/[^/]+\/data$/);
  const projectId = /\/p\/([^/]+)\//.exec(page.url())?.[1] as string;
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('사진과 이름표');
  await expect(page.locator('.quiet-line')).toContainText('다음: 학습을 누르십시오');
  // 사용자마다 하나: 다시 요청하면 같은 프로젝트다
  expect((await api<{ id: string }>('/sample-project', {})).id).toBe(projectId);
  await shots(page, 'contracts-2-sample-data');

  await page.getByRole('button', { name: /다음: 학습/ }).click();
  await expect(page.locator('.guide-card')).toContainText('양품 12장과 불량 12장');
  await shots(page, 'contracts-3-sample-train');
  await page.getByRole('button', { name: '학습 시작', exact: true }).click();
  await expect(page.getByRole('heading', { level: 1 })).toHaveText(/모델 학습 중|학습 완료/);
  await expect(page).toHaveURL(/\/result$/, { timeout: 600_000 });
  await expect(page.locator('.result-sample')).toContainText('샘플 결과입니다');
  await expect(page.locator('.usebar')).toContainText(
    '숫자는 학습할 때 고정한 사진과 이름표로 낸 값입니다.',
  );
  await shots(page, 'contracts-4-sample-result');
  expect(errors).toEqual([]);
});

test('학습 중에 이름표를 고치고, 사용 중인 모델의 기록과 현재 이름표로 다시 평가를 본다', async ({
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
  // 첫 모델을 사용할 모델로 지정한다: 그 뒤 고친 사진이 이 모델의 기록과 견줘진다
  await api(`/projects/${projectId}/models/${first}/active`, {}, 'PUT');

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
  await expect(page.getByText(/2장을 '불량'\(으\)로 이동했습니다/)).toBeVisible();
  await expect(page.getByText(/변경할 수 없습니다/)).toHaveCount(0);
  await expect(page.locator('.quiet-line')).toContainText('고친 사진 2장은 다음 학습부터', {
    timeout: 15_000,
  });
  await shots(page, 'contracts-6-data-during-training');

  // 두 번째 학습이 끝나기를 기다린다. 사용 중인 모델(첫 모델)은 그 2장이 반영되지 않았다고 말한다.
  await until(
    '두 번째 학습',
    () => api<{ items: { id: string }[] }>(`/projects/${projectId}/models`),
    (m) => m.items.length >= 2,
    900_000,
  );
  await page.goto(`/p/${projectId}/result`);
  const bar = page.locator('.usebar');
  await expect(bar).toContainText('그 뒤 사진 2장의 이름표나 파일이 바뀌었습니다.');
  await expect(bar).toContainText('다음 학습부터 반영됩니다.');
  await bar.getByRole('button', { name: '현재 이름표로 다시 평가' }).click();
  await expect(bar.getByText('다시 평가했습니다.')).toBeVisible({ timeout: 120_000 });
  const history = bar.locator('details.record-history');
  await expect(history.locator('summary')).toContainText('다시 평가한 기록 1건');
  await history.locator('summary').click();
  const saved = await api<{ evaluated: number; originalTotal: number }[]>(
    `/projects/${projectId}/models/${first}/evaluations`,
  );
  expect(saved).toHaveLength(1);
  await expect(history.getByRole('row').nth(1)).toContainText(
    `${saved[0]!.evaluated} / ${saved[0]!.originalTotal}장`,
  );
  await shots(page, 'contracts-7-result-reevaluated');

  // 두 모델 비교: 같은 시험 사진이면 한 문장으로 그 상태를 말한다
  await page.goto(`/p/${projectId}/train/advanced/models`);
  const boxes = page.getByRole('checkbox', { name: /비교에 넣기/ });
  await boxes.nth(0).check();
  await boxes.nth(1).check();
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
  await page.getByRole('button', { name: '선택한 모델 비교' }).click();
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
  expect(errors).toEqual([]);
});
